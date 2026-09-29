import api from '@/lib/api';

const reportService = {
  generateEmployeeAssetReport: (body) => api.post('/reports/employee-assets', { ...body, format: 'json' }).then(r => r.data),
  exportEmployeeAssets: (body) => api.post('/reports/employee-assets', { ...body, format: 'csv' }, { responseType: 'blob' }).then(r => r.data),
  getAssetReportZones: () => api.get('/zones').then(r => r.data),
  getAssetReportRegions: (zone_id) => api.get('/regions', { params: { zone_id } }).then(r => r.data),
  getAssetReportItems: () => api.get('/inventory').then(r => r.data.items),
  getAssetReportKit: () => api.get('/guard-kit').then(r => r.data),
  getAssetReportOrganization: () => api.get('/organization').then(r => r.data),

  generateEmployeeReport: async (body) => {
    const response = await api.post('/reports/employees', body);
    return response.data;
  },

  getContractExpiry: async () => {
    const response = await api.get('/reports/contract-expiry');
    return response.data;
  },
};

export default reportService;
