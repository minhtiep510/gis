"""
Bộ máy Phân tích Khả năng tiếp cận không gian (3 Mức độ) cho Điểm sạc EV & Bãi đỗ xe Hà Nội:
  - Mức độ 1: Đa vùng đệm đường chim bay (Multi-ring Buffer: 0–500m, 500–1.000m, >1.000m vùng trắng)
  - Mức độ 2: Phân tích mạng lưới đường bộ thực tế:
      + Vùng đẳng thời (Isochrone 3 / 5 / 10 phút) bằng thuật toán Dijkstra (NetworkX)
      + Đo đường đi thực tế tại điểm bất kỳ bằng OSRM Routing API (dự phòng NetworkX Dijkstra)
  - Mức độ 3: Bản đồ Choropleth đánh giá 30 Quận/Huyện TP. Hà Nội theo 4 nhóm (% diện tích phủ 500m)
"""
import asyncio
import json
from typing import Any, Dict, List, Optional, Tuple

import geopandas as gpd
import httpx
import networkx as nx
import numpy as np
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

# Hệ tọa độ địa lý dùng để lưu trữ & hiển thị trên Leaflet (độ kinh/vĩ)
WGS84 = "EPSG:4326"
# Hệ tọa độ phẳng UTM múi 48 Bắc cho khu vực Hà Nội (đơn vị: mét) để tính diện tích, khoảng cách, Buffer
UTM48N = "EPSG:32648"

# Vận tốc di chuyển trung bình ước tính (km/h) theo từng cấp đường đô thị Hà Nội
ROAD_SPEED_KMH = {
    "motorway": 45.0,       # Đường cao tốc
    "motorway_link": 35.0,  # Nhánh dẫn cao tốc
    "trunk": 35.0,          # Quốc lộ / trục vành đai
    "trunk_link": 28.0,
    "primary": 28.0,        # Đường trục chính đô thị
    "primary_link": 24.0,
    "secondary": 22.0,      # Đường cấp quận / liên phường
    "secondary_link": 20.0,
    "tertiary": 18.0,       # Đường cấp phường
    "residential": 15.0,    # Đường khu dân cư
}

# Bảng màu và thứ hạng 4 nhóm đánh giá khả năng tiếp cận
GROUP_META = {
    "Rất tốt": {"color": "#10b981", "rank": 4},
    "Khá": {"color": "#38bdf8", "rank": 3},
    "Trung bình": {"color": "#f59e0b", "rank": 2},
    "Thiếu hụt nghiêm trọng": {"color": "#ef4444", "rank": 1},
}


def _classify_ward_group(cov_500m_pct: float) -> Tuple[str, str]:
    """Phân loại từng Quận/Huyện thành 4 nhóm dựa trên tỷ lệ % diện tích được phủ trong bán kính 500m."""
    if cov_500m_pct >= 70.0:
        return "Rất tốt", GROUP_META["Rất tốt"]["color"]
    if cov_500m_pct >= 45.0:
        return "Khá", GROUP_META["Khá"]["color"]
    if cov_500m_pct >= 20.0:
        return "Trung bình", GROUP_META["Trung bình"]["color"]
    return "Thiếu hụt nghiêm trọng", GROUP_META["Thiếu hụt nghiêm trọng"]["color"]


async def _fetch_osrm_route(
    lon1: float, lat1: float, lon2: float, lat2: float
) -> Optional[Dict[str, Any]]:
    """
    Gọi OSRM Routing API công khai để tìm tuyến đường đi xe thực tế uốn theo từng tuyến phố.
    Trả về: quãng đường thực tế (m), thời gian chạy xe (phút) và danh sách tọa độ vẽ trên Leaflet.
    """
    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}"
        "?overview=full&geometries=geojson"
    )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return None
            data = resp.json()
            routes = data.get("routes") or []
            if not routes:
                return None
            r0 = routes[0]
            coords = r0.get("geometry", {}).get("coordinates") or []
            if len(coords) < 2:
                return None
            return {
                "road_distance_m": round(float(r0["distance"]), 1),
                "duration_min": round(float(r0["duration"]) / 60.0, 1),
                # Đổi từ [lon, lat] của GeoJSON sang [lat, lon] cho Leaflet Polyline
                "route_coords": [[c[1], c[0]] for c in coords],
                "routing_source": "OSRM Đường bộ thực tế",
            }
    except Exception:
        return None


