import api from '@/lib/api';

// Individually tracked units. List response: { asset_units, total, page, page_size, total_pages }.
const assetUnitService = {
  list: (params = {}) => api.get('/asset-units', { params }).then(r => r.data),
  summary: (params = {}) => api.get('/asset-units/summary', { params }).then(r => r.data),
  get: (id) => api.get(`/asset-units/${id}`).then(r => r.data),
  register: (data) => api.post('/asset-units/register', data).then(r => r.data),
  replace: (id, data) => api.post(`/asset-units/${id}/replace`, data).then(r => r.data),
  writeOff: (id, data) => api.post(`/asset-units/${id}/write-off`, data).then(r => r.data),
};

export default assetUnitService;
