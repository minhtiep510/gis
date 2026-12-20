"""
Ứng dụng FastAPI cung cấp các REST API WebGIS phân tích khả năng tiếp cận
Điểm sạc xe điện & Bãi đỗ xe tại 30 Quận/Huyện TP. Hà Nội (xử lý in-memory bằng GeoPandas).
"""
import csv
import io
import json
from pathlib import Path
from typing import Literal, Optional

import geopandas as gpd
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .accessibility_engine import (
    build_road_graph,
    compute_ev_demand_forecast,
    compute_multiring_buffers,
    compute_network_isochrone,
    compute_point_accessibility,
    compute_ward_accessibility,
)

# Thư mục chứa 5 lớp dữ liệu GeoJSON đã làm sạch của TP. Hà Nội
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "accessibility"

app = FastAPI(
    title="WebGIS Hà Nội — Điểm sạc EV, Bãi đỗ xe & Đánh giá Khả năng tiếp cận",
    description="Hệ thống WebGIS xử lý trực tiếp bằng Python + GeoPandas + Shapely + NetworkX (in-memory) trên dữ liệu thực tế 30 Quận/Huyện TP. Hà Nội.",
    version="3.4.0",
)

# Cho phép Frontend (Vite/React) gọi API không bị chặn CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AccessibilityStore:
    """Kho dữ liệu không gian trong bộ nhớ (in-memory), nạp sẵn 5 lớp GeoJSON và đồ thị đường bộ."""

    def __init__(self) -> None:
        self.wards_gdf = gpd.read_file(DATA_DIR / "wards.geojson")          # 30 Quận/Huyện Hà Nội (GADM 4.1)
        self.ev_gdf = gpd.read_file(DATA_DIR / "ev_charging.geojson")       # 247 điểm sạc EV
        self.parking_gdf = gpd.read_file(DATA_DIR / "parking.geojson")      # 580 bãi đỗ xe
        self.pois_gdf = gpd.read_file(DATA_DIR / "pois.geojson")            # 549 điểm nhu cầu POI
        self.roads_gdf = gpd.read_file(DATA_DIR / "roads.geojson")          # 5.436 đoạn đường
        # Dựng sẵn đồ thị đường bộ NetworkX phục vụ tính Isochrone & tìm đường Dijkstra
        self.graph, self.nodes_xy, self.nodes_list = build_road_graph(self.roads_gdf)

    def get_facilities(self, facility_type: str = "all", ward: Optional[str] = None) -> gpd.GeoDataFrame:
        """Lọc danh sách điểm sạc EV / bãi đỗ xe theo loại hình và Quận/Huyện."""
        parts = []
        if facility_type in ("all", "ev"):
            ev = self.ev_gdf.copy()
            if ward and ward != "all":
                ev = ev[ev["ward"] == ward]
            parts.append(ev)
        if facility_type in ("all", "parking"):
            pk = self.parking_gdf.copy()
            if ward and ward != "all":
                pk = pk[pk["ward"] == ward]
            parts.append(pk)
        if not parts:
            return gpd.GeoDataFrame(columns=["id", "name", "facility_type", "ward", "geometry"], crs="EPSG:4326")
        return gpd.GeoDataFrame(gpd.pd.concat(parts, ignore_index=True), crs="EPSG:4326")


store = AccessibilityStore()


# --- Các mô hình dữ liệu đầu vào (Request Body) ---
class BufferRequest(BaseModel):
    facility_type: Literal["all", "ev", "parking"] = "all"
    ward: Optional[str] = None
    ring1_m: int = Field(default=500, ge=150, le=2000)
    ring2_m: int = Field(default=1000, ge=300, le=4000)


class IsochroneRequest(BaseModel):
    lat: float
    lon: float
    minutes: list[float] = Field(default_factory=lambda: [3.0, 5.0, 10.0])


class PointCheckRequest(BaseModel):
    lat: float
    lon: float
    label: str = "Điểm chọn trên bản đồ"


# --- Các API Endpoint ---
@app.get("/api/health")
def health():
    """Kiểm tra trạng thái hệ thống và số lượng đối tượng từng lớp dữ liệu."""
    return {
        "status": "ok",
        "engine": "GeoPandas + Shapely + NetworkX (in-memory)",
        "topic": "Hanoi EV Charging & Parking Accessibility WebGIS",
        "wards": int(len(store.wards_gdf)),
        "ev_charging": int(len(store.ev_gdf)),
        "parking": int(len(store.parking_gdf)),
        "pois": int(len(store.pois_gdf)),
        "roads": int(len(store.roads_gdf)),
        "graph_nodes": int(len(store.nodes_list)),
    }


@app.get("/api/access/facilities")
def get_facilities(
    facility_type: str = Query(default="all", pattern="^(all|ev|parking)$"),
    ward: Optional[str] = Query(default=None),
):
    """Trả về GeoJSON các điểm sạc EV và/hoặc bãi đỗ xe."""
    gdf = store.get_facilities(facility_type=facility_type, ward=ward)
    return json.loads(gdf.to_json(default=str))


