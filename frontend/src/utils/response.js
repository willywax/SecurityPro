export const unwrapListResponse = (response, key) => {
  const outer = response?.data || {};
  // A list's `data` array is not a second response envelope. Keep its sibling
  // pagination fields (employees exposes both `employees` and `data`).
  const payload = outer.data && !Array.isArray(outer.data) ? outer.data : outer;
  const items = Array.isArray(payload) ? payload : payload[key] || payload.data || [];

  return {
    data: items,
    total: payload.total ?? items.length ?? 0,
    page: payload.page ?? 1,
    pageSize: payload.page_size ?? payload.pageSize ?? items.length ?? 0,
    totalPages: payload.total_pages ?? 1,
  };
};

export const unwrapSingleResponse = (response) => response?.data?.data || response?.data;
