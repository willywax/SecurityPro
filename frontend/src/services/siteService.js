import api from '@/lib/api';
import { createCrudService } from '@/services/serviceFactory';
import { unwrapSingleResponse } from '@/utils/response';

const base = createCrudService('/sites', 'sites');

const siteService = {
  ...base,
  // Exhaust pagination for assignment and log selectors.
  getOptions: async () => {
    const rows = [];
    let page = 1;
    let result;
    do {
      result = await base.getAll({ page, page_size: 100 });
      rows.push(...result.data);
      page += 1;
    } while (page <= result.totalPages);
    return rows;
  },

  requestDeactivation: async (siteId, reason) => {
    const response = await api.post(`/sites/${siteId}/request-deactivation`, { reason });
    return unwrapSingleResponse(response);
  },

  approveDeactivation: async (siteId) => {
    const response = await api.post(`/sites/${siteId}/approve-deactivation`);
    return unwrapSingleResponse(response);
  },

  rejectDeactivation: async (siteId, reason) => {
    const response = await api.post(`/sites/${siteId}/reject-deactivation`, { reason });
    return unwrapSingleResponse(response);
  },

  reactivate: async (siteId) => {
    const response = await api.post(`/sites/${siteId}/reactivate`);
    return unwrapSingleResponse(response);
  },
};

export default siteService;
