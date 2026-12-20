import React, { useEffect, useRef } from 'react';
import L from 'leaflet';

const BASEMAPS = {
  osm: {
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
  },
  satellite: {
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles &copy; Esri',
  },
  light: {
    url: 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
    attribution: '&copy; OpenStreetMap &copy; CARTO',
  },
  dark: {
    url: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    attribution: '&copy; OpenStreetMap &copy; CARTO',
  },
};

export default function MapView({
  basemap,
  facilities,
  pois,
  bufferData,
  isochroneData,
  wardsData,
  forecastData,
  pointCheckResult,
  layers,
  onMapClick,
  flyToTarget,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const tileLayerRef = useRef(null);
  const refs = useRef({
    wards: null,
    buffer: null,
    isoHulls: null,
    isoRoads: null,
    isoOrigin: null,
    pois: null,
    facilities: null,
    pointCheck: null,
    forecast: null,
  });

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [20.99, 105.70],
      zoom: 10,
      zoomControl: false,
    });
    L.control.zoom({ position: 'topright' }).addTo(map);
    L.control.scale({ position: 'bottomright', imperial: false }).addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Map click -> Point Accessibility Tool or Network Isochrone
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const handler = (e) => {
      if (onMapClick) {
        onMapClick(e.latlng.lat, e.latlng.lng, 'Vị trí chọn trên bản đồ');
      }
    };
    map.on('click', handler);
    return () => map.off('click', handler);
  }, [onMapClick]);

  // Basemap
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (tileLayerRef.current) map.removeLayer(tileLayerRef.current);
    const cfg = BASEMAPS[basemap] || BASEMAPS.osm;
    tileLayerRef.current = L.tileLayer(cfg.url, {
      attribution: cfg.attribution,
      maxZoom: 19,
    }).addTo(map);
    tileLayerRef.current.bringToBack();
  }, [basemap]);

  // Ward Choropleth (colored by % area covered within 500m)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.wards) {
      map.removeLayer(refs.current.wards);
      refs.current.wards = null;
    }
    if (!wardsData?.features?.length) return;

    const showChoropleth = layers.choropleth;
    const layer = L.geoJSON(wardsData, {
      style: (feat) => {
        const p = feat.properties || {};
        if (showChoropleth) {
          return {
            color: '#0f172a',
            weight: 1.2,
            fillColor: p.group_color || '#38bdf8',
            fillOpacity: 0.45,
          };
        }
        return {
          color: basemap === 'dark' ? '#94a3b8' : '#334155',
          weight: 1.1,
          dashArray: '4, 4',
          fillOpacity: 0,
        };
      },
      onEachFeature: (feat, lyr) => {
        const p = feat.properties || {};
        if (showChoropleth) {
          lyr.on({
            mouseover: () => lyr.setStyle({ weight: 2.3, color: '#ffffff' }),
            mouseout: () => layer.resetStyle(lyr),
          });
          lyr.bindPopup(
            `<div class="popup-card">
              <span class="popup-badge" style="background:${p.group_color}28;color:${p.group_color};border:1px solid ${p.group_color}">
                ${p.group_label} (Phủ 500m: ${p.cov_500m_pct}%)
              </span>
              <div class="popup-title">${p.ward}</div>
              <div class="popup-meta">
                <span>Phủ vùng đệm 500m: <b>${p.cov_500m_pct}%</b> | 1.000m: <b>${p.cov_1000m_pct}%</b></span>
                <span>Điểm sạc EV: <b>${p.ev_count}</b> • Bãi đỗ xe: <b>${p.parking_count}</b></span>
                <span>Mật độ phục vụ: <b>${p.density_km2} điểm/km²</b></span>
                <span>POI chung cư/trường/BV phủ 500m: <b>${p.poi_cov_500m_pct}%</b></span>
              </div>
            </div>`
          );
        } else {
          lyr.bindTooltip(`${p.ward} (Phủ 500m: ${p.cov_500m_pct}%)`, { sticky: true });
        }
      },
    }).addTo(map);

    refs.current.wards = layer;
  }, [wardsData, layers.choropleth, basemap]);

  // Multi-ring Buffer: Independent 500m (green) & 1000m (light yellow) toggles
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.buffer) {
      map.removeLayer(refs.current.buffer);
      refs.current.buffer = null;
    }
    if ((!layers.ring500 && !layers.ring1000) || !bufferData?.features?.length) return;

    const filteredFeatures = bufferData.features.filter((f) => {
      const zid = f.properties?.zone_id;
      if (zid === 1) return layers.ring500;
      if (zid === 2) return layers.ring1000;
      return false;
    });
    if (!filteredFeatures.length) return;

    const layer = L.geoJSON(
      { type: 'FeatureCollection', features: filteredFeatures },
      {
        interactive: false,
        style: (feat) => {
          const zid = feat.properties?.zone_id;
          if (zid === 1) {
            return {
              color: '#16a34a',
              weight: 1.4,
              fillColor: '#22c55e',
              fillOpacity: 0.34,
            };
          }
          return {
            color: '#eab308',
            weight: 1.2,
            fillColor: '#fef08a',
            fillOpacity: 0.32,
          };
        },
      }
    ).addTo(map);

    refs.current.buffer = layer;
  }, [bufferData, layers.ring500, layers.ring1000]);

  // Level 2: Network Isochrone (3 / 5 / 10 min)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    ['isoHulls', 'isoRoads', 'isoOrigin'].forEach((k) => {
      if (refs.current[k]) {
        map.removeLayer(refs.current[k]);
        refs.current[k] = null;
      }
    });
    if (!layers.isochrone || !isochroneData) return;

    if (isochroneData.hulls?.features?.length) {
      refs.current.isoHulls = L.geoJSON(isochroneData.hulls, {
        interactive: false,
        style: (feat) => ({
          color: feat.properties?.color,
          weight: 1.4,
          fillColor: feat.properties?.color,
          fillOpacity: 0.2,
        }),
      }).addTo(map);
    }
    if (isochroneData.roads?.features?.length) {
      refs.current.isoRoads = L.geoJSON(isochroneData.roads, {
        interactive: false,
        style: (feat) => {
          const p = feat.properties || {};
          return {
            color: p.color || '#10b981',
            weight: p.time_band_min <= 3 ? 3.2 : p.time_band_min <= 5 ? 2.4 : 1.7,
            opacity: 0.9,
          };
        },
      }).addTo(map);
    }
  }, [isochroneData, layers.isochrone]);

  // Demand POIs (Apartments, Universities, Hospitals, Malls) — click to measure accessibility!
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.pois) {
      map.removeLayer(refs.current.pois);
      refs.current.pois = null;
    }
    if (!layers.pois || !pois?.features?.length) return;

    const group = L.layerGroup();
    const catColors = {
      mall: '#ec4899',
      hospital: '#ef4444',
      university: '#8b5cf6',
      apartments: '#0891b2',
    };

    pois.features.forEach((feat) => {
      const [lon, lat] = feat.geometry.coordinates;
      const p = feat.properties || {};
      const m = L.circleMarker([lat, lon], {
        radius: 5,
        color: '#ffffff',
        weight: 1.2,
        fillColor: catColors[p.category] || '#8b5cf6',
        fillOpacity: 0.9,
      });
      m.bindTooltip(`${p.category_vi}: ${p.name} (Click để đo tiếp cận)`, { direction: 'top' });
      m.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        if (onMapClick) {
          onMapClick(lat, lon, `${p.category_vi}: ${p.name}`);
        }
      });
      m.addTo(group);
    });
    group.addTo(map);
    refs.current.pois = group;
  }, [pois, layers.pois, onMapClick]);

  // Facilities: Independent EV (green lightning icon) & Parking (blue P icon)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.facilities) {
      map.removeLayer(refs.current.facilities);
      refs.current.facilities = null;
    }
    if ((!layers.ev && !layers.parking) || !facilities?.features?.length) return;

    const group = L.layerGroup();
    facilities.features.forEach((feat) => {
      const [lon, lat] = feat.geometry.coordinates;
      const p = feat.properties || {};
      const isEv = p.facility_type === 'ev';
      if (isEv && !layers.ev) return;
      if (!isEv && !layers.parking) return;

      const icon = isEv
        ? L.divIcon({
            className: '',
            html: `<div class="station-marker ev" style="width:22px;height:22px;font-size:11px;background:#10b981;color:#fff">⚡</div>`,
            iconSize: [22, 22],
            iconAnchor: [11, 11],
          })
        : L.divIcon({
            className: '',
            html: `<div class="station-marker" style="width:20px;height:20px;font-size:11px;font-weight:800;background:#2563eb;color:#fff;border-radius:5px">P</div>`,
            iconSize: [20, 20],
            iconAnchor: [10, 10],
          });

      const details = isEv
        ? `<span>Đơn vị: <b>${p.operator || 'Khác'}</b> • Công suất: <b>${p.power_kw || 60} kW</b></span>`
        : `<span>Loại bãi: <b>${p.parking_label || 'Bãi đỗ xe'}</b> • Sức chứa: <b>${p.capacity || 30} xe</b></span>`;

      L.marker([lat, lon], { icon })
        .bindPopup(
          `<div class="popup-card">
            <span class="popup-badge ${isEv ? 'ev' : ''}" style="${
            isEv ? '' : 'background:rgba(37,99,235,0.2);color:#60a5fa;border:1px solid #3b82f6'
          }">${isEv ? '⚡ Điểm sạc xe điện' : '🅿 Bãi đỗ xe'}</span>
            <div class="popup-title">${p.name}</div>
            <div class="popup-meta">
              ${details}
              <span>Phường/Xã: <b>${p.ward}</b></span>
            </div>
          </div>`
        )
        .addTo(group);
    });

    group.addTo(map);
    refs.current.facilities = group;
  }, [facilities, layers.ev, layers.parking]);

  // Point Accessibility Measurement Overlay (Pin + dashed lines to nearest EV & Parking)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.pointCheck) {
      map.removeLayer(refs.current.pointCheck);
      refs.current.pointCheck = null;
    }
    if (!pointCheckResult?.point) return;

    const group = L.layerGroup();
    const { lat, lon, label, ward } = pointCheckResult.point;
    const ev = pointCheckResult.nearest_ev;
    const pk = pointCheckResult.nearest_parking;

    // Vẽ 2 vòng tròn bán kính tham chiếu 500m (xanh lá) và 1.000m (vàng cam) quanh điểm vừa click
    L.circle([lat, lon], {
      radius: 1000,
      color: '#f59e0b',
      weight: 1.6,
      dashArray: '6, 6',
      fillColor: '#fef08a',
      fillOpacity: 0.08,
      interactive: false,
    }).addTo(group);

    L.circle([lat, lon], {
      radius: 500,
      color: '#10b981',
      weight: 2,
      dashArray: '5, 5',
      fillColor: '#10b981',
      fillOpacity: 0.12,
      interactive: false,
    }).addTo(group);

    if (ev) {
      const evLine = ev.route_coords?.length >= 2 ? ev.route_coords : [[lat, lon], [ev.lat, ev.lon]];
      L.polyline(evLine, { color: '#10b981', weight: 4.2, opacity: 0.92 }).addTo(group);
    }
    if (pk) {
      const pkLine = pk.route_coords?.length >= 2 ? pk.route_coords : [[lat, lon], [pk.lat, pk.lon]];
      L.polyline(pkLine, { color: '#2563eb', weight: 3.6, opacity: 0.88, dashArray: '8, 5' }).addTo(group);
    }

    const pin = L.divIcon({
      className: '',
      html: `<div class="gap-pin" style="background:${pointCheckResult.overall_color};border-color:#fff">📍</div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });

    const marker = L.marker([lat, lon], { icon: pin }).addTo(group);
    marker
      .bindPopup(
        `<div class="popup-card">
          <span class="popup-badge" style="background:${pointCheckResult.overall_color}28;color:${pointCheckResult.overall_color};border:1px solid ${pointCheckResult.overall_color}">
            Mức độ thuận tiện: ${pointCheckResult.overall_grade}
          </span>
          <div class="popup-title">${label}</div>
          <div class="popup-meta">
            <span>Quận/Huyện: <b>${ward}</b></span>
            <span>⚡ Trạm sạc (đường đi): <b>${ev ? `${ev.distance_m} m (~${ev.duration_min} phút)` : '—'}</b> (${pointCheckResult.ev_grade})</span>
            <span style="font-size:10.5px;color:#94a3b8">${ev ? `${ev.name} • Chim bay: ${ev.euclidean_m} m` : ''}</span>
            <span>🅿 Bãi đỗ (đường đi): <b>${pk ? `${pk.distance_m} m (~${pk.duration_min} phút)` : '—'}</b> (${pointCheckResult.parking_grade})</span>
            <span style="font-size:10.5px;color:#94a3b8">${pk ? `${pk.name} • Chim bay: ${pk.euclidean_m} m` : ''}</span>
          </div>
        </div>`
      )
      .openPopup();

    group.addTo(map);
    refs.current.pointCheck = group;
  }, [pointCheckResult]);

  // Forecast Layer (2026-2030 EV Pressure Choropleth + Top 10 Recommended New Station Pins)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (refs.current.forecast) {
      map.removeLayer(refs.current.forecast);
      refs.current.forecast = null;
    }
    if (!layers.forecast || !forecastData?.features?.length) return;

    const group = L.layerGroup();

    L.geoJSON(forecastData, {
      style: (feat) => {
        const p = feat.properties || {};
        return {
          color: '#0f172a',
          weight: 1.2,
          fillColor: p.pressure_color || '#f97316',
          fillOpacity: 0.45,
        };
      },
      onEachFeature: (feat, lyr) => {
        const p = feat.properties || {};
        lyr.bindPopup(
          `<div class="popup-card">
            <span class="popup-badge" style="background:${p.pressure_color}28;color:${p.pressure_color};border:1px solid ${p.pressure_color}">
              ${p.pressure_label} (Quá tải ${p.overload_ratio}x)
            </span>
            <div class="popup-title">Dự báo ${forecastData.metadata?.target_year} — ${p.ward}</div>
            <div class="popup-meta">
              <span>Xe điện dự báo: <b>${(p.ev_forecast || 0).toLocaleString('vi-VN')} xe</b></span>
              <span>Cổng sạc hiện có: <b>${p.current_ports}</b> • Cần thiết: <b>${p.ports_needed}</b></span>
              <span>Thiếu hụt dự báo: <b style="color:#f43f5e">${p.ports_deficit} cổng</b> (~<b>${p.stations_to_add} trạm mới</b>)</span>
            </div>
          </div>`
        );
      },
    }).addTo(group);

    const sites = forecastData.metadata?.recommended_sites || [];
    sites.forEach((s) => {
      // Vẽ vòng tròn bán kính phục vụ 500m màu tím quanh mỗi vị trí đề xuất mở mới
      L.circle([s.lat, s.lon], {
        radius: 500,
        color: '#9333ea',
        weight: 2,
        dashArray: '6, 4',
        fillColor: '#a855f7',
        fillOpacity: 0.18,
        interactive: false,
      }).addTo(group);

      const star = L.divIcon({
        className: '',
        html: `<div class="gap-pin" style="background:#9333ea;border-color:#f3e8ff;width:24px;height:24px;font-size:10.5px">★${s.rank}</div>`,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });
      L.marker([s.lat, s.lon], { icon: star })
        .bindPopup(
          `<div class="popup-card">
            <span class="popup-badge" style="background:rgba(147,51,234,0.22);color:#d8b4fe;border:1px solid #a855f7">
              Đề xuất mở mới #${s.rank} (${forecastData.metadata?.target_year})
            </span>
            <div class="popup-title">${s.name}</div>
            <div class="popup-meta">
              <span>Loại điểm: <b>${s.category}</b> • <b>${s.ward}</b></span>
              <span>Số POI chưa có sạc quanh 800m: <b>${s.nearby_pois_800m} điểm</b></span>
              <span>Cách trạm sạc gần nhất: <b>${s.dist_nearest_ev_m} m</b></span>
              <span>Quy mô đề xuất: <b style="color:#a855f7">${s.suggested_ports} cổng sạc</b></span>
            </div>
          </div>`
        )
        .addTo(group);
    });

    group.addTo(map);
    refs.current.forecast = group;
  }, [forecastData, layers.forecast]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !flyToTarget) return;
    map.flyTo([flyToTarget.lat, flyToTarget.lon], flyToTarget.zoom || 14, { duration: 0.85 });
  }, [flyToTarget]);

  return (
    <div className="map-stage">
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />

      <div className="map-legend">
        <div className="legend-title">Chú giải bản đồ</div>
        {layers.ev && (
          <div className="legend-item">
            <span className="legend-dot" style={{ background: '#10b981' }} />
            <span>⚡ Điểm sạc xe điện (EV)</span>
          </div>
        )}
        {layers.parking && (
          <div className="legend-item">
            <span className="legend-swatch" style={{ background: '#2563eb' }} />
            <span>🅿 Bãi đỗ xe (Parking)</span>
          </div>
        )}
        {layers.pois && (
          <div className="legend-item">
            <span className="legend-dot" style={{ background: '#0891b2' }} />
            <span>Chung cư / Trường ĐH / BV / TTTM</span>
          </div>
        )}
        {(layers.ring500 || layers.ring1000) && (
          <>
            <div className="legend-title" style={{ marginTop: 4 }}>Vòng đệm tiếp cận</div>
            {layers.ring500 && (
              <div className="legend-item">
                <span className="legend-swatch" style={{ background: '#22c55e' }} />
                <span>Vùng đệm 500m (Rất thuận tiện)</span>
              </div>
            )}
            {layers.ring1000 && (
              <div className="legend-item">
                <span className="legend-swatch" style={{ background: '#fef08a', border: '1px solid #eab308' }} />
                <span>Vùng đệm 1.000m (Trung bình)</span>
              </div>
            )}
          </>
        )}
        {layers.choropleth && (
          <>
            <div className="legend-title" style={{ marginTop: 4 }}>Choropleth (% Phủ 500m)</div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#10b981' }} />
              <span>Rất tốt (&ge; 70%)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#38bdf8' }} />
              <span>Khá (45% – 69%)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#f59e0b' }} />
              <span>Trung bình (20% – 44%)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#ef4444' }} />
              <span>Thiếu hụt nghiêm trọng (&lt; 20%)</span>
            </div>
          </>
        )}
        {layers.forecast && (
          <>
            <div className="legend-title" style={{ marginTop: 4 }}>
              Dự báo quá tải ({forecastData?.metadata?.target_year || 2030})
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#10b981' }} />
              <span>Đáp ứng tốt (&le; 1.2x)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#facc15' }} />
              <span>Cảnh báo (1.2x – 2.5x)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#f97316' }} />
              <span>Quá tải cao (2.5x – 5x)</span>
            </div>
            <div className="legend-item">
              <span className="legend-swatch" style={{ background: '#ef4444' }} />
              <span>Quá tải nghiêm trọng (&gt; 5x)</span>
            </div>
            <div className="legend-item">
              <span className="legend-dot" style={{ background: '#9333ea' }} />
              <span>★ Top 10 vị trí đề xuất mở mới</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