def _networkx_fallback_route(
    G: Optional[nx.Graph],
    nodes_xy: Optional[np.ndarray],
    nodes_list: Optional[List[Tuple[int, int]]],
    lon1: float,
    lat1: float,
    lon2: float,
    lat2: float,
    euclidean_m: float,
) -> Dict[str, Any]:
    """
    Phương án dự phòng khi mất kết nối OSRM: chạy thuật toán Dijkstra trên đồ thị đường nội bộ (NetworkX).
    Nếu điểm nằm ngoài phạm vi đồ thị đường nội thành thì ước lượng theo đường chim bay (hệ số uốn khúc 1.25).
    """
    if G is not None and nodes_xy is not None and nodes_list and len(nodes_list) > 0:
        try:
            pts_utm = gpd.GeoSeries([Point(lon1, lat1), Point(lon2, lat2)], crs=WGS84).to_crs(UTM48N)
            p1, p2 = pts_utm.iloc[0], pts_utm.iloc[1]
            # Tìm 2 nút giao gần nhất trên đồ thị đường
            d1 = np.hypot(nodes_xy[:, 0] - p1.x, nodes_xy[:, 1] - p1.y)
            d2 = np.hypot(nodes_xy[:, 0] - p2.x, nodes_xy[:, 1] - p2.y)
            i1, i2 = int(np.argmin(d1)), int(np.argmin(d2))
            if d1[i1] < 1200 and d2[i2] < 1200:
                path_nodes = nx.shortest_path(G, nodes_list[i1], nodes_list[i2], weight="time_min")
                total_len = 0.0
                total_min = 0.0
                pts_path = []
                for a, b in zip(path_nodes[:-1], path_nodes[1:]):
                    ed = G[a][b]
                    total_len += float(ed["length_m"])
                    total_min += float(ed["time_min"])
                    pts_path.extend(list(ed["geom_utm"].coords))
                if len(pts_path) >= 2:
                    line_wgs = gpd.GeoSeries([LineString(pts_path)], crs=UTM48N).to_crs(WGS84).iloc[0]
                    return {
                        "road_distance_m": round(total_len + float(d1[i1]) + float(d2[i2]), 1),
                        "duration_min": round(total_min + (float(d1[i1]) + float(d2[i2])) / 400.0, 1),
                        "route_coords": [[lat1, lon1]] + [[y, x] for x, y in line_wgs.coords] + [[lat2, lon2]],
                        "routing_source": "NetworkX Dijkstra (Nội thành)",
                    }
        except Exception:
            pass

    return {
        "road_distance_m": round(euclidean_m * 1.25, 1),
        "duration_min": round((euclidean_m * 1.25) / 420.0, 1),
        "route_coords": [[lat1, lon1], [lat2, lon2]],
        "routing_source": "Ước lượng đường chim bay",
    }


async def compute_point_accessibility(
    lat: float,
    lon: float,
    ev_gdf: gpd.GeoDataFrame,
    parking_gdf: gpd.GeoDataFrame,
    wards_gdf: gpd.GeoDataFrame,
    label: str = "Điểm chọn trên bản đồ",
    G: Optional[nx.Graph] = None,
    nodes_xy: Optional[np.ndarray] = None,
    nodes_list: Optional[List[Tuple[int, int]]] = None,
) -> Dict[str, Any]:
    """
    Công cụ đo khả năng tiếp cận tại một điểm bất kỳ (ví dụ click vào một tòa chung cư):
      - Tính khoảng cách đường chim bay (UTM 48N) và tuyến đường bộ thực tế (OSRM / NetworkX)
        tới trạm sạc EV gần nhất & bãi đỗ xe gần nhất.
      - Chấm điểm mức độ thuận tiện theo quãng đường thực tế:
          + Tốt        (<= 500 m)
          + Trung bình (500 m – 1.000 m)
          + Kém        (> 1.000 m)
    """
    pt_wgs = Point(lon, lat)
    pt_utm = gpd.GeoSeries([pt_wgs], crs=WGS84).to_crs(UTM48N).iloc[0]

    # Xác định điểm vừa click nằm trong Quận/Huyện nào bằng phép toán contains
    ward_name = "Ngoài vùng 30 quận/huyện"
    w_match = wards_gdf[wards_gdf.geometry.contains(pt_wgs)]
    if not w_match.empty:
        ward_name = str(w_match.iloc[0]["ward"])

    async def find_nearest_with_route(gdf: gpd.GeoDataFrame, top_k: int = 5) -> Optional[Dict[str, Any]]:
        if gdf.empty:
            return None
        gdf_utm = gdf.to_crs(UTM48N)
        # Bước 1: Lọc nhanh Top 5 ứng viên gần nhất theo đường chim bay (tránh gọi OSRM cho hàng trăm điểm)
        dists = gdf_utm.geometry.distance(pt_utm)
        cand_indices = dists.nsmallest(min(top_k, len(dists))).index.tolist()

        async def eval_candidate(idx):
            row = gdf.loc[idx]
            euclid_m = round(float(dists.loc[idx]), 1)
            t_lat, t_lon = float(row.geometry.y), float(row.geometry.x)
            route = await _fetch_osrm_route(lon, lat, t_lon, t_lat)
            if route is None:
                route = _networkx_fallback_route(G, nodes_xy, nodes_list, lon, lat, t_lon, t_lat, euclid_m)
            return {
                "id": str(row["id"]),
                "name": str(row["name"]),
                "ward": str(row.get("ward") or ""),
                "euclidean_m": euclid_m,
                "distance_m": route["road_distance_m"],
                "duration_min": route["duration_min"],
                "route_coords": route["route_coords"],
                "routing_source": route["routing_source"],
                "lat": t_lat,
                "lon": t_lon,
            }

        # Bước 2: Chạy định tuyến đường bộ thực tế song song cho cả 5 ứng viên và chọn quãng đường đi NGẮN NHẤT
        candidates = await asyncio.gather(*(eval_candidate(i) for i in cand_indices))
        best = min(candidates, key=lambda c: c["distance_m"])
        best["checked_candidates"] = len(candidates)
        return best

    nearest_ev = await find_nearest_with_route(ev_gdf)
    nearest_pk = await find_nearest_with_route(parking_gdf)

    ev_d = nearest_ev["distance_m"] if nearest_ev else 9999.0
    pk_d = nearest_pk["distance_m"] if nearest_pk else 9999.0
    avg_d = (ev_d + pk_d) / 2.0

    # Hàm chấm điểm thuận tiện theo ngưỡng 500m / 1000m
    def grade(d: float) -> Tuple[str, str]:
        if d <= 500.0:
            return "Tốt", "#10b981"
        if d <= 1000.0:
            return "Trung bình", "#f59e0b"
        return "Kém", "#ef4444"

    ev_grade, ev_color = grade(ev_d)
    pk_grade, pk_color = grade(pk_d)
    overall_grade, overall_color = grade(avg_d)

    return {
        "point": {"lat": lat, "lon": lon, "label": label, "ward": ward_name},
        "nearest_ev": nearest_ev,
        "nearest_parking": nearest_pk,
        "ev_grade": ev_grade,
        "ev_color": ev_color,
        "parking_grade": pk_grade,
        "parking_color": pk_color,
        "overall_grade": overall_grade,
        "overall_color": overall_color,
        "avg_distance_m": round(avg_d, 1),
    }