@app.get("/api/access/pois")
def get_pois(
    category: str = Query(default="all"),
    ward: Optional[str] = Query(default=None),
):
    """Trả về GeoJSON các điểm thu hút nhu cầu POI (Chung cư, ĐH, Bệnh viện, TTTM)."""
    gdf = store.pois_gdf.copy()
    if category != "all":
        gdf = gdf[gdf["category"] == category]
    if ward and ward != "all":
        gdf = gdf[gdf["ward"] == ward]
    return json.loads(gdf.to_json(default=str))


@app.post("/api/access/multiring-buffer")
def multiring_buffer(req: BufferRequest):
    """Mức độ 1: Tính đa vùng đệm 0–500m, 500–1.000m và vùng trắng >1.000m."""
    fac_gdf = store.get_facilities(req.facility_type, req.ward)
    wards_gdf = (
        store.wards_gdf
        if (not req.ward or req.ward == "all")
        else store.wards_gdf[store.wards_gdf["ward"] == req.ward]
    )
    pois_gdf = (
        store.pois_gdf
        if (not req.ward or req.ward == "all")
        else store.pois_gdf[store.pois_gdf["ward"] == req.ward]
    )
    return compute_multiring_buffers(
        facilities_gdf=fac_gdf,
        wards_gdf=wards_gdf,
        pois_gdf=pois_gdf,
        ring1_m=req.ring1_m,
        ring2_m=max(req.ring2_m, req.ring1_m + 100),
    )


@app.post("/api/access/isochrone")
def network_isochrone(req: IsochroneRequest):
    """Mức độ 2: Tính vùng đẳng thời Isochrone 3 / 5 / 10 phút trên đồ thị đường thật."""
    return compute_network_isochrone(
        G=store.graph,
        nodes_xy=store.nodes_xy,
        nodes_list=store.nodes_list,
        pois_gdf=store.pois_gdf,
        lat=req.lat,
        lon=req.lon,
        cutoffs_min=req.minutes,
    )


@app.post("/api/access/point-check")
async def point_accessibility_check(req: PointCheckRequest):
    """Đo khoảng cách đường bộ thực tế (OSRM / Dijkstra) & chấm điểm thuận tiện tại 1 điểm bất kỳ."""
    return await compute_point_accessibility(
        lat=req.lat,
        lon=req.lon,
        ev_gdf=store.ev_gdf,
        parking_gdf=store.parking_gdf,
        wards_gdf=store.wards_gdf,
        label=req.label,
        G=store.graph,
        nodes_xy=store.nodes_xy,
        nodes_list=store.nodes_list,
    )


@app.get("/api/access/wards-choropleth")
def wards_choropleth(
    facility_type: str = Query(default="all", pattern="^(all|ev|parking)$"),
):
    """Mức độ 3: Tính bản đồ Choropleth phân 4 nhóm cho 30 Quận/Huyện theo % diện tích phủ 500m."""
    return compute_ward_accessibility(
        ev_gdf=store.ev_gdf,
        parking_gdf=store.parking_gdf,
        wards_gdf=store.wards_gdf,
        pois_gdf=store.pois_gdf,
        facility_filter=facility_type,
    )


@app.get("/api/access/forecast")
def ev_demand_forecast(
    target_year: int = Query(default=2030, ge=2026, le=2030),
    annual_growth_pct: float = Query(default=32.0, ge=10.0, le=60.0),
):
    """Mức độ 4 (Dự báo): Dự báo nhu cầu sạc xe điện 2026–2030 & đề xuất Top 10 vị trí mở mới."""
    return compute_ev_demand_forecast(
        ev_gdf=store.ev_gdf,
        wards_gdf=store.wards_gdf,
        pois_gdf=store.pois_gdf,
        target_year=target_year,
        annual_growth_pct=annual_growth_pct,
    )


@app.get("/api/access/export-wards.csv")
def export_wards_csv(
    facility_type: str = Query(default="all", pattern="^(all|ev|parking)$"),
):
    """Xuất bảng thống kê 30 Quận/Huyện ra file CSV (UTF-8 BOM mở thẳng bằng Excel)."""
    res = compute_ward_accessibility(
        ev_gdf=store.ev_gdf,
        parking_gdf=store.parking_gdf,
        wards_gdf=store.wards_gdf,
        pois_gdf=store.pois_gdf,
        facility_filter=facility_type,
    )
    cols = [
        "ward", "area_km2", "population_k", "ev_count", "parking_count",
        "density_km2", "cov_500m_pct", "cov_1000m_pct", "poi_count",
        "poi_cov_500m_pct", "accessibility_index", "group_label",
    ]
    buf = io.StringIO()
    buf.write("\ufeff")  # Thêm UTF-8 BOM để Excel hiển thị đúng tiếng Việt
    writer = csv.writer(buf)
    writer.writerow(cols)
    for row in res["metadata"]["wards"]:
        writer.writerow([row.get(c, "") for c in cols])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="hanoi_ward_accessibility_{facility_type}.csv"'},
    )
