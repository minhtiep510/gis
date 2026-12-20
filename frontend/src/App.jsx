import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { BarChart3, Map as MapIcon, Zap } from 'lucide-react';
import { accessApi } from './api/gisApi';
import Sidebar from './components/Sidebar';
import MapView from './components/MapView';
import Dashboard from './components/Dashboard';

export default function App() {
  const [basemap, setBasemap] = useState('light');
  const [showDashboard, setShowDashboard] = useState(true);

  const [health, setHealth] = useState(null);
  const [facilities, setFacilities] = useState(null);
  const [pois, setPois] = useState(null);
  const [bufferData, setBufferData] = useState(null);
  const [wardsData, setWardsData] = useState(null);
  const [forecastData, setForecastData] = useState(null);
  const [forecastYear, setForecastYear] = useState(2030);
  const [forecastGrowth, setForecastGrowth] = useState(32);
  const [isochroneData, setIsochroneData] = useState(null);
  const [isoOriginName, setIsoOriginName] = useState('');
  const [pointCheckResult, setPointCheckResult] = useState(null);

  const [selectedWard, setSelectedWard] = useState('all');

  const [layers, setLayers] = useState({
    ev: true,
    parking: true,
    pois: true,
    ring500: true,
    ring1000: false,
    choropleth: false,
    isochrone: false,
    forecast: false,
  });

  const [flyToTarget, setFlyToTarget] = useState(null);
  const [toast, setToast] = useState(null);

  const showToast = useCallback((text, isError = false) => {
    setToast({ text, isError });
    window.clearTimeout(window.__toastTimer);
    window.__toastTimer = window.setTimeout(() => setToast(null), 4000);
  }, []);

  // Derive active facility_type from the independent EV & Parking toggles
  const activeFacilityType = useMemo(() => {
    if (layers.ev && layers.parking) return 'all';
    if (layers.ev) return 'ev';
    if (layers.parking) return 'parking';
    return 'all';
  }, [layers.ev, layers.parking]);

  const toggleLayer = (key) => {
    setLayers((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      if ((key === 'ring500' || key === 'ring1000') && next[key]) {
        next.choropleth = false;
        next.forecast = false;
      }
      if (key === 'choropleth' && next.choropleth) {
        next.ring500 = false;
        next.ring1000 = false;
        next.forecast = false;
      }
      if (key === 'forecast' && next.forecast) {
        next.ring500 = false;
        next.ring1000 = false;
        next.choropleth = false;
      }
      return next;
    });
  };

  useEffect(() => {
    accessApi
      .getHealth()
      .then(setHealth)
      .catch((err) => showToast(`Lỗi kết nối Backend API: ${err.message}`, true));
  }, [showToast]);

  useEffect(() => {
    let active = true;
    Promise.all([
      accessApi.getFacilities('all', selectedWard),
      accessApi.getPois('all', selectedWard),
    ])
      .then(([fac, p]) => {
        if (!active) return;
        setFacilities(fac);
        setPois(p);
      })
      .catch((err) => showToast(err.message, true));
    return () => {
      active = false;
    };
  }, [selectedWard, showToast]);

  useEffect(() => {
    let active = true;
    accessApi
      .getMultiringBuffer({
        facilityType: activeFacilityType,
        ward: selectedWard,
        ring1M: 500,
        ring2M: 1000,
      })
      .then((res) => {
        if (active) setBufferData(res);
      })
      .catch((err) => showToast(err.message, true));
    return () => {
      active = false;
    };
  }, [activeFacilityType, selectedWard, showToast]);

  useEffect(() => {
    let active = true;
    accessApi
      .getWardsChoropleth(activeFacilityType)
      .then((res) => {
        if (active) setWardsData(res);
      })
      .catch((err) => showToast(err.message, true));
    return () => {
      active = false;
    };
  }, [activeFacilityType, showToast]);

  useEffect(() => {
    let active = true;
    accessApi
      .getForecast(forecastYear, forecastGrowth)
      .then((res) => {
        if (active) setForecastData(res);
      })
      .catch((err) => showToast(err.message, true));
    return () => {
      active = false;
    };
  }, [forecastYear, forecastGrowth, showToast]);

  // Click any apartment / point on map -> Measure nearest EV, nearest Parking + optional Isochrone
  const handleMapClick = useCallback(
    (lat, lon, label) => {
      accessApi
        .checkPointAccessibility({ lat, lon, label })
        .then((res) => {
          setPointCheckResult(res);
          showToast(
            `${label} → Mức độ: ${res.overall_grade} (EV: ${res.nearest_ev?.distance_m ?? '—'}m | Bãi đỗ: ${res.nearest_parking?.distance_m ?? '—'}m)`
          );
        })
        .catch((err) => showToast(`Lỗi đo tiếp cận: ${err.message}`, true));

      if (layers.isochrone) {
        setIsoOriginName(label);
        accessApi
          .getIsochrone({ lat, lon, minutes: [3, 5, 10] })
          .then(setIsochroneData)
          .catch(() => {});
      }
    },
    [layers.isochrone, showToast]
  );

  const wardsList = useMemo(() => {
    if (!wardsData?.features) return [];
    return wardsData.features
      .map((f) => f.properties?.ward)
      .filter(Boolean)
      .sort((a, b) => a.localeCompare(b, 'vi'));
  }, [wardsData]);

  const handleExportCsv = () => {
    window.open(`/api/access/export-wards.csv?facility_type=${activeFacilityType}`, '_blank');
    showToast('Đang tải file CSV xếp hạng 52 Phường/Xã...');
  };

  const handleExportGeoJSON = () => {
    const payload = (layers.choropleth && wardsData) || bufferData || facilities;
    if (!payload) return;
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/geo+json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `hanoi_ev_parking_accessibility_${activeFacilityType}.geojson`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('Đã xuất GeoJSON thành công!');
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="header-brand">
          <div className="brand-icon">
            <Zap size={18} />
          </div>
          <div>
            <div className="brand-title">
              WebGIS Hà Nội — Điểm sạc EV, Bãi đỗ xe &amp; Đánh giá Khả năng tiếp cận
            </div>
            <div className="brand-subtitle">
              Multi-ring Buffer (500m / 1.000m) • Choropleth {wardsList.length || 30} Quận/Huyện (% Phủ 500m) • Đo tiếp cận tại điểm bất kỳ
            </div>
          </div>
        </div>

        <div className="header-actions">
          <span className="source-pill">
            <span className="source-dot" />
            {health ? `${health.ev_charging} EV • ${health.parking} Bãi đỗ • ${health.pois} POI` : 'Đang tải...'}
          </span>

          <div className="basemap-group">
            {[
              { id: 'osm', label: 'Bản đồ thật' },
              { id: 'satellite', label: 'Vệ tinh' },
              { id: 'light', label: 'Sáng' },
              { id: 'dark', label: 'Tối' },
            ].map((b) => (
              <button
                key={b.id}
                className={`basemap-btn ${basemap === b.id ? 'active' : ''}`}
                onClick={() => setBasemap(b.id)}
              >
                {b.label}
              </button>
            ))}
          </div>

          <button
            className={`icon-toggle-btn ${showDashboard ? 'active' : ''}`}
            onClick={() => setShowDashboard((v) => !v)}
          >
            {showDashboard ? <BarChart3 size={14} /> : <MapIcon size={14} />}
            Thống kê
          </button>
        </div>
      </header>

      <div className="workspace">
        <Sidebar
          wardsList={wardsList}
          selectedWard={selectedWard}
          setSelectedWard={setSelectedWard}
          layers={layers}
          toggleLayer={toggleLayer}
          pointCheckResult={pointCheckResult}
          isoOriginName={isoOriginName}
          isoStats={isochroneData?.stats}
          forecastYear={forecastYear}
          setForecastYear={setForecastYear}
          forecastGrowth={forecastGrowth}
          setForecastGrowth={setForecastGrowth}
          forecastMeta={forecastData?.metadata}
          onExportCsv={handleExportCsv}
          onExportGeoJSON={handleExportGeoJSON}
        />

        <div style={{ flex: 1, position: 'relative', minWidth: 0 }}>
          {toast && (
            <div className={`map-toast ${toast.isError ? 'error' : ''}`}>
              <span>{toast.text}</span>
            </div>
          )}

          <MapView
            basemap={basemap}
            facilities={facilities}
            pois={pois}
            bufferData={bufferData}
            isochroneData={isochroneData}
            wardsData={wardsData}
            forecastData={forecastData}
            pointCheckResult={pointCheckResult}
            layers={layers}
            onMapClick={handleMapClick}
            flyToTarget={flyToTarget}
          />
        </div>

        {showDashboard && (
          <Dashboard
            health={health}
            bufferMeta={bufferData?.metadata}
            wardsMeta={wardsData?.metadata}
            forecastMeta={forecastData?.metadata}
            onSelectWard={(w) => setSelectedWard(w)}
            onFlyTo={(t) => {
              if (!layers.forecast) toggleLayer('forecast');
              setFlyToTarget({ ...t, ts: Date.now() });
            }}
          />
        )}
      </div>
    </div>
  );
}