def build_road_graph(roads_gdf: gpd.GeoDataFrame) -> Tuple[nx.Graph, np.ndarray, List[Tuple[int, int]]]:
    """
    Dựng đồ thị mạng lưới giao thông vô hướng (NetworkX) trên hệ tọa độ UTM 48N (mét)
    từ dữ liệu đường OpenStreetMap Hà Nội.
    Các đầu mút đường được làm tròn (snap) về lưới 20m để các ngã tư kết nối liên thông.
    """
    roads_utm = roads_gdf.to_crs(UTM48N)
    G = nx.Graph()

    def snap(x: float, y: float) -> Tuple[int, int]:
        return (int(round(x / 20.0) * 20), int(round(y / 20.0) * 20))

    for _, row in roads_utm.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        lines = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        hw = str(row.get("highway_type") or row.get("highway") or "secondary")
        speed_kmh = ROAD_SPEED_KMH.get(hw, 20.0)
        speed_m_per_min = (speed_kmh * 1000.0) / 60.0
        road_name = str(row.get("name") or "")

        for line in lines:
            if line.geom_type != "LineString" or len(line.coords) < 2:
                continue
            coords = list(line.coords)
            u = snap(coords[0][0], coords[0][1])
            v = snap(coords[-1][0], coords[-1][1])
            if u == v:
                continue
            length_m = float(line.length)
            # Trọng số cạnh = thời gian di chuyển (phút) = chiều dài / vận tốc
            time_min = max(0.05, length_m / speed_m_per_min)
            if G.has_edge(u, v) and G[u][v]["time_min"] <= time_min:
                continue
            G.add_edge(
                u,
                v,
                length_m=length_m,
                time_min=time_min,
                highway=hw,
                name=road_name,
                geom_utm=line,
            )

    nodes_list = list(G.nodes())
    nodes_xy = np.array(nodes_list, dtype=float) if nodes_list else np.empty((0, 2))
    return G, nodes_xy, nodes_list


