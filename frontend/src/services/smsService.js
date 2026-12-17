import api from '@/lib/api';

// Bulk SMS (Beem). Phones and rendered texts are always resolved by the server; the client only sends ids,
// filters and pasted numbers. Query keys all live under ['sms', ...]; invalidate ['sms'] after every mutation.
const smsService = {
  settings: () => api.get('/sms/settings').then((r) => r.data),
  updateSettings: (data) => api.put('/sms/settings', data).then((r) => r.data),
  balance: () => api.get('/sms/balance').then((r) => r.data),
  preview: (data) => api.post('/sms/preview', data).then((r) => r.data),
  create: (data) => api.post('/sms/campaigns', data).then((r) => r.data),
  list: (params = {}) => api.get('/sms/campaigns', { params }).then((r) => r.data),
  get: (id, params = {}) => api.get(`/sms/campaigns/${id}`, { params }).then((r) => r.data),
  cancel: (id) => api.post(`/sms/campaigns/${id}/cancel`).then((r) => r.data),
  process: (id) => api.post(`/sms/campaigns/${id}/process`).then((r) => r.data),

  /** Every message of a campaign (for CSV export), 500 per request. */
  allMessages: async (id, params = {}) => {
    const rows = [];
    let page = 1;
    let totalPages = 1;
    do {
      const data = await smsService.get(id, { ...params, page, page_size: 500 });
      rows.push(...(data.messages || []));
      totalPages = data.total_pages || 1;
      page += 1;
    } while (page <= totalPages);
    return rows;
  },
};

export default smsService;
