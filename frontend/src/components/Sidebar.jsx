import React from 'react';
import {
  Building2,
  Crosshair,
  Download,
  Layers,
  ParkingCircle,
  Radar,
  Route,
  SlidersHorizontal,
  TrendingUp,
  Zap,
} from 'lucide-react';

export default function Sidebar({
  wardsList,
  selectedWard,
  setSelectedWard,
  layers,
  toggleLayer,
  pointCheckResult,
  isoOriginName,
  isoStats,
  forecastYear,
  setForecastYear,
  forecastGrowth,
  setForecastGrowth,
  forecastMeta,
  onExportCsv,
  onExportGeoJSON,
}) {
  return (
    <aside className="sidebar">
      {/* 1. Infrastructure Layer Toggles (EV & Parking independent) */}
      <div className="panel-section">
        <div className="section-header">
          <span className="section-title-row">
            <SlidersHorizontal size={13} /> Bộ lọc lớp hạ tầng
          </span>
        </div>

        <div
          className={`layer-row ${layers.ev ? 'active' : ''}`}
          onClick={() => toggleLayer('ev')}
        >
          <span className="layer-label">
            <Zap size={14} color="#10b981" /> Điểm sạc xe điện (⚡ Xanh)
          </span>
          <div className={`switch ${layers.ev ? 'on on-ev' : ''}`} />
        </div>

        <div
          className={`layer-row ${layers.parking ? 'active' : ''}`}
          onClick={() => toggleLayer('parking')}
        >
          <span className="layer-label">
            <ParkingCircle size={14} color="#3b82f6" /> Bãi đỗ xe (🅿 Xanh dương)
          </span>
          <div className={`switch ${layers.parking ? 'on' : ''}`} />
        </div>

        <div
          className={`layer-row ${layers.pois ? 'active' : ''}`}
          onClick={() => toggleLayer('pois')}
        >
          <span className="layer-label">
            <Building2 size={14} color="#06b6d4" /> Khu chung cư & POI nhu cầu
          </span>
          <div className={`switch ${layers.pois ? 'on' : ''}`} />
        </div>

        <select
          className="select-input"
          value={selectedWard}
          onChange={(e) => setSelectedWard(e.target.value)}
        >
          <option value="all">Toàn bộ {wardsList.length || 30} Quận/Huyện Hà Nội</option>
          {wardsList.map((w) => (
            <option key={w} value={w}>
              {w}
            </option>
          ))}
        </select>
      </div>

      {/* 2. Point Accessibility Measurement Tool */}
      <div className="panel-section">
        <div className="section-header">
          <span className="section-title-row">
            <Crosshair size={13} color="#38bdf8" /> Đo tiếp cận tại điểm bất kỳ
          </span>
        </div>

        <div style={{ fontSize: 11, color: '#94a3b8', lineHeight: 1.45 }}>
          Click vào <b style={{ color: '#f1f5f9' }}>bất kỳ tòa chung cư</b> hoặc vị trí nào trên bản đồ để đo khoảng cách tới trạm sạc &amp; bãi đỗ gần nhất.
        </div>

        {pointCheckResult && (
          <div className="param-box">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: 11.5, fontWeight: 700, color: '#f8fafc' }}>
                {pointCheckResult.point.label}
              </span>
              <span
                style={{
                  padding: '2px 7px',
                  borderRadius: 99,
                  fontSize: 10.5,
                  fontWeight: 700,
                  background: `${pointCheckResult.overall_color}28`,
                  color: pointCheckResult.overall_color,
                  border: `1px solid ${pointCheckResult.overall_color}`,
                }}
              >
                {pointCheckResult.overall_grade}
              </span>
            </div>
            <div style={{ fontSize: 11, color: '#cbd5e1' }}>
              ⚡ Trạm sạc (đường bộ):{' '}
              <b style={{ color: pointCheckResult.ev_color }}>
                {pointCheckResult.nearest_ev?.distance_m ?? '—'} m (~{pointCheckResult.nearest_ev?.duration_min ?? 0} phút)
              </b>
              <div style={{ fontSize: 10, color: '#64748b' }}>
                Chim bay: {pointCheckResult.nearest_ev?.euclidean_m ?? '—'} m • {pointCheckResult.nearest_ev?.routing_source}
              </div>
            </div>
            <div style={{ fontSize: 11, color: '#cbd5e1' }}>
              🅿 Bãi đỗ (đường bộ):{' '}
              <b style={{ color: pointCheckResult.parking_color }}>
                {pointCheckResult.nearest_parking?.distance_m ?? '—'} m (~{pointCheckResult.nearest_parking?.duration_min ?? 0} phút)
              </b>
              <div style={{ fontSize: 10, color: '#64748b' }}>
                Chim bay: {pointCheckResult.nearest_parking?.euclidean_m ?? '—'} m
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 3. Multi-ring Buffer (500m Green & 1000m Light Yellow) */}
      <div className="panel-section">
        <div className="section-header">
          <span className="section-title-row">
            <Radar size={13} /> Vòng đệm tiếp cận (Buffer)
          </span>
        </div>

        <div
          className={`layer-row ${layers.ring500 ? 'active' : ''}`}
          onClick={() => toggleLayer('ring500')}
        >
          <span className="layer-label">Vùng đệm 500m (Xanh lá)</span>
          <div className={`switch ${layers.ring500 ? 'on on-ev' : ''}`} />
        </div>

        <div
          className={`layer-row ${layers.ring1000 ? 'active' : ''}`}
          onClick={() => toggleLayer('ring1000')}
        >
          <span className="layer-label">Vùng đệm 1.000m (Vàng nhạt)</span>
          <div className={`switch ${layers.ring1000 ? 'on' : ''}`} />
        </div>
      </div>

      {/* 4. Choropleth (% Coverage 500m) & Network Isochrone */}
      <div className="panel-section">
        <div className="section-header">
          <span className="section-title-row">
            <Layers size={13} /> Choropleth &amp; Isochrone
          </span>
        </div>

        <div
          className={`layer-row ${layers.choropleth ? 'active' : ''}`}
          onClick={() => toggleLayer('choropleth')}
        >
          <span className="layer-label">Choropleth Phường (% Phủ 500m)</span>
          <div className={`switch ${layers.choropleth ? 'on' : ''}`} />
        </div>

        <div
          className={`layer-row ${layers.isochrone ? 'active' : ''}`}
          onClick={() => toggleLayer('isochrone')}
        >
          <span className="layer-label">
            <Route size={13} color="#f97316" /> Isochrone đường bộ (3/5/10 phút)
          </span>
          <div className={`switch ${layers.isochrone ? 'on' : ''}`} />
        </div>

        {layers.isochrone && isoStats?.length > 0 && (
          <div className="param-box">
            <div style={{ fontSize: 10.5, color: '#94a3b8' }}>Tâm: {isoOriginName}</div>
            {isoStats.map((s) => (
              <div
                key={s.minutes}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 11,
                  padding: '2px 6px',
                  borderLeft: `3px solid ${s.color}`,
                }}
              >
                <span>≤ {s.minutes} phút</span>
                <b>{s.road_km} km • {s.reachable_pois} POI</b>
              </div>
            ))}
          </div>
        )}

        <div className="btn-grid">
          <button className="action-btn" onClick={onExportCsv}>
            <Download size={13} />
            CSV Quận/Huyện
          </button>
          <button className="action-btn" onClick={onExportGeoJSON}>
            <Download size={13} />
            GeoJSON
          </button>
        </div>
      </div>

      {/* 5. EV Demand Forecast (2026 - 2030) */}
      <div className="panel-section">
        <div className="section-header">
          <span className="section-title-row">
            <TrendingUp size={13} color="#a855f7" /> Dự báo nhu cầu EV (2026–2030)
          </span>
        </div>

        <div
          className={`layer-row ${layers.forecast ? 'active' : ''}`}
          onClick={() => toggleLayer('forecast')}
        >
          <span className="layer-label">Bản đồ Quá tải &amp; Top 10 đề xuất</span>
          <div className={`switch ${layers.forecast ? 'on' : ''}`} />
        </div>

        <div className="param-box">
          <div className="slider-header">
            <span>Năm dự báo</span>
            <span className="slider-value" style={{ color: '#c084fc' }}>Năm {forecastYear}</span>
          </div>
          <input
            type="range"
            min={2026}
            max={2030}
            step={1}
            value={forecastYear}
            onChange={(e) => setForecastYear(Number(e.target.value))}
          />

          <div className="segmented">
            {[
              { label: '22%/năm', val: 22 },
              { label: '32%/năm', val: 32 },
              { label: '45%/năm', val: 45 },
            ].map((sc) => (
              <button
                key={sc.val}
                className={`seg-btn ${forecastGrowth === sc.val ? 'active-all' : ''}`}
                onClick={() => setForecastGrowth(sc.val)}
              >
                {sc.label}
              </button>
            ))}
          </div>

          {forecastMeta && (
            <div style={{ fontSize: 11, color: '#cbd5e1', lineHeight: 1.5 }}>
              <div>
                Xe điện dự báo: <b style={{ color: '#c084fc' }}>{forecastMeta.total_ev_forecast.toLocaleString('vi-VN')} xe</b>
              </div>
              <div>
                Thiếu hụt: <b style={{ color: '#f43f5e' }}>{forecastMeta.total_ports_deficit.toLocaleString('vi-VN')} cổng</b> (~<b>{forecastMeta.total_stations_to_add} trạm mới</b>)
              </div>
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