def compute_multiring_buffers(
    facilities_gdf: gpd.GeoDataFrame,
    wards_gdf: gpd.GeoDataFrame,
    pois_gdf: gpd.GeoDataFrame,
    ring1_m: int = 500,
    ring2_m: int = 1000,
) -> Dict[str, Any]:
    """
    Mức độ 1 — Đa vùng đệm đường chim bay (Multi-ring Euclidean Buffer):
      - Vùng 1 (0 – ring1_m): Rất thuận tiện (mặc định 0–500m)
      - Vùng 2 (ring1_m – ring2_m): Trung bình (mặc định 500–1.000m)
      - Vùng 3 (> ring2_m): Khó tiếp cận / Vùng trắng hạ tầng
    """
    wards_utm = wards_gdf.to_crs(UTM48N)
    study_union = unary_union(wards_utm.geometry)
    total_area_km2 = study_union.area / 1_000_000.0

    pois_utm = pois_gdf.to_crs(UTM48N) if not pois_gdf.empty else gpd.GeoDataFrame(columns=["geometry"], crs=UTM48N)
    total_pois = len(pois_utm)

    if facilities_gdf.empty:
        return {"type": "FeatureCollection", "features": [], "metadata": {}}

    fac_utm = facilities_gdf.to_crs(UTM48N)
    # Tạo vùng đệm gộp (dissolve) và cắt (clip) theo ranh giới khu vực nghiên cứu
    buf1 = unary_union(fac_utm.geometry.buffer(ring1_m)).intersection(study_union)
    buf2_full = unary_union(fac_utm.geometry.buffer(ring2_m)).intersection(study_union)
    ring2_only = buf2_full.difference(buf1)
    white_zone = study_union.difference(buf2_full)

    # Quy đổi diện tích từ m² sang km²
    a1 = buf1.area / 1_000_000.0
    a2 = ring2_only.area / 1_000_000.0
    a3 = white_zone.area / 1_000_000.0

    # Đếm số điểm nhu cầu POI (chung cư, ĐH, BV, TTTM) nằm trong từng vùng đệm
    poi_in_1 = int(pois_utm.geometry.within(buf1).sum()) if total_pois else 0
    poi_in_2 = int(pois_utm.geometry.within(buf2_full).sum()) - poi_in_1 if total_pois else 0
    poi_out = max(0, total_pois - poi_in_1 - poi_in_2)

    records = []
    if not white_zone.is_empty:
        records.append(
            {
                "zone_id": 3,
                "label": f"Khó tiếp cận (> {ring2_m}m — Vùng trắng)",
                "color": "#f43f5e",
                "area_km2": round(a3, 2),
                "area_pct": round((a3 / total_area_km2) * 100.0, 1),
                "poi_count": poi_out,
                "geometry": white_zone,
            }
        )
    if not ring2_only.is_empty:
        records.append(
            {
                "zone_id": 2,
                "label": f"Trung bình ({ring1_m}m – {ring2_m}m)",
                "color": "#f59e0b",
                "area_km2": round(a2, 2),
                "area_pct": round((a2 / total_area_km2) * 100.0, 1),
                "poi_count": poi_in_2,
                "geometry": ring2_only,
            }
        )
    if not buf1.is_empty:
        records.append(
            {
                "zone_id": 1,
                "label": f"Rất thuận tiện (0 – {ring1_m}m)",
                "color": "#10b981",
                "area_km2": round(a1, 2),
                "area_pct": round((a1 / total_area_km2) * 100.0, 1),
                "poi_count": poi_in_1,
                "geometry": buf1,
            }
        )

    out_gdf = gpd.GeoDataFrame(records, crs=UTM48N).to_crs(WGS84)
    return {
        "type": "FeatureCollection",
        "features": json.loads(out_gdf.to_json()).get("features", []),
        "metadata": {
            "ring1_m": ring1_m,
            "ring2_m": ring2_m,
            "total_area_km2": round(total_area_km2, 2),
            "zone1_km2": round(a1, 2),
            "zone1_pct": round((a1 / total_area_km2) * 100.0, 1),
            "zone2_km2": round(a2, 2),
            "zone2_pct": round((a2 / total_area_km2) * 100.0, 1),
            "zone3_km2": round(a3, 2),
            "zone3_pct": round((a3 / total_area_km2) * 100.0, 1),
            "total_pois": total_pois,
            "poi_in_500m": poi_in_1,
            "poi_in_500m_pct": round((poi_in_1 / total_pois) * 100.0, 1) if total_pois else 0.0,
            "poi_in_1000m_pct": round(((poi_in_1 + poi_in_2) / total_pois) * 100.0, 1) if total_pois else 0.0,
        },
    }


