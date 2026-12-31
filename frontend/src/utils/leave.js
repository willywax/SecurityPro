// Calendar-only arithmetic: browser timezone and DST must not change leave dates.
export const LEAVE_ROLES = new Set(['admin', 'director', 'hr', 'zone_manager']);
export const APPROVE_ROLES = new Set(['admin', 'director', 'hr']);
export const STATUS_LABELS = { pending: 'Pending', approved: 'Approved', rejected: 'Rejected', cancelled: 'Cancelled', completed: 'Completed' };
export const STATUS_STYLES = {
  pending: 'border-amber-200 bg-amber-50 text-amber-800', approved: 'border-blue-200 bg-blue-50 text-blue-800',
  completed: 'border-emerald-200 bg-emerald-50 text-emerald-800', rejected: 'border-slate-300 bg-slate-100 text-slate-600',
  cancelled: 'border-slate-200 bg-slate-50 text-slate-500',
};
export function tanzaniaToday(now = new Date()) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Dar_es_Salaam', year: 'numeric', month: '2-digit', day: '2-digit' }).format(now);
}
export const parseDay = value => new Date(`${value}T00:00:00Z`);
export function validDay(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value || '') && !Number.isNaN(parseDay(value).getTime()) && parseDay(value).toISOString().slice(0, 10) === value;
}
export function addDays(value, count) {
  if (!validDay(value)) return '';
  const day = parseDay(value); day.setUTCDate(day.getUTCDate() + count);
  return day.toISOString().slice(0, 10);
}
export function leaveDays(start, end) {
  if (!validDay(start) || !validDay(end) || end < start) return 0;
  return Math.round((parseDay(end) - parseDay(start)) / 86400000) + 1;
}
export function dateLabel(value, year = false) {
  if (!validDay(value)) return 'Not recorded';
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}), timeZone: 'UTC' }).format(parseDay(value));
}
export function rangeLabel(row) {
  const crossYear = row.start_date?.slice(0, 4) !== row.end_date?.slice(0, 4);
  return `${dateLabel(row.start_date, crossYear)} – ${dateLabel(row.end_date, crossYear)} · ${row.days} ${row.days === 1 ? 'day' : 'days'}`;
}
export const guardName = employee => employee?.full_name || [employee?.first_name, employee?.middle_name, employee?.last_name].filter(Boolean).join(' ') || 'Guard details unavailable';
export function inSummary(row, summary, today) {
  if (summary === 'pending') return row.status === 'pending';
  if (summary === 'on_leave') return row.status === 'approved' && !row.actual_return_date && row.start_date <= today && row.end_date >= today;
  if (summary === 'starting') return row.status === 'approved' && row.start_date > today && row.start_date <= addDays(today, 7);
  if (summary === 'overdue') return row.status === 'approved' && !row.actual_return_date && row.end_date < today;
  return true;
}
export function filterLeaves(rows, filters, today) {
  const search = (filters.search || '').trim().toLowerCase();
  return rows.filter(row => (!search || `${guardName(row.employee)} ${row.employee?.guard_no || ''} ${row.employee?.employee_id || ''}`.toLowerCase().includes(search))
    && (!filters.status || filters.status === 'all' || row.status === filters.status)
    && (!filters.type || filters.type === 'all' || row.leave_type_id === filters.type)
    && (!filters.zone || filters.zone === 'all' || row.zone_id === filters.zone)
    && (!filters.site || filters.site === 'all' || row.employee?.current_site_id === filters.site)
    && inSummary(row, filters.summary, today));
}
export function canDecide(user, row) {
  return APPROVE_ROLES.has(user?.role) && row.status === 'pending' && row.requested_by !== user?.id && row.employee_id !== user?.employee_id;
}
export function mainAction(user, row, covers, today) {
  if (canDecide(user, row)) return 'approve';
  if (APPROVE_ROLES.has(user?.role) && row.status === 'approved' && row.start_date <= today) return 'return';
  if (LEAVE_ROLES.has(user?.role) && ['pending', 'approved'].includes(row.status) && !covers?.length && row.end_date >= today) return 'reliever';
  return null;
}
export function monthRange(month) {
  if (!/^\d{4}-\d{2}$/.test(month || '') || !validDay(`${month}-01`)) return null;
  const start = `${month}-01`, day = parseDay(start);
  day.setUTCMonth(day.getUTCMonth() + 1); day.setUTCDate(0);
  return { start, end: day.toISOString().slice(0, 10), days: day.getUTCDate() };
}
export function calendarBar(row, range) {
  const effectiveEnd = row.actual_return_date && row.actual_return_date <= row.end_date ? addDays(row.actual_return_date, -1) : row.end_date;
  const start = row.start_date > range.start ? row.start_date : range.start;
  const end = effectiveEnd < range.end ? effectiveEnd : range.end;
  if (end < start) return null;
  return { left: (leaveDays(range.start, start) - 1) / range.days * 100, width: leaveDays(start, end) / range.days * 100 };
}
export function formErrors(error) {
  const detail = error?.response?.data?.detail;
  if (Array.isArray(detail)) return detail.reduce((out, item) => {
    const key = item.loc?.filter(x => !['body', 'query'].includes(x)).join('.');
    out[key || '_form'] = item.msg || 'Check this value'; return out;
  }, {});
  const message = typeof detail === 'string' ? detail : error?.message || 'Unable to save. Please try again.';
  const key = /document/i.test(message) ? 'document_url' : /overlapping.*leave/i.test(message) ? 'start_date' : /reliever|relief cover/i.test(message) ? 'reliever_employee_id' : /leave type/i.test(message) ? 'leave_type_id' : '_form';
  return { [key]: message };
}

