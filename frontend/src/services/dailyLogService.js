import api from '@/lib/api';

const dailyLogService = {
  submit: async (data) => {
    const response = await api.post('/daily-logs', data);
    return response.data;
  },

  getAll: async (params = {}) => {
    const response = await api.get('/daily-logs', { params });
    return response.data || { data: [], total: 0, page: params.page || 1, total_pages: 0 };
  },

  getById: async (id) => {
    const response = await api.get(`/daily-logs/${id}`);
    return response.data;
  },

  check: async (siteId, logDate) => {
    const response = await api.get('/daily-logs/check', { params: { site_id: siteId, log_date: logDate } });
    return response.data;
  },

  getSiteLogs: async (siteId, params = {}) => {
    const response = await api.get(`/daily-logs/sites/${siteId}`, { params });
    return response.data || [];
  },
};

export default dailyLogService;
