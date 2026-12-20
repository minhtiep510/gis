# WebGIS Hà Nội — Phân bố Điểm sạc Xe điện / Bãi đỗ xe & Đánh giá Khả năng tiếp cận

Ứng dụng **WebGIS gọn nhẹ, chạy trực tiếp in-memory** bằng **Python + GeoPandas + Shapely + NetworkX + FastAPI** và **React + Vite + Leaflet + Recharts** (không cần cài đặt PostgreSQL/PostGIS), sử dụng 100% dữ liệu thực tế OpenStreetMap tại TP. Hà Nội.

## Kiến trúc hệ thống

```mermaid
flowchart TD
    A["1. Thu thập dữ liệu<br/>OpenStreetMap (Overpass API)"]
    B["2. Xử lý dữ liệu<br/>Python + GeoPandas + Shapely (EPSG:4326 / UTM 48N)"]
    C["3. Phân tích GIS (In-memory)<br/>Multi-ring Buffer • Network Isochrone • Choropleth 52 Phường • Point Check"]
    D["4. WebGIS Dashboard<br/>FastAPI + React + Leaflet + Recharts"]
    A --> B --> C --> D
```

## Dữ liệu thực tế đã làm sạch (`backend/data/accessibility/`)
- **`wards.geojson`**: 52 Phường/Xã thực tế TP. Hà Nội (`376,82 km²`)
- **`ev_charging.geojson`**: 166 điểm sạc xe điện (`amenity=charging_station`)
- **`parking.geojson`**: 433 bãi đỗ xe (`amenity=parking`)
- **`pois.geojson`**: 393 điểm nhu cầu (Chung cư, Đại học, Bệnh viện, TTTM)
- **`roads.geojson`**: 5.436 đoạn đường thực tế (`920,68 km`, đồ thị 4.418 nút giao)

## Hướng dẫn chạy ứng dụng (2 lệnh duy nhất)
```powershell
# Terminal 1 — Backend API (http://127.0.0.1:8888/docs)
backend\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8888 --reload

# Terminal 2 — Frontend WebGIS (http://127.0.0.1:5174)
npm --prefix frontend run dev -- --port 5174
```
"# gis" 
