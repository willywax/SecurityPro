import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CalendarDays, CornerDownLeft, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import leaveService from '@/services/leaveService';
import { APPROVE_ROLES, currentLeave, leaveStateLabel, leaveCancelledByOffboarding, rangeLabel, dateLabel } from '@/utils/leave';
import { CoverSummary, ErrorState, StatusBadge, primaryClass } from './LeaveShared';
import LeaveRequestDrawer from './LeaveRequestDrawer';
import LeaveDetailsDrawer from './LeaveDetailsDrawer';
import { invalidateLeave, useCanReadLeave, useEmployeeLeave, useLeaveContext, useTanzaniaToday } from './useLeave';

// Drawers need the shared leave lookups; they load only once a drawer is opened.
function LeaveDrawers({ creating, setCreating, selected, setSelected, employeeId }) {
  const { user } = useCanReadLeave();
  const client = useQueryClient();
  const today = useTanzaniaToday();
  const context = useLeaveContext(Boolean(creating || selected));
  const changed = () => invalidateLeave(client);
  if (!creating && !selected) return null;
  if (context.isError) return <div className="fixed bottom-4 right-4 z-50 max-w-sm"><ErrorState title="Leave details could not be loaded" retry={() => context.refetch()} /></div>;
  if (!context.data) return null;
  return <>
    <LeaveRequestDrawer open={creating} onOpenChange={setCreating} context={context.data} defaultEmployeeId={employeeId} onCreated={changed} onSaved={id => { changed(); setSelected({ id }); }} />
    {selected && <LeaveDetailsDrawer key={`${selected.id}-${selected.mode || ''}`} id={selected.id} initialMode={selected.mode} onClose={() => setSelected(null)} context={context.data} user={user} today={today} onChanged={changed} />}
  </>;
}

// "On leave until 12 Jan · Reliever: {name}", red when the return is overdue.
export function EmployeeLeaveBanner({ employee }) {
  const { user, canRead } = useCanReadLeave();
  const today = useTanzaniaToday();
  const away = Boolean(employee?.on_leave || employee?.overdue_return);
  const leave = useEmployeeLeave(employee?.id, away);
  const [selected, setSelected] = useState(null);
  if (!away) return null;
  const state = currentLeave(leave.data, employee.id, today);
  const overdue = state ? state.overdue : Boolean(employee.overdue_return);
  const canReturn = state && APPROVE_ROLES.has(user?.role);
  return <div role="status" data-testid="employee-leave-banner" className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm ${overdue ? 'border-red-200 bg-red-50 text-red-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
    <div className="flex min-w-0 items-center gap-2">
      {overdue ? <AlertTriangle className="h-4 w-4 shrink-0" /> : <CalendarDays className="h-4 w-4 shrink-0" />}
      {!canRead ? <span className="font-medium">{overdue ? 'On leave · return overdue' : 'On leave'}</span>
        : leave.isPending ? <Skeleton className="h-4 w-48" />
          : leave.isError ? <span>{overdue ? 'On leave · return overdue' : 'On leave'} · <button type="button" className="underline" onClick={() => leave.refetch()}>details unavailable, retry</button></span>
            : <span className="flex flex-wrap items-center gap-x-1"><span className="font-medium">{state ? leaveStateLabel(state) : 'On leave'}</span>
              {state && <><span aria-hidden="true">·</span><span>Reliever:</span><CoverSummary requestId={state.request.id} employees={[]} /></>}</span>}
    </div>
    {canReturn && <Button size="sm" variant="outline" className="bg-white" onClick={() => setSelected({ id: state.request.id, mode: 'return' })}><CornerDownLeft className="mr-2 h-4 w-4" />Confirm return</Button>}
    <LeaveDrawers selected={selected} setSelected={setSelected} creating={false} setCreating={() => {}} employeeId={employee.id} />
  </div>;
}

export function EmployeeLeaveTab({ employee }) {
  const leave = useEmployeeLeave(employee.id);
  const types = useQuery({ queryKey: ['leave-types'], queryFn: leaveService.types, staleTime: 5 * 60_000 });
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState(null);
  const canRequest = ['active', 'rehired'].includes(employee.employment_status) && employee.employee_type === 'guard';
  const rows = [...(leave.data || [])].sort((a, b) => b.start_date.localeCompare(a.start_date));
  return <div className="space-y-4" data-testid="employee-leave-tab">
    <div className="flex items-center justify-between gap-3">
      <h3 className="text-base font-semibold text-slate-900">Leave history</h3>
      {canRequest && <Button className={primaryClass} onClick={() => setCreating(true)}><Plus className="mr-2 h-4 w-4" />Request leave</Button>}
    </div>
    {leave.isPending ? <div className="space-y-2">{[1, 2].map(key => <Skeleton key={key} className="h-16" />)}</div>
      : leave.isError ? <ErrorState title="Leave history could not be loaded" retry={() => leave.refetch()} />
        : !rows.length ? <div className="rounded-xl border border-slate-200 bg-white px-5 py-10 text-center text-sm text-slate-500">No leave recorded for this guard.</div>
          : <ul className="divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200 bg-white">{rows.map(row => <li key={row.id}>
            <button type="button" onClick={() => setSelected({ id: row.id })} className="grid w-full min-w-0 grid-cols-1 gap-2 p-4 text-left hover:bg-slate-50 sm:grid-cols-[1.2fr_1.4fr_1fr_auto] sm:items-center">
              <span className="text-sm font-medium text-slate-800">{types.data?.find(type => type.id === row.leave_type_id)?.name || 'Leave'}</span>
              <span className="text-xs text-slate-500">{rangeLabel(row)}{row.actual_return_date ? ` · back ${dateLabel(row.actual_return_date, true)}` : ''}</span>
              <span className="text-xs">{['pending', 'approved'].includes(row.status) ? <CoverSummary requestId={row.id} employees={[]} /> : <span className="text-slate-400">—</span>}</span>
              <span className="flex items-center gap-2"><StatusBadge status={row.status} />{row.overdue_return && <span className="text-xs font-medium text-red-700">Overdue</span>}</span>
            </button></li>)}</ul>}
    <LeaveDrawers creating={creating} setCreating={setCreating} selected={selected} setSelected={setSelected} employeeId={employee.id} />
  </div>;
}

// Offboarding cancels future leave server-side; tell the user which requests before they confirm.
export function OffboardLeaveWarning({ employeeId, lastWorkingDate }) {
  const { canRead } = useCanReadLeave();
  const leave = useEmployeeLeave(employeeId);
  if (!canRead || !lastWorkingDate) return null;
  if (leave.isError) return <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">Leave after the last working date will be cancelled. The guard’s leave could not be checked.</p>;
  const cancelled = leaveCancelledByOffboarding(leave.data, employeeId, lastWorkingDate);
  if (!cancelled.length) return null;
  return <div role="alert" data-testid="offboard-leave-warning" className="flex gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
    <div><p className="font-medium">{cancelled.length} future leave request{cancelled.length === 1 ? '' : 's'} will be cancelled</p>
      <ul className="mt-1 list-disc pl-4">{cancelled.map(row => <li key={row.id}>{rangeLabel(row)} · {row.status === 'pending' ? 'pending' : 'approved'}</li>)}</ul>
      <p className="mt-1">Leave already in progress on the last working date is kept. Relief cover this guard was due to give after that date is released.</p></div>
  </div>;
}