def compute_network_isochrone(
    G: nx.Graph,
    nodes_xy: np.ndarray,
    nodes_list: List[Tuple[int, int]],
    pois_gdf: gpd.GeoDataFrame,
    lat: float,
    lon: float,
    cutoffs_min: List[float] = None,
) -> Dict[str, Any]:
    """
    Mức độ 2 — Vùng đẳng thời theo mạng lưới đường thực tế (Network Isochrone: 3, 5, 10 phút):
    Chạy thuật toán Dijkstra từ nút giao gần nhất trên đồ thị đường bộ Hà Nội
    để tìm tất cả các đoạn đường và vùng phục vụ có thể tiếp cận trong 3 / 5 / 10 phút.
    """
    if cutoffs_min is None:
        cutoffs_min = [3.0, 5.0, 10.0]
    cutoffs = sorted(cutoffs_min)
    max_t = cutoffs[-1]

    # Tìm nút giao đường bộ gần vị trí chọn nhất
    pt_utm = gpd.GeoSeries([Point(lon, lat)], crs=WGS84).to_crs(UTM48N).iloc[0]
    dists = np.hypot(nodes_xy[:, 0] - pt_utm.x, nodes_xy[:, 1] - pt_utm.y)
    nearest_idx = int(np.argmin(dists))
    start_node = nodes_list[nearest_idx]
    snap_dist_m = round(float(dists[nearest_idx]), 1)

    # Chạy Dijkstra tìm thời gian ngắn nhất từ nút xuất phát tới mọi nút trong giới hạn max_t phút
    node_times = nx.single_source_dijkstra_path_length(G, start_node, cutoff=max_t, weight="time_min")

    band_colors = {
        cutoffs[0]: "#10b981",  # 3 phút (xanh lá)
        cutoffs[1]: "#facc15",  # 5 phút (vàng)
        cutoffs[2]: "#f97316",  # 10 phút (cam)
    }

    edge_records = []
    band_geoms = {c: [] for c in cutoffs}
    band_len_m = {c: 0.0 for c in cutoffs}

    # Phân nhóm các đoạn đường đi qua được theo từng mốc thời gian
    visited_edges = set()
    for u, t_u in node_times.items():
        for v, edata in G[u].items():
            ekey = (u, v) if u < v else (v, u)
            if ekey in visited_edges:
                continue
            t_v = node_times.get(v)
            if t_v is None:
                continue
            edge_t = max(t_u, t_v)
            if edge_t > max_t:
                continue
            visited_edges.add(ekey)

            assigned_band = cutoffs[-1]
            for c in cutoffs:
                if edge_t <= c:
                    assigned_band = c
                    break

            geom_utm = edata["geom_utm"]
            band_geoms[assigned_band].append(geom_utm)
            band_len_m[assigned_band] += float(edata["length_m"])
            edge_records.append(
                {
                    "time_band_min": assigned_band,
                    "travel_min": round(edge_t, 2),
                    "color": band_colors[assigned_band],
                    "road_name": edata.get("name") or "Đường giao thông",
                    "highway": edata.get("highway") or "",
                    "geometry": geom_utm,
                }
            )

    # Dựng vùng bao đẳng thời (tạo vùng đệm 130m dọc các đoạn đường tiếp cận được rồi gộp lại)
    hull_records = []
    cumulative_geoms = []
    pois_utm = pois_gdf.to_crs(UTM48N) if not pois_gdf.empty else gpd.GeoDataFrame(columns=["geometry"], crs=UTM48N)
    band_stats = []

    for c in cutoffs:
        cumulative_geoms.extend(band_geoms[c])
        if not cumulative_geoms:
            band_stats.append({"minutes": c, "road_km": 0.0, "area_km2": 0.0, "reachable_pois": 0})
            continue
        hull = unary_union([g.buffer(130.0) for g in cumulative_geoms])
        area_km2 = round(hull.area / 1_000_000.0, 2)
        cum_km = round(sum(band_len_m[k] for k in cutoffs if k <= c) / 1000.0, 2)
        r_pois = int(pois_utm.geometry.within(hull).sum()) if not pois_utm.empty else 0
        band_stats.append(
            {
                "minutes": c,
                "color": band_colors[c],
                "road_km": cum_km,
                "area_km2": area_km2,
                "reachable_pois": r_pois,
            }
        )
        hull_records.append(
            {
                "minutes": c,
                "label": f"Đẳng thời {int(c)} phút",
                "color": band_colors[c],
                "area_km2": area_km2,
                "road_km": cum_km,
                "reachable_pois": r_pois,
                "geometry": hull,
            }
        )

    # Sắp xếp vùng lớn (10 phút) vẽ trước, vùng nhỏ (3 phút) vẽ đè lên trên cho dễ nhìn
    hull_records.sort(key=lambda r: r["minutes"], reverse=True)
    hulls_fc = (
        json.loads(gpd.GeoDataFrame(hull_records, crs=UTM48N).to_crs(WGS84).to_json())
        if hull_records
        else {"type": "FeatureCollection", "features": []}
    )
    roads_fc = (
        json.loads(gpd.GeoDataFrame(edge_records, crs=UTM48N).to_crs(WGS84).to_json())
        if edge_records
        else {"type": "FeatureCollection", "features": []}
    )

    return {
        "origin": {"lat": lat, "lon": lon, "snap_dist_m": snap_dist_m},
        "hulls": hulls_fc,
        "roads": roads_fc,
        "stats": band_stats,
    }


