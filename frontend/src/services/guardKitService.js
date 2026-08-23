import api from '@/lib/api';

const guardKitService = {
  list: () => api.get('/guard-kit').then(r => r.data),
  create: (data) => api.post('/guard-kit', data).then(r => r.data),
  update: (id, data) => api.patch(`/guard-kit/${id}`, data).then(r => r.data),
  delete: (id) => api.delete(`/guard-kit/${id}`).then(r => r.data),
};

export default guardKitService;
