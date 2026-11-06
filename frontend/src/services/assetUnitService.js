import api from '@/lib/api';

// Individually tracked units. List response: { asset_units, total, page, page_size, total_pages }.
const assetUnitService = {
  list: (params = {}) => api.get('/asset-units', { params }).then(r => r.data),
  summary: (params = {}) => api.get('/asset-units/summary', { params }).then(r => r.data),
  get: (id) => api.get(`/asset-units/${id}`).then(r => r.data),
  byCode: (code) => api.get(`/asset-units/by-code/${encodeURIComponent(code.trim().toUpperCase())}`).then(r => r.data),
  labels: (params = {}) => api.get('/asset-units/labels', { params }).then(r => r.data),
  register: (data) => api.post('/asset-units/register', data).then(r => r.data),
  replace: (id, data) => api.post(`/asset-units/${id}/replace`, data).then(r => r.data),
  writeOff: (id, data) => api.post(`/asset-units/${id}/write-off`, data).then(r => r.data),
  // Phase 2. Dates are the user's LOCAL date (utils/localDate), never a UTC default.
  // issue: { holder_type: 'employee'|'site', holder_id, unit_codes, issue_date, issue_condition?, notes? } -> { units, codes, cross_region_codes }
  issue: (data) => api.post('/asset-units/issue', data).then(r => r.data),
  // return: { returns: [{ unit_id|unit_code, condition: good|fair|poor|damaged|lost, notes? }], return_date, receiving_store_id? }
  // Also recovers lost/absconded units (admin/director/hr only).
  return: (data) => api.post('/asset-units/return', data).then(r => r.data),
  abscond: (data) => api.post('/asset-units/abscond', data).then(r => r.data),
  lookup: (unitCodes) => api.post('/asset-units/lookup', { unit_codes: unitCodes }).then(r => r.data),
};

export default assetUnitService;
