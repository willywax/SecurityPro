import api from '@/lib/api';
import { createCrudService } from '@/services/serviceFactory';

const base = createCrudService('/clients', 'clients');

const clientService = {
  ...base,
  getSites: (id) => api.get(`/clients/${id}/sites`).then(r => r.data),
};

export default clientService;
