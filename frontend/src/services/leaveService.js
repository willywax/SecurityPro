import api from '@/lib/api';
import employeeService from '@/services/employeeService';
import siteService from '@/services/siteService';
import regionService from '@/services/regionService';
import zoneService from '@/services/zoneService';

async function allPages(fetchPage, key, pagesKey = 'total_pages') {
  const rows = [];
  for (let page = 1; ; page += 1) {
    const result = await fetchPage(page);
    if (!Array.isArray(result[key]) || !Number.isFinite(result[pagesKey])) throw new Error('The server returned an incomplete list. Please retry.');
    rows.push(...result[key]);
    if (page >= result[pagesKey]) return [...new Map(rows.map(row => [row.id, row])).values()];
  }
}
const leaveService = {
  // params: optional server filters (employee_id, status). Never pass React Query's context object here.
  listAll: async (params = {}) => allPages(async page => (await api.get('/leave-requests', { params: { ...params, page, page_size: 100 } })).data, 'leave_requests'),
  types: async () => (await api.get('/leave-types')).data,
  get: async id => (await api.get(`/leave-requests/${id}`)).data,
  create: async data => (await api.post('/leave-requests', data)).data,
  action: async (id, action, data) => (await api.post(`/leave-requests/${id}/${action}`, data)).data,
  relievers: async id => (await api.get(`/leave-requests/${id}/relievers`)).data,
  assign: async (id, data) => (await api.post(`/leave-requests/${id}/relievers`, data)).data,
  context: async role => {
    const [employees, sites, regions, zones, types] = await Promise.all([
      allPages(page => employeeService.getAll({ page, page_size: 500, employee_type: 'guard', ...(['admin', 'director', 'hr'].includes(role) ? { include_inactive: true } : {}) }), 'data', 'totalPages'),
      siteService.getOptions(), regionService.getAll(), zoneService.getAll(), leaveService.types(),
    ]);
    return { employees, sites, regions, zones, types };
  },
};
export default leaveService;