def compute_ward_accessibility(
    ev_gdf: gpd.GeoDataFrame,
    parking_gdf: gpd.GeoDataFrame,
    wards_gdf: gpd.GeoDataFrame,
    pois_gdf: gpd.GeoDataFrame,
    facility_filter: str = "all",
) -> Dict[str, Any]:
    """
    Mức độ 3 — Bản đồ Choropleth đánh giá khả năng tiếp cận theo 30 Quận/Huyện TP. Hà Nội:
    Tính mật độ điểm/km², tỷ lệ % diện tích phủ bán kính 500m & 1.000m, tỷ lệ POI phủ 500m
    và phân chia thành 4 nhóm: Rất tốt – Khá – Trung bình – Thiếu hụt nghiêm trọng.
    """
    wards_utm = wards_gdf.to_crs(UTM48N).copy()
    ev_utm = ev_gdf.to_crs(UTM48N) if not ev_gdf.empty else gpd.GeoDataFrame(columns=["ward", "geometry"], crs=UTM48N)
    pk_utm = parking_gdf.to_crs(UTM48N) if not parking_gdf.empty else gpd.GeoDataFrame(columns=["ward", "geometry"], crs=UTM48N)
    pois_utm = pois_gdf.to_crs(UTM48N) if not pois_gdf.empty else gpd.GeoDataFrame(columns=["ward", "geometry"], crs=UTM48N)

    # Lọc đối tượng phân tích: tất cả, chỉ điểm sạc EV hoặc chỉ bãi đỗ xe
    if facility_filter == "ev":
        active_utm = ev_utm
    elif facility_filter == "parking":
        active_utm = pk_utm
    else:
        active_utm = gpd.GeoDataFrame(
            {"geometry": list(ev_utm.geometry) + list(pk_utm.geometry)}, crs=UTM48N
        )

    # Tạo vùng đệm tổng 500m và 1.000m cho toàn thành phố
    buf_500 = unary_union(active_utm.geometry.buffer(500.0)) if not active_utm.empty else None
    buf_1000 = unary_union(active_utm.geometry.buffer(1000.0)) if not active_utm.empty else None

    rows = []
    group_counts = {k: 0 for k in GROUP_META}

    for _, wrow in wards_utm.iterrows():
        wname = str(wrow["ward"])
        wgeom = wrow.geometry
        area_km2 = wgeom.area / 1_000_000.0
        pop_k = int(wrow.get("population_k") or 30)

        ev_c = int((ev_utm["ward"] == wname).sum()) if "ward" in ev_utm.columns else 0
        pk_c = int((pk_utm["ward"] == wname).sum()) if "ward" in pk_utm.columns else 0
        active_c = ev_c if facility_filter == "ev" else (pk_c if facility_filter == "parking" else (ev_c + pk_c))
        density_km2 = round(active_c / area_km2, 2) if area_km2 > 0 else 0.0

        # Tỷ lệ % diện tích Quận/Huyện nằm trong vùng đệm 500m và 1.000m
        cov_500 = (
            round(min(100.0, (buf_500.intersection(wgeom).area / wgeom.area) * 100.0), 1)
            if buf_500 is not None and wgeom.area > 0
            else 0.0
        )
        cov_1000 = (
            round(min(100.0, (buf_1000.intersection(wgeom).area / wgeom.area) * 100.0), 1)
            if buf_1000 is not None and wgeom.area > 0
            else 0.0
        )

        # Tỷ lệ % POI (chung cư, ĐH, BV, TTTM) trong Quận/Huyện được phủ trong 500m
        w_pois = pois_utm[pois_utm["ward"] == wname] if "ward" in pois_utm.columns else pois_utm.iloc[0:0]
        poi_c = int(len(w_pois))
        poi_cov_500 = (
            round((int(w_pois.geometry.within(buf_500).sum()) / poi_c) * 100.0, 1)
            if poi_c > 0 and buf_500 is not None
            else cov_500
        )

        # Chỉ số tiếp cận tổng hợp (0–100) và phân loại 4 nhóm theo % diện tích phủ 500m
        density_score = min(100.0, density_km2 * 18.0)
        acc_index = round(0.50 * cov_500 + 0.30 * density_score + 0.20 * poi_cov_500, 1)
        group_label, group_color = _classify_ward_group(cov_500)
        group_counts[group_label] += 1

        rows.append(
            {
                "ward": wname,
                "area_km2": round(area_km2, 2),
                "population_k": pop_k,
                "ev_count": ev_c,
                "parking_count": pk_c,
                "active_count": active_c,
                "density_km2": density_km2,
                "cov_500m_pct": cov_500,
                "cov_1000m_pct": cov_1000,
                "poi_count": poi_c,
                "poi_cov_500m_pct": poi_cov_500,
                "accessibility_index": acc_index,
                "group_label": group_label,
                "group_color": group_color,
                "geometry": wgeom,
            }
        )

    out_gdf = gpd.GeoDataFrame(rows, crs=UTM48N).to_crs(WGS84)
    summary_list = sorted(
        [{k: v for k, v in r.items() if k != "geometry"} for r in rows],
        key=lambda x: x["accessibility_index"],
        reverse=True,
    )

    return {
        "type": "FeatureCollection",
        "features": json.loads(out_gdf.to_json()).get("features", []),
        "metadata": {
            "facility_filter": facility_filter,
            "ward_count": len(rows),
            "avg_index": round(float(np.mean([r["accessibility_index"] for r in rows])), 1) if rows else 0.0,
            "group_counts": [
                {"group": g, "count": group_counts[g], "color": GROUP_META[g]["color"]}
                for g in ("Rất tốt", "Khá", "Trung bình", "Thiếu hụt nghiêm trọng")
            ],
            "wards": summary_list,
        },
    }


