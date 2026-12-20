const API_BASE = '/api';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson.detail || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json();
}

export const accessApi = {
  getHealth: () => request('/health'),

  getFacilities: (facilityType = 'all', ward = 'all') => {
    const p = new URLSearchParams({ facility_type: facilityType });
    if (ward && ward !== 'all') p.set('ward', ward);
    return request(`/access/facilities?${p.toString()}`);
  },

  getPois: (category = 'all', ward = 'all') => {
    const p = new URLSearchParams({ category });
    if (ward && ward !== 'all') p.set('ward', ward);
    return request(`/access/pois?${p.toString()}`);
  },

  getMultiringBuffer: ({ facilityType = 'all', ward = null, ring1M = 500, ring2M = 1000 }) =>
    request('/access/multiring-buffer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        facility_type: facilityType,
        ward: ward && ward !== 'all' ? ward : null,
        ring1_m: ring1M,
        ring2_m: ring2M,
      }),
    }),

  getIsochrone: ({ lat, lon, minutes = [3, 5, 10] }) =>
    request('/access/isochrone', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lat, lon, minutes }),
    }),

  checkPointAccessibility: ({ lat, lon, label = 'Điểm chọn trên bản đồ' }) =>
    request('/access/point-check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lat, lon, label }),
    }),

  getWardsChoropleth: (facilityType = 'all') =>
    request(`/access/wards-choropleth?facility_type=${facilityType}`),

  getForecast: (targetYear = 2030, annualGrowthPct = 32) =>
    request(`/access/forecast?target_year=${targetYear}&annual_growth_pct=${annualGrowthPct}`),
};
