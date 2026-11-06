import api from '@/lib/api';

// Multi-store API (one store per region + optional central store). The legacy singleton is storeService.
const storesService = {
  list: (params = {}) => api.get('/stores', { params }).then(r => r.data),
  get: (id) => api.get(`/stores/${id}`).then(r => r.data),
  create: (data) => api.post('/stores', data).then(r => r.data),
  update: (id, data) => api.patch(`/stores/${id}`, data).then(r => r.data),
};

export default storesService;
