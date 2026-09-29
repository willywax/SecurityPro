import api from '@/lib/api';

const issuanceService = {
  // Preserve the array contract for existing consumers.
  list: (params = {}) => api.get('/issuances', { params }).then(r => r.data.data ?? r.data),
  listWithSummary: (params = {}) => api.get('/issuances', { params }).then(r => r.data),
  getZones: () => api.get('/zones').then(r => r.data),
  getRegions: (zone_id) => api.get('/regions', { params: { zone_id } }).then(r => r.data),
  getAssetTypes: () => api.get('/asset-types').then(r => r.data),
  listPaginated: (params = {}) => api.get('/issuances/paginated', { params }).then(r => r.data),
  issue: (data) => api.post('/issuances', data).then(r => r.data),
  return: (id, data) => api.post(`/issuances/${id}/return`, data).then(r => r.data),
  getEmployeesForIssuance: (params = {}) => api.get('/employees/for-issuance', { params }).then(r => r.data),
};

export default issuanceService;