def compute_ev_demand_forecast(
    ev_gdf: gpd.GeoDataFrame,
    wards_gdf: gpd.GeoDataFrame,
    pois_gdf: gpd.GeoDataFrame,
    target_year: int = 2030,
    annual_growth_pct: float = 32.0,
    evs_per_public_port: int = 15,
) -> Dict[str, Any]:
    """
    Mô hình Dự báo Nhu cầu Sạc xe điện & Đề xuất Vị trí Mở mới giai đoạn 2026–2030:
      - Tăng trưởng kép: N_EV(T) = N_EV(2026) * (1 + r)^(T - 2026)
      - Chuẩn quy hoạch IEA: 1 cổng sạc công cộng phục vụ 15 xe điện (evs_per_public_port=15)
      - Tính số cổng sạc thiếu hụt (ports_deficit), hệ số quá tải (overload_ratio) theo 30 Quận/Huyện
      - Tự động đề xuất Top 10 vị trí mở mới trạm sạc tại các cụm chung cư/POI chưa được phủ 500m
    """
    base_year = 2026
    years_ahead = max(0, target_year - base_year)
    growth_factor = (1.0 + annual_growth_pct / 100.0) ** years_ahead

    wards_utm = wards_gdf.to_crs(UTM48N).copy()
    ev_utm = ev_gdf.to_crs(UTM48N) if not ev_gdf.empty else gpd.GeoDataFrame(columns=["ward", "ports", "geometry"], crs=UTM48N)
    pois_utm = pois_gdf.to_crs(UTM48N) if not pois_gdf.empty else gpd.GeoDataFrame(columns=["ward", "name", "category_vi", "geometry"], crs=UTM48N)

    current_ports_total = int(ev_utm["ports"].fillna(4).sum()) if "ports" in ev_utm.columns and not ev_utm.empty else int(len(ev_utm) * 4)

    # Dự báo chi tiết từng Quận/Huyện (tính trước để chuỗi thời gian khớp 100% với tổng 30 Quận/Huyện)
    district_rows = []
    base_ev_by_district = []
    for _, wrow in wards_utm.iterrows():
        wname = str(wrow["ward"])
        pop_k = int(wrow.get("population_k") or 200)
        sub_ev = ev_utm[ev_utm["ward"] == wname] if "ward" in ev_utm.columns else ev_utm.iloc[0:0]
        cur_stations = int(len(sub_ev))
        cur_ports = int(sub_ev["ports"].fillna(4).sum()) if "ports" in sub_ev.columns and not sub_ev.empty else cur_stations * 4

        # Hệ số mật độ đô thị (quận nội thành có tỷ lệ xe điện cao hơn ngoại thành ~1.35x)
        area_km2 = max(1.0, wrow.geometry.area / 1_000_000.0)
        pop_dens = (pop_k * 1000.0) / area_km2
        urban_factor = 1.35 if pop_dens > 10000 else (1.0 if pop_dens > 3000 else 0.65)

        ev_2026 = int(round(pop_k * 1000 * 0.0085 * urban_factor))
        base_ev_by_district.append((ev_2026, cur_ports))
        ev_target = int(round(ev_2026 * growth_factor))
        ports_needed = max(4, int(round(ev_target / max(1, evs_per_public_port))))
        ports_deficit = max(0, ports_needed - cur_ports)
        stations_to_add = int(np.ceil(ports_deficit / 6.0)) if ports_deficit > 0 else 0
        overload_ratio = round(ports_needed / max(1, cur_ports), 1)

        if overload_ratio <= 1.2:
            pressure_label, pressure_color = "Đáp ứng tốt", "#10b981"
        elif overload_ratio <= 2.5:
            pressure_label, pressure_color = "Cảnh báo quá tải", "#facc15"
        elif overload_ratio <= 5.0:
            pressure_label, pressure_color = "Quá tải cao", "#f97316"
        else:
            pressure_label, pressure_color = "Quá tải nghiêm trọng", "#ef4444"

        district_rows.append(
            {
                "ward": wname,
                "current_stations": cur_stations,
                "current_ports": cur_ports,
                "ev_forecast": ev_target,
                "ports_needed": ports_needed,
                "ports_deficit": ports_deficit,
                "stations_to_add": stations_to_add,
                "overload_ratio": overload_ratio,
                "pressure_label": pressure_label,
                "pressure_color": pressure_color,
                "geometry": wrow.geometry,
            }
        )

    # Chuỗi thời gian dự báo toàn thành phố từ 2026 -> 2030 (cộng dồn đồng nhất từ 30 Quận/Huyện)
    timeline = []
    for yr in range(2026, 2031):
        gf = (1.0 + annual_growth_pct / 100.0) ** (yr - base_year)
        ev_yr = sum(int(round(ev0 * gf)) for ev0, _ in base_ev_by_district)
        needed_yr = sum(max(4, int(round(int(round(ev0 * gf)) / max(1, evs_per_public_port)))) for ev0, _ in base_ev_by_district)
        deficit_yr = sum(max(0, max(4, int(round(int(round(ev0 * gf)) / max(1, evs_per_public_port)))) - cp) for ev0, cp in base_ev_by_district)
        timeline.append(
            {
                "year": yr,
                "ev_vehicles": ev_yr,
                "ports_needed": needed_yr,
                "current_ports": current_ports_total,
                "ports_deficit": deficit_yr,
            }
        )

    out_gdf = gpd.GeoDataFrame(district_rows, crs=UTM48N).to_crs(WGS84)

    # Đề xuất Top 10 vị trí mở mới trạm sạc (chọn cụm POI ngoài vùng phủ 500m của EV hiện tại)
    recommended_sites: List[Dict[str, Any]] = []
    if not pois_utm.empty:
        ev_buf500 = unary_union(ev_utm.geometry.buffer(500.0)) if not ev_utm.empty else None
        uncovered_pois = (
            pois_utm[~pois_utm.geometry.within(ev_buf500)].copy().reset_index(drop=True)
            if ev_buf500 is not None
            else pois_utm.copy().reset_index(drop=True)
        )
        if not uncovered_pois.empty:
            ev_union = unary_union(ev_utm.geometry) if not ev_utm.empty else None
            coords = np.array([(p.x, p.y) for p in uncovered_pois.geometry])
            # Chấm điểm từng POI chưa có sạc: số POI lân cận trong 800m + khoảng cách tới trạm sạc gần nhất
            scores = []
            for i, row in uncovered_pois.iterrows():
                dists_poi = np.hypot(coords[:, 0] - coords[i, 0], coords[:, 1] - coords[i, 1])
                nearby_pois = int((dists_poi <= 800.0).sum())
                dist_ev = float(row.geometry.distance(ev_union)) if ev_union is not None else 2000.0
                score = nearby_pois * 15.0 + min(3000.0, dist_ev) / 100.0
                scores.append((score, nearby_pois, round(dist_ev, 0), i))

            scores.sort(key=lambda x: x[0], reverse=True)
            chosen_xy: List[Tuple[float, float]] = []
            uncovered_wgs = uncovered_pois.to_crs(WGS84)
            for sc, nb_pois, d_ev, idx in scores:
                px, py = coords[idx, 0], coords[idx, 1]
                # Giữ khoảng cách tối thiểu 1.500m giữa các vị trí đề xuất để phân bổ đều
                if any(np.hypot(px - cx, py - cy) < 1500.0 for cx, cy in chosen_xy):
                    continue
                chosen_xy.append((px, py))
                w_row = uncovered_wgs.iloc[idx]
                recommended_sites.append(
                    {
                        "rank": len(recommended_sites) + 1,
                        "name": str(w_row["name"]),
                        "category": str(w_row.get("category_vi") or "Điểm nhu cầu"),
                        "ward": str(w_row.get("ward") or "Hà Nội"),
                        "nearby_pois_800m": nb_pois,
                        "dist_nearest_ev_m": int(d_ev),
                        "suggested_ports": max(4, min(16, int(round(nb_pois * 1.5 * growth_factor)))),
                        "lat": round(float(w_row.geometry.y), 5),
                        "lon": round(float(w_row.geometry.x), 5),
                    }
                )
                if len(recommended_sites) >= 10:
                    break

    total_ev_target = sum(r["ev_forecast"] for r in district_rows)
    total_ports_needed = sum(r["ports_needed"] for r in district_rows)
    total_ports_deficit = sum(r["ports_deficit"] for r in district_rows)
    total_stations_add = sum(r["stations_to_add"] for r in district_rows)

    summary_districts = sorted(
        [{k: v for k, v in r.items() if k != "geometry"} for r in district_rows],
        key=lambda x: x["ports_deficit"],
        reverse=True,
    )

    return {
        "type": "FeatureCollection",
        "features": json.loads(out_gdf.to_json()).get("features", []),
        "metadata": {
            "target_year": target_year,
            "annual_growth_pct": annual_growth_pct,
            "evs_per_public_port": evs_per_public_port,
            "total_ev_forecast": total_ev_target,
            "current_ports": current_ports_total,
            "total_ports_needed": total_ports_needed,
            "total_ports_deficit": total_ports_deficit,
            "total_stations_to_add": total_stations_add,
            "timeline": timeline,
            "recommended_sites": recommended_sites,
            "districts": summary_districts,
        },
    }
