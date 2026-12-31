import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@/context/AuthContext';
import leaveService from '@/services/leaveService';
import { LEAVE_ROLES, tanzaniaToday } from '@/utils/leave';

// Every key a leave write can change, including the leave-aware views on employee, site and daily-log pages.
const LEAVE_KEYS = ['leave-requests', 'leave-context', 'leave-request', 'leave-relievers', 'leave-available-guards', 'employees', 'employee',
  'allocations', 'available-guards', 'site', 'site-guards', 'duty-roster', 'daily-logs', 'daily-log-check'];
export const invalidateLeave = client => LEAVE_KEYS.forEach(key => client.invalidateQueries({ queryKey: [key] }));

export function useCanReadLeave() {
  const { user } = useAuth();
  return { user, canRead: LEAVE_ROLES.has(user?.role) };
}
export function useTanzaniaToday() {
  const [today, setToday] = useState(tanzaniaToday);
  useEffect(() => { const timer = setInterval(() => setToday(tanzaniaToday()), 60_000); return () => clearInterval(timer); }, []);
  return today;
}
// Same key as LeavePage so the cached lookups are shared.
export function useLeaveContext(enabled = true) {
  const { user, canRead } = useCanReadLeave();
  return useQuery({ queryKey: ['leave-context', user?.org_id, user?.role], queryFn: () => leaveService.context(user.role), enabled: canRead && enabled, staleTime: 60_000 });
}
// Pending and approved requests (zone-scoped by the server): enough to derive on-leave, overdue and booked leave.
// withCompleted adds finished leave, needed to label past daily-log dates.
export function useOpenLeave(enabled = true, withCompleted = false) {
  const { user, canRead } = useCanReadLeave();
  const statuses = withCompleted ? ['approved', 'pending', 'completed'] : ['approved', 'pending'];
  return useQuery({ queryKey: ['leave-requests', user?.org_id, user?.role, 'open', withCompleted], enabled: canRead && enabled, staleTime: 30_000,
    queryFn: async () => (await Promise.all(statuses.map(status => leaveService.listAll({ status })))).flat() });
}
export function useEmployeeLeave(employeeId, enabled = true) {
  const { user, canRead } = useCanReadLeave();
  return useQuery({ queryKey: ['leave-requests', user?.org_id, user?.role, 'employee', employeeId], enabled: canRead && enabled && Boolean(employeeId), staleTime: 30_000,
    queryFn: () => leaveService.listAll({ employee_id: employeeId }) });
}
