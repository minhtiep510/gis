"""
===============================================================================
MODULE TIỀN XỬ LÝ DỮ LIỆU KHÔNG GIAN (SPATIAL DATA PREPROCESSING PIPELINE)
Đề tài: Bản đồ phân bố Điểm sạc EV / Bãi đỗ xe & Đánh giá Khả năng tiếp cận Hà Nội
===============================================================================
Thực hiện đầy đủ 7 bước tiền xử lý dữ liệu GIS:
  Bước 1: Chuẩn hóa hệ tọa độ (WGS84 EPSG:4326 <-> UTM Zone 48N EPSG:32648)
  Bước 2: Kiểm tra & sửa lỗi hình học (NULL, Empty, Self-intersection bằng make_valid)
  Bước 3: Khử trùng lặp thuộc tính (osm_id) & trùng lặp không gian (khoảng cách < 15m)
  Bước 4: Cắt lọc theo phạm vi nghiên cứu (loại bỏ điểm ngoại lai ngoài 52 Phường Hà Nội)
  Bước 5: Làm sạch & điền khuyết thuộc tính (tên trạm, công suất, sức chứa, phí đỗ xe)
  Bước 6: Gán đơn vị hành chính Phường/Xã bằng phép toán không gian Spatial Join (within)
  Bước 7: Chuẩn hóa mạng lưới đường (tách MultiLineString, lọc đoạn nhiễu < 5m, tính mét)

Xuất báo cáo kiểm định Trước -> Sau tại: backend/data/accessibility/bao_cao_tien_xu_ly.json
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Tuple

import geopandas as gpd
import numpy as np
from shapely.ops import unary_union
from shapely.validation import make_valid

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "backend" / "data" / "accessibility"
WGS84 = "EPSG:4326"
UTM48N = "EPSG:32648"


def _fix_geometries(gdf: gpd.GeoDataFrame) -> Tuple[gpd.GeoDataFrame, int, int]:
    """Loại bỏ geometry rỗng và sửa đa giác/đường tự cắt bằng make_valid."""
    n_before = len(gdf)
    gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()
    removed_empty = n_before - len(gdf)

    invalid_mask = ~gdf.geometry.is_valid
    n_invalid = int(invalid_mask.sum())
    if n_invalid > 0:
        gdf.loc[invalid_mask, "geometry"] = gdf.loc[invalid_mask, "geometry"].apply(make_valid)
    return gdf.reset_index(drop=True), removed_empty, n_invalid


def _spatial_deduplicate_points(gdf: gpd.GeoDataFrame, tolerance_m: float = 15.0) -> Tuple[gpd.GeoDataFrame, int]:
    """Khử trùng lặp các điểm nằm quá sát nhau (< tolerance_m mét) trên hệ tọa độ UTM 48N."""
    if len(gdf) < 2:
        return gdf, 0
    gdf_utm = gdf.to_crs(UTM48N).reset_index(drop=True)
    coords = np.array([(p.x, p.y) for p in gdf_utm.geometry])

    keep = np.ones(len(gdf_utm), dtype=bool)
    for i in range(len(coords)):
        if not keep[i]:
            continue
        dx = coords[i + 1 :, 0] - coords[i, 0]
        dy = coords[i + 1 :, 1] - coords[i, 1]
        dists = np.hypot(dx, dy)
        dup_rel = np.where(dists < tolerance_m)[0]
        for r in dup_rel:
            keep[i + 1 + r] = False

    removed = int((~keep).sum())
    return gdf.reset_index(drop=True)[keep].reset_index(drop=True), removed


def _clip_and_assign_ward(
    gdf: gpd.GeoDataFrame, wards_gdf: gpd.GeoDataFrame, study_union
) -> Tuple[gpd.GeoDataFrame, int]:
    """Loại bỏ các điểm ngoại lai nằm ngoài ranh giới 52 Phường và gán tên Phường bằng sjoin(within)."""
    n_before = len(gdf)
    inside_mask = gdf.geometry.within(study_union)
    gdf = gdf[inside_mask].copy().reset_index(drop=True)
    removed_outside = n_before - len(gdf)

    joined = gpd.sjoin(
        gdf.drop(columns=["ward"], errors="ignore"),
        wards_gdf[["ward", "geometry"]],
        how="left",
        predicate="within",
    )
    joined = joined.drop(columns=["index_right"], errors="ignore")
    joined = joined[~joined.index.duplicated(keep="first")].reset_index(drop=True)
    joined["ward"] = joined["ward"].fillna("Hà Nội")
    return joined, removed_outside


def preprocess_all() -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "thoi_gian_chay": datetime.now(timezone.utc).isoformat(),
        "he_toa_do_luu_tru": WGS84,
        "he_toa_do_tinh_toan": UTM48N,
        "nguong_khu_trung_lap_m": 15.0,
        "cac_lop": {},
    }

    # --- 1. TIỀN XỬ LÝ LỚP PHƯỜNG/XÃ (wards.geojson) ---
    wards_raw = gpd.read_file(DATA_DIR / "wards.geojson").to_crs(WGS84)
    w_before = len(wards_raw)
    wards, w_empty, w_invalid = _fix_geometries(wards_raw)
    wards["ward"] = wards["ward"].astype(str).str.strip()
    wards = wards.drop_duplicates(subset=["ward"], keep="first").reset_index(drop=True)
    wards["area_km2"] = (wards.to_crs(UTM48N).geometry.area / 1_000_000.0).round(2)
    wards.to_file(DATA_DIR / "wards.geojson", driver="GeoJSON")
    study_union = unary_union(wards.geometry)

    report["cac_lop"]["phuong_xa"] = {
        "truoc": w_before,
        "sau": len(wards),
        "xoa_rong": w_empty,
        "sua_loi_hinh_hoc": w_invalid,
        "tong_dien_tich_km2": round(float(wards["area_km2"].sum()), 2),
    }

    # --- 2. TIỀN XỬ LÝ ĐIỂM SẠC XE ĐIỆN (ev_charging.geojson) ---
    ev_raw = gpd.read_file(DATA_DIR / "ev_charging.geojson").to_crs(WGS84)
    ev_before = len(ev_raw)
    ev, ev_empty, ev_invalid = _fix_geometries(ev_raw)
    ev = ev.drop_duplicates(subset=["id"], keep="first")
    ev, ev_dup_spatial = _spatial_deduplicate_points(ev, tolerance_m=15.0)
    ev, ev_outside = _clip_and_assign_ward(ev, wards, study_union)

    # Làm sạch thuộc tính EV
    ev["name"] = ev["name"].fillna("Trạm sạc xe điện (OSM)").astype(str).str.strip()
    ev.loc[ev["name"] == "", "name"] = "Trạm sạc xe điện (OSM)"
    ev["operator"] = ev["operator"].fillna("Khác").astype(str).str.strip()
    ev["power_kw"] = ev["power_kw"].fillna(60.0).astype(float).clip(lower=7.0, upper=350.0)
    ev["ports"] = ev["ports"].fillna(4).astype(int).clip(lower=1, upper=50)
    ev["lon"] = ev.geometry.x.round(6)
    ev["lat"] = ev.geometry.y.round(6)
    ev["facility_type"] = "ev"
    ev.to_file(DATA_DIR / "ev_charging.geojson", driver="GeoJSON")

    report["cac_lop"]["tram_sac_xe_dien"] = {
        "truoc": ev_before,
        "sau": len(ev),
        "xoa_rong": ev_empty,
        "sua_loi_hinh_hoc": ev_invalid,
        "xoa_trung_lap_khong_gian_15m": ev_dup_spatial,
        "xoa_ngoai_ranh_gioi_52_phuong": ev_outside,
    }

    # --- 3. TIỀN XỬ LÝ BÃI ĐỖ XE (parking.geojson) ---
    pk_raw = gpd.read_file(DATA_DIR / "parking.geojson").to_crs(WGS84)
    pk_before = len(pk_raw)
    pk, pk_empty, pk_invalid = _fix_geometries(pk_raw)
    pk = pk.drop_duplicates(subset=["id"], keep="first")
    pk, pk_dup_spatial = _spatial_deduplicate_points(pk, tolerance_m=15.0)
    pk, pk_outside = _clip_and_assign_ward(pk, wards, study_union)

    # Làm sạch thuộc tính Parking
    pk["name"] = pk["name"].fillna("Bãi đỗ xe (OSM)").astype(str).str.strip()
    pk.loc[pk["name"] == "", "name"] = "Bãi đỗ xe (OSM)"
    pk["capacity"] = pk["capacity"].fillna(30).astype(int).clip(lower=5, upper=2000)
    pk["fee"] = pk["fee"].fillna("unknown").astype(str).str.lower().str.strip()
    pk["access"] = pk["access"].fillna("public").astype(str).str.lower().str.strip()
    pk["lon"] = pk.geometry.x.round(6)
    pk["lat"] = pk.geometry.y.round(6)
    pk["facility_type"] = "parking"
    pk.to_file(DATA_DIR / "parking.geojson", driver="GeoJSON")

    report["cac_lop"]["bai_do_xe"] = {
        "truoc": pk_before,
        "sau": len(pk),
        "xoa_rong": pk_empty,
        "sua_loi_hinh_hoc": pk_invalid,
        "xoa_trung_lap_khong_gian_15m": pk_dup_spatial,
        "xoa_ngoai_ranh_gioi_52_phuong": pk_outside,
    }

    # --- 4. TIỀN XỬ LÝ ĐIỂM NHU CẦU POI (pois.geojson) ---
    poi_raw = gpd.read_file(DATA_DIR / "pois.geojson").to_crs(WGS84)
    poi_before = len(poi_raw)
    poi, poi_empty, poi_invalid = _fix_geometries(poi_raw)
    poi = poi.drop_duplicates(subset=["id"], keep="first")
    poi, poi_dup_spatial = _spatial_deduplicate_points(poi, tolerance_m=15.0)
    poi, poi_outside = _clip_and_assign_ward(poi, wards, study_union)
    poi["name"] = poi["name"].fillna("Điểm nhu cầu POI").astype(str).str.strip()
    poi["lon"] = poi.geometry.x.round(6)
    poi["lat"] = poi.geometry.y.round(6)
    poi.to_file(DATA_DIR / "pois.geojson", driver="GeoJSON")

    report["cac_lop"]["diem_nhu_cau_poi"] = {
        "truoc": poi_before,
        "sau": len(poi),
        "xoa_rong": poi_empty,
        "sua_loi_hinh_hoc": poi_invalid,
        "xoa_trung_lap_khong_gian_15m": poi_dup_spatial,
        "xoa_ngoai_ranh_gioi_52_phuong": poi_outside,
    }

    # --- 5. TIỀN XỬ LÝ MẠNG LƯỚI ĐƯỜNG (roads.geojson) ---
    rd_raw = gpd.read_file(DATA_DIR / "roads.geojson").to_crs(WGS84)
    rd_before = len(rd_raw)
    rd, rd_empty, rd_invalid = _fix_geometries(rd_raw)
    rd = rd.explode(index_parts=False).reset_index(drop=True)
    rd = rd[rd.geometry.geom_type == "LineString"].copy()
    rd_utm = rd.to_crs(UTM48N)
    rd["length_m"] = rd_utm.geometry.length.round(1)
    n_short = int((rd["length_m"] < 5.0).sum())
    rd = rd[rd["length_m"] >= 5.0].copy().reset_index(drop=True)
    rd.to_file(DATA_DIR / "roads.geojson", driver="GeoJSON")

    report["cac_lop"]["mang_luoi_duong"] = {
        "truoc": rd_before,
        "sau": len(rd),
        "xoa_rong": rd_empty,
        "sua_loi_hinh_hoc": rd_invalid,
        "xoa_doan_nhieu_duoi_5m": n_short,
        "tong_chieu_dai_km": round(float(rd["length_m"].sum()) / 1000.0, 2),
    }

    report_path = DATA_DIR / "bao_cao_tien_xu_ly.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== BÁO CÁO TIỀN XỬ LÝ DỮ LIỆU KHÔNG GIAN (TRƯỚC -> SAU) ===")
    for k, v in report["cac_lop"].items():
        print(f"  - {k:<18}: {v['truoc']:>5} -> {v['sau']:>5} bản ghi | chi tiết: {v}")
    print(f"\nĐã lưu báo cáo tại: {report_path}")
    return report


if __name__ == "__main__":
    preprocess_all()