// A successful request must never be submitted again if its separate cover write fails.
export async function saveRequestAndCover({ savedRequest, payload, cover, create, assign, onCreated }) {
  const request = savedRequest || await create(payload);
  if (!savedRequest) onCreated(request);
  if (cover) await assign(request.id, cover);
  return request;
}

// ---- Part 2: leave state on other pages (employee, site, pickers, daily log, offboarding) ----
const OPEN = ['pending', 'approved'];
const byStart = (a, b) => a.start_date.localeCompare(b.start_date);
// Approved leave the guard has started and not returned from (on leave or overdue), as of `today`.
export function currentLeave(rows, employeeId, today) {
  const row = (rows || []).filter(r => r.employee_id === employeeId && r.status === 'approved' && !r.actual_return_date && r.start_date <= today).sort(byStart).pop();
  return row ? { request: row, overdue: row.end_date < today } : null;
}
// Leave covering a specific calendar day (daily log dates may be in the past); mirrors the server duty roster.
export function leaveOn(rows, employeeId, day) {
  return (rows || []).find(r => r.employee_id === employeeId && ['approved', 'completed'].includes(r.status)
    && r.start_date <= day && r.end_date >= day && (!r.actual_return_date || r.actual_return_date > day)) || null;
}
export function leaveStateLabel(state) {
  if (!state) return '';
  return state.overdue ? `Return overdue · leave ended ${dateLabel(state.request.end_date)}` : `On leave until ${dateLabel(state.request.end_date)}`;
}
// Leave next to an allocation starting on `startDate`: { blocked, label }. Like the server, only pending/approved leave
// covering that day blocks it; later or overdue leave is just worth knowing.
export function allocationLeave(rows, employeeId, startDate) {
  const open = (rows || []).filter(r => r.employee_id === employeeId && OPEN.includes(r.status)).sort(byStart);
  const covering = open.find(r => r.start_date <= startDate && r.end_date >= startDate);
  if (covering) return { blocked: true, label: `${covering.status === 'pending' ? 'Leave requested' : 'On leave'} until ${dateLabel(covering.end_date)}` };
  const next = open.find(r => r.start_date > startDate);
  if (next) return { blocked: false, label: `Leave ${next.status === 'pending' ? 'requested' : 'booked'} from ${dateLabel(next.start_date)}` };
  return { blocked: false, label: open.some(r => r.status === 'approved' && !r.actual_return_date) ? 'Return overdue' : '' };
}
// Offboarding cancels pending/approved leave starting after the last working day; leave already running is kept.
export function leaveCancelledByOffboarding(rows, employeeId, lastDay) {
  if (!validDay(lastDay)) return [];
  return (rows || []).filter(r => r.employee_id === employeeId && OPEN.includes(r.status) && r.start_date > lastDay).sort(byStart);
}
// Daily log rows: the date's duty roster is submittable; permanently allocated guards missing from it are locked.
export function splitRoster(siteGuards, roster, leaveRows, day) {
  const allocated = new Set((siteGuards || []).map(g => g.employee_id));
  const onDuty = new Set((roster || []).map(g => g.id));
  return {
    rows: (roster || []).map(g => ({ employee_id: g.id, employee_name: [g.first_name, g.last_name].filter(Boolean).join(' '), guard_no: g.guard_no, reliever: !allocated.has(g.id) })),
    locked: (siteGuards || []).filter(g => !onDuty.has(g.employee_id)).map(g => ({ employee_id: g.employee_id, employee_name: g.employee_name, guard_no: g.guard_no, leave: leaveOn(leaveRows, g.employee_id, day) })),
  };
}
