import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { UserPlus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import employeeService from '@/services/employeeService';
import leaveService from '@/services/leaveService';
import { LEAVE_ROLES, currentLeave, allocationLeave, dateLabel, leaveStateLabel } from '@/utils/leave';
import { EmployeeName } from './LeaveShared';
import LeaveDetailsDrawer from './LeaveDetailsDrawer';
import { invalidateLeave, useCanReadLeave, useLeaveContext, useOpenLeave, useTanzaniaToday } from './useLeave';

// Leave state for the guards listed on a site: { employeeId => { request, overdue } }.
export function useSiteLeave(employeeIds, enabled = true) {
  const today = useTanzaniaToday();
  const open = useOpenLeave(enabled && employeeIds.length > 0);
  const byEmployee = new Map();
  for (const id of employeeIds) {
    const state = currentLeave(open.data, id, today);
    if (state) byEmployee.set(id, state);
  }
  return { byEmployee, rows: open.data || [], today, query: open };
}

// Shown under a guard on leave in the site's guard list: the reliever and cover dates, or amber "Uncovered".
export function SiteGuardLeave({ state, siteId }) {
  const { user } = useCanReadLeave();
  const client = useQueryClient();
  const today = useTanzaniaToday();
  const [assigning, setAssigning] = useState(false);
  const covers = useQuery({ queryKey: ['leave-relievers', state.request.id], queryFn: () => leaveService.relievers(state.request.id), staleTime: 30_000 });
  const context = useLeaveContext(assigning);
  const here = (covers.data || []).filter(cover => cover.site_id === siteId);
  return <div className="mt-1 space-y-1 text-xs" data-testid="site-guard-leave">
    <p className={state.overdue ? 'font-medium text-red-700' : 'text-slate-500'}>{leaveStateLabel(state)}</p>
    {covers.isPending ? <Skeleton className="h-4 w-40" />
      : covers.isError ? <button type="button" className="text-slate-600 underline" onClick={() => covers.refetch()}>Cover unavailable · Retry</button>
        : here.length ? here.map(cover => <p key={cover.id} className="text-slate-700">Reliever: <span className="font-medium"><EmployeeName id={cover.reliever_employee_id} employees={[]} /></span> · {dateLabel(cover.start_date)} – {dateLabel(cover.end_date)}</p>)
          : <div className="flex flex-wrap items-center gap-2">
            <span className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-medium text-amber-800">Uncovered</span>
            {LEAVE_ROLES.has(user?.role) && !state.overdue && <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={() => setAssigning(true)}><UserPlus className="mr-1 h-3 w-3" />Assign reliever</Button>}
          </div>}
    {assigning && context.data && <LeaveDetailsDrawer id={state.request.id} initialMode="reliever" onClose={() => setAssigning(false)} context={context.data} user={user} today={today} onChanged={() => invalidateLeave(client)} />}
  </div>;
}

// Guard pickers: the server hides guards on leave from available-guards; list them disabled so users see why.
// Unallocated guards whose leave started (incl. overdue) are fetched with the employee list's on_leave filter.
export function useOnLeavePickerRows({ search, zoneId, enabled }) {
  const { canRead } = useCanReadLeave();
  return useQuery({
    queryKey: ['employees', 'picker-on-leave', search || '', zoneId || ''], enabled: canRead && enabled, staleTime: 30_000,
    queryFn: async () => (await employeeService.getAll({ page: 1, page_size: 50, employee_type: 'guard', on_leave: true, availability_status: 'available', search: search || undefined, zone_id: zoneId || undefined })).data,
  });
}
export function useAllocationLeave(enabled) {
  const open = useOpenLeave(enabled);
  return (employeeId, startDate) => allocationLeave(open.data, employeeId, startDate);
}
export function DisabledGuardRow({ name, detail, reason }) {
  return <div aria-disabled="true" data-testid="picker-on-leave" className="flex w-full cursor-not-allowed items-center justify-between gap-3 px-4 py-3 text-left opacity-60">
    <div className="min-w-0"><p className="truncate text-sm font-medium text-slate-900">{name}</p>{detail && <p className="text-xs text-slate-500">{detail}</p>}</div>
    <span className="shrink-0 rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">{reason}</span>
  </div>;
}
