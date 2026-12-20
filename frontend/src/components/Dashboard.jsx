import React from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, Crosshair, Radar, Sparkles, TrendingUp } from 'lucide-react';

export default function Dashboard({ health, bufferMeta, wardsMeta, forecastMeta, onSelectWard, onFlyTo }) {
  const groupCounts = wardsMeta?.group_counts || [];
  const wards = wardsMeta?.wards || [];
  const worstWards = wards.slice().reverse().slice(0, 6);
  const timeline = forecastMeta?.timeline || [];
  const recSites = forecastMeta?.recommended_sites || [];

  const ringChart = bufferMeta
    ? [
        { name: `0–${bufferMeta.ring1_m}m`, pct: bufferMeta.zone1_pct, km2: bufferMeta.zone1_km2, color: '#10b981' },
        { name: `${bufferMeta.ring1_m}–${bufferMeta.ring2_m}m`, pct: bufferMeta.zone2_pct, km2: bufferMeta.zone2_km2, color: '#f59e0b' },
        { name: `>${bufferMeta.ring2_m}m`, pct: bufferMeta.zone3_pct, km2: bufferMeta.zone3_km2, color: '#f43f5e' },
      ]
    : [];

  return (
    <aside className="dashboard">
      {/* KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Hạ tầng Hà Nội</span>
          <span className="kpi-value" style={{ color: '#f8fafc', fontSize: 18 }}>
            {health ? `${health.ev_charging} EV / ${health.parking} Bãi` : '—'}
          </span>
          <span className="kpi-sub">
            {health?.pois ?? 0} điểm nhu cầu POI
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Rất thuận tiện (≤500m)</span>
          <span className="kpi-value" style={{ color: '#10b981' }}>
            {bufferMeta ? `${bufferMeta.zone1_pct}%` : '—'}
          </span>
          <span className="kpi-sub">
            {bufferMeta ? `${bufferMeta.zone1_km2} / ${bufferMeta.total_area_km2} km²` : ''}
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Vùng trắng (&gt;1.000m)</span>
          <span className="kpi-value" style={{ color: '#f43f5e' }}>
            {bufferMeta ? `${bufferMeta.zone3_pct}%` : '—'}
          </span>
          <span className="kpi-sub">
            {bufferMeta ? `${bufferMeta.zone3_km2} km² cần bổ sung` : ''}
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">POI trong bán kính 500m</span>
          <span className="kpi-value" style={{ color: '#38bdf8' }}>
            {bufferMeta ? `${bufferMeta.poi_in_500m_pct}%` : '—'}
          </span>
          <span className="kpi-sub">
            Chỉ số TB Phường: {wardsMeta?.avg_index ?? 0}/100
          </span>
        </div>
      </div>

      {/* Level 1 Multi-ring Buffer Breakdown */}
      <div className="chart-card">
        <div className="chart-title">
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Radar size={14} color="#10b981" /> Mức độ 1: Tỷ lệ diện tích 3 vùng đệm (%)
          </span>
        </div>
        <div style={{ width: '100%', height: 155 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={ringChart} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 10.5 }} />
              <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} unit="%" />
              <Tooltip
                contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11.5 }}
                formatter={(val, _n, p) => [`${val}% (${p.payload.km2} km²)`, 'Diện tích']}
              />
              <Bar dataKey="pct" radius={[4, 4, 0, 0]}>
                {ringChart.map((r, i) => (
                  <Cell key={i} fill={r.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Level 3: 4 Ward Groups Distribution */}
      <div className="chart-card">
        <div className="chart-title">
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <TrendingUp size={14} color="#38bdf8" /> Mức độ 3: Phân nhóm {wardsMeta?.ward_count || 30} Quận/Huyện
          </span>
        </div>
        <div style={{ width: '100%', height: 165 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={groupCounts} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis
                dataKey="group"
                tick={{ fill: '#94a3b8', fontSize: 9.5 }}
                interval={0}
                tickFormatter={(v) => (v.includes('Thiếu') ? 'Thiếu hụt' : v)}
              />
              <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} allowDecimals={false} />
              <Tooltip
                contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11.5 }}
                formatter={(val) => [`${val} phường/xã`, 'Số lượng']}
              />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                {groupCounts.map((g, i) => (
                  <Cell key={i} fill={g.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Forecast Trend Chart (2026 - 2030) */}
      {timeline.length > 0 && (
        <div className="chart-card">
          <div className="chart-title">
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Sparkles size={14} color="#c084fc" /> Dự báo Cung vs Cầu cổng sạc (2026–2030)
            </span>
          </div>
          <div style={{ width: '100%', height: 155 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timeline} margin={{ top: 6, right: 8, left: -14, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="year" tick={{ fill: '#94a3b8', fontSize: 10.5 }} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11.5 }}
                  formatter={(val, name) => [
                    `${Number(val).toLocaleString('vi-VN')} cổng`,
                    name === 'ports_needed' ? 'Cầu dự báo' : 'Cung hiện tại',
                  ]}
                />
                <Area type="monotone" dataKey="ports_needed" stroke="#a855f7" fill="rgba(168,85,247,0.28)" strokeWidth={2} />
                <Area type="monotone" dataKey="current_ports" stroke="#10b981" fill="rgba(16,185,129,0.16)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Top Recommended New EV Station Sites (2026-2030) */}
      {recSites.length > 0 && (
        <div className="chart-card">
          <div className="chart-title">
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Sparkles size={14} color="#a855f7" /> Top vị trí đề xuất mở mới trạm sạc
            </span>
          </div>
          <div className="gap-list">
            {recSites.slice(0, 5).map((s) => (
              <div
                key={s.rank}
                className="gap-item"
                onClick={() => onFlyTo && onFlyTo({ lat: s.lat, lon: s.lon, zoom: 15 })}
              >
                <span className="gap-rank" style={{ background: 'rgba(147,51,234,0.2)', color: '#c084fc' }}>
                  ★{s.rank}
                </span>
                <div className="gap-info">
                  <div className="gap-district">{s.name}</div>
                  <div className="gap-meta">
                    {s.ward} • {s.nearby_pois_800m} POI chưa có sạc • Đề xuất <b>{s.suggested_ports} cổng</b>
                  </div>
                </div>
                <Crosshair size={14} color="#c084fc" />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Priority Wards Needing Infrastructure */}
      <div className="chart-card">
        <div className="chart-title">
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <AlertTriangle size={14} color="#ef4444" /> Quận/Huyện thiếu hụt ưu tiên quy hoạch
          </span>
        </div>
        <div className="gap-list">
          {worstWards.map((w, idx) => (
            <div
              key={w.ward}
              className="gap-item"
              onClick={() => onSelectWard(w.ward)}
            >
              <span className="gap-rank">{idx + 1}</span>
              <div className="gap-info">
                <div className="gap-district">{w.ward}</div>
                <div className="gap-meta">
                  Điểm: <b>{w.accessibility_index}</b> • Phủ 500m: {w.cov_500m_pct}% • {w.ev_count} EV / {w.parking_count} bãi
                </div>
              </div>
              <Crosshair size={14} color="#ef4444" />
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
