import api from '@/lib/api';

const notificationService = {
  getAll: async ({ unread, requires_action } = {}) => {
    const params = {};
    if (unread !== undefined) params.unread = unread;
    if (requires_action !== undefined) params.requires_action = requires_action;
    const response = await api.get('/notifications', { params });
    return response.data;
  },

  getUnreadCount: async () => {
    const response = await api.get('/notifications/unread-count');
    return response.data.count;
  },

  markRead: async (id) => {
    const response = await api.patch(`/notifications/${id}/read`);
    return response.data;
  },

  markAllRead: async () => {
    const response = await api.patch('/notifications/read-all');
    return response.data;
  },
};

export default notificationService;
