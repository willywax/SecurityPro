import api from '@/lib/api';

const allocationService = {
  getAvailableGuards: async (params = {}) => {
    const response = await api.get('/allocations/available-guards', { params });
    return response.data || [];
  },

  allocateGuard: async (siteId, data) => {
    const response = await api.post(`/allocations/sites/${siteId}/allocate`, data);
    return response.data;
  },

  transferGuard: async (employeeId, data) => {
    const response = await api.post(`/allocations/employees/${employeeId}/transfer`, data);
    return response.data;
  },

  // endDate = last day on site; omitted, the server uses today (or cancels an allocation that has not started).
  deallocateGuard: async (siteId, employeeId, endDate) => {
    const response = await api.delete(`/allocations/sites/${siteId}/allocations/${employeeId}`, { params: { end_date: endDate || undefined } });
    return response.data;
  },

  // params: { include_upcoming } also lists guards who start later.
  getSiteGuards: async (siteId, params) => {
    const response = await api.get(`/allocations/sites/${siteId}/guards`, { params });
    return response.data || [];
  },

  // Date-specific attendance roster: excludes guards on leave, includes relievers covering the site.
  getDutyRoster: async (siteId, onDate) => {
    const response = await api.get(`/allocations/sites/${siteId}/duty-roster`, { params: { on_date: onDate || undefined } });
    return response.data || [];
  },

  getEmployeeAllocationHistory: async (employeeId) => {
    const response = await api.get(`/allocations/employees/${employeeId}/history`);
    return response.data || [];
  },

  getEmployeeTransfers: async (employeeId) => {
    const response = await api.get(`/allocations/employees/${employeeId}/transfers`);
    return response.data || [];
  },

  getZoneOverview: async (zoneId) => {
    const response = await api.get(`/allocations/zones/${zoneId}/overview`);
    return response.data || [];
  },
};

export default allocationService;
