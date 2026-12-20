"""
Giai đoạn 1: Thu thập dữ liệu thực tế toàn bộ 30 Quận/Huyện TP. Hà Nội từ OpenStreetMap:
  - wards.geojson       : 30 Quận/Huyện/Thị xã chuẩn GADM 4.1 (giữ nguyên)
  - ev_charging.geojson : Toàn bộ điểm sạc EV (amenity=charging_station) trên 30 Quận/Huyện Hà Nội
  - parking.geojson     : Toàn bộ bãi đỗ xe (amenity=parking) trên 30 Quận/Huyện Hà Nội
  - pois.geojson        : Toàn bộ điểm POI nhu cầu (Chung cư, ĐH, BV, TTTM) trên 30 Quận/Huyện Hà Nội
"""
import asyncio
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import geopandas as gpd
import httpx
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WGS84 = "EPSG:4326"
OUT_DIR = ROOT / "backend" / "data" / "accessibility"
HANOI_FULL_BBOX = "20.55,105.28,21.39,106.03"


async def query_overpass(query: str) -> Dict[str, Any]:
    urls = [
        "https://overpass.openstreetmap.fr/api/interpreter",
        "https://overpass.osm.jp/api/interpreter",
        "https://overpass-api.de/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]
    headers = {"User-Agent": "HanoiEVParkingWebGIS30/1.0"}
    last_err = ""
    async with httpx.AsyncClient(timeout=75.0, headers=headers) as client:
        for url in urls:
            try:
                resp = await client.post(url, data={"data": query})
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:
                last_err = f"{url}: {exc}"
                print(f"Mirror failed: {last_err}")
                await asyncio.sleep(1.5)
                continue
    raise RuntimeError(f"Overpass API failed: {last_err}")


async def fetch_ev_all_hanoi() -> gpd.GeoDataFrame:
    query = f"""
    [out:json][timeout:60];
    (
      node["amenity"="charging_station"]({HANOI_FULL_BBOX});
      way["amenity"="charging_station"]({HANOI_FULL_BBOX});
    );
    out center;
    """
    data = await query_overpass(query)
    records = []
    seen = set()
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        rid = f"OSM-{el.get('type','n')[0]}{el['id']}"
        if rid in seen:
            continue
        seen.add(rid)
        cap_m = re.search(r"(\d+)", str(tags.get("capacity") or "4"))
        ports = int(cap_m.group(1)) if cap_m else 4
        records.append(
            {
                "id": rid,
                "osm_id": f"{el.get('type','node')}/{el['id']}",
                "name": tags.get("name") or tags.get("brand") or "Trạm sạc xe điện (OSM)",
                "facility_type": "ev",
                "operator": tags.get("operator") or tags.get("brand") or "Khác",
                "power_kw": 60.0,
                "ports": ports,
                "address": tags.get("addr:street") or tags.get("addr:full") or "Hà Nội (OSM)",
                "lon": float(lon),
                "lat": float(lat),
                "geometry": Point(float(lon), float(lat)),
            }
        )
    return gpd.GeoDataFrame(records, crs=WGS84)


async def fetch_parking_all_hanoi() -> gpd.GeoDataFrame:
    query = f"""
    [out:json][timeout:60];
    (
      node["amenity"="parking"]({HANOI_FULL_BBOX});
      way["amenity"="parking"]({HANOI_FULL_BBOX});
    );
    out center 850;
    """
    data = await query_overpass(query)
    records = []
    seen = set()
    pk_label_map = {
        "underground": "Hầm gửi xe",
        "multi-storey": "Bãi đỗ nhiều tầng",
        "surface": "Bãi đỗ ngoài trời",
        "rooftop": "Bãi đỗ tầng thượng",
    }
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        rid = f"PK-{el.get('type','n')[0]}{el['id']}"
        if rid in seen:
            continue
        seen.add(rid)
        cap_m = re.search(r"(\d+)", str(tags.get("capacity") or ""))
        pk_type = tags.get("parking") or "surface"
        pk_label = pk_label_map.get(pk_type, "Bãi đỗ xe")
        records.append(
            {
                "id": rid,
                "osm_id": f"{el.get('type','node')}/{el['id']}",
                "name": tags.get("name") or tags.get("operator") or f"{pk_label} (OSM)",
                "facility_type": "parking",
                "parking_type": pk_type,
                "parking_label": pk_label,
                "capacity": int(cap_m.group(1)) if cap_m else 30,
                "fee": tags.get("fee") or "unknown",
                "access": tags.get("access") or "public",
                "operator": tags.get("operator") or "Khác",
                "address": tags.get("addr:street") or tags.get("addr:full") or "Hà Nội (OSM)",
                "lon": float(lon),
                "lat": float(lat),
                "geometry": Point(float(lon), float(lat)),
            }
        )
    return gpd.GeoDataFrame(records, crs=WGS84)


async def fetch_pois_all_hanoi() -> gpd.GeoDataFrame:
    query = f"""
    [out:json][timeout:60];
    (
      node["amenity"~"^(hospital|university|college)$"]({HANOI_FULL_BBOX});
      way["amenity"~"^(hospital|university|college)$"]({HANOI_FULL_BBOX});
      node["shop"="mall"]({HANOI_FULL_BBOX});
      way["shop"="mall"]({HANOI_FULL_BBOX});
      way["building"="apartments"]["name"]({HANOI_FULL_BBOX});
    );
    out center 600;
    """
    data = await query_overpass(query)
    records = []
    seen = set()
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        rid = f"POI-{el.get('type','n')[0]}{el['id']}"
        if rid in seen:
            continue
        seen.add(rid)
        if tags.get("shop") == "mall":
            cat, cat_vi = "mall", "Trung tâm thương mại"
        elif tags.get("amenity") == "hospital":
            cat, cat_vi = "hospital", "Bệnh viện"
        elif tags.get("amenity") in ("university", "college"):
            cat, cat_vi = "university", "Trường Đại học"
        else:
            cat, cat_vi = "apartments", "Chung cư cao tầng"
        records.append(
            {
                "id": rid,
                "name": tags.get("name") or cat_vi,
                "category": cat,
                "category_vi": cat_vi,
                "lon": float(lon),
                "lat": float(lat),
                "geometry": Point(float(lon), float(lat)),
            }
        )
    return gpd.GeoDataFrame(records, crs=WGS84)


async def main() -> None:
    print("1/3. Đang tải toàn bộ Điểm sạc EV trên 30 Quận/Huyện TP. Hà Nội...")
    ev = await fetch_ev_all_hanoi()
    ev.to_file(OUT_DIR / "ev_charging.geojson", driver="GeoJSON")
    print(f"     -> Đã tải {len(ev)} điểm sạc EV!")

    print("2/3. Đang tải toàn bộ Bãi đỗ xe trên 30 Quận/Huyện TP. Hà Nội...")
    pk = await fetch_parking_all_hanoi()
    pk.to_file(OUT_DIR / "parking.geojson", driver="GeoJSON")
    print(f"     -> Đã tải {len(pk)} bãi đỗ xe!")

    print("3/3. Đang tải toàn bộ Điểm nhu cầu POI trên 30 Quận/Huyện TP. Hà Nội...")
    poi = await fetch_pois_all_hanoi()
    poi.to_file(OUT_DIR / "pois.geojson", driver="GeoJSON")
    print(f"     -> Đã tải {len(poi)} điểm POI!")


if __name__ == "__main__":
    asyncio.run(main())
