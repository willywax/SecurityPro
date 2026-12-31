import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Check, CornerDownLeft, ExternalLink, Loader2, UserPlus } from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Skeleton } from '@/components/ui/skeleton';
import employeeService from '@/services/employeeService';
import storageService from '@/services/storageService';
import leaveService from '@/services/leaveService';
import { dateLabel, rangeLabel, mainAction, canDecide, formErrors, guardName } from '@/utils/leave';
import { ErrorState, GuardSummary, StatusBadge, Field, EmployeeName, errorProps, drawerClass, primaryClass } from './LeaveShared';
import { RelieverPicker } from './LeaveRequestDrawer';

const timeLabel = value => value ? new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Dar_es_Salaam' }).format(new Date(value)) : 'Time unavailable';
export default function LeaveDetailsDrawer({ id, onClose, context, user, today, onChanged, initialMode = null }) {
  const query = useQuery({ queryKey: ['leave-request', id], queryFn: () => leaveService.get(id), staleTime: 0 });
  const covers = useQuery({ queryKey: ['leave-relievers', id], queryFn: () => leaveService.relievers(id), staleTime: 0 });
  const row = query.data;
  const known = context.employees.find(employee => employee.id === row?.employee_id);
  const employeeQuery = useQuery({ queryKey: ['employee', row?.employee_id], queryFn: () => employeeService.getById(row.employee_id), enabled: Boolean(row && !known), retry: false });
  const employee = known || employeeQuery.data;
  const site = context.sites.find(item => item.id === employee?.current_site_id);
  const document = useQuery({ queryKey: ['leave-document', id, row?.document_url], queryFn: () => storageService.refreshSignedUrl(row.document_url), enabled: Boolean(row?.document_url), retry: false, staleTime: 30 * 60_000 });
  // initialMode ('return' | 'reliever') opens the action form directly, e.g. from a banner or site row.
  const [mode, setMode] = useState(initialMode);
  useEffect(() => {
    if (mode) window.document.getElementById('leave-action-form')?.scrollIntoView({ block: 'nearest' });
  }, [mode]);
  const [note, setNote] = useState('');
  const [returnDate, setReturnDate] = useState(today);
  const [reliever, setReliever] = useState('');
  const [errors, setErrors] = useState({});
  const action = row ? mainAction(user, row, covers.data, today) : null;
  const actor = actorId => actorId === user.id ? `You · ${guardName(user)}` : 'User details unavailable';
  const mutation = useMutation({ retry: false, mutationFn: ({ action: nextAction, data }) => nextAction === 'reliever' ? leaveService.assign(id, data) : leaveService.action(id, nextAction, data),
    onSuccess: result => {
      toast.success(mode === 'reliever' ? 'Reliever assigned' : mode === 'reject' ? 'Leave rejected' : mode === 'return' ? 'Return confirmed' : 'Leave approved');
      if (result.warnings?.length) toast.warning(result.warnings.join('. '));
      setMode(null); setNote(''); setReliever(''); setErrors({}); onChanged();
    }, onError: error => setErrors(formErrors(error)) });
  const submit = event => {
    event.preventDefault(); if (mutation.isPending) return;
    if (mode === 'reject' && !note.trim()) { setErrors({ decision_note: 'Add a note explaining this decision.' }); return; }
    if (mode === 'return' && (!returnDate || returnDate < row.start_date || returnDate > today)) { setErrors({ actual_return_date: 'Choose a return date between leave start and today.' }); return; }
    if (mode === 'reliever' && (!reliever || !site)) { setErrors({ reliever_employee_id: 'Choose an available reliever for this guard’s site.' }); return; }
    setErrors({});
    const data = mode === 'return' ? { actual_return_date: returnDate } : mode === 'reliever' ? { reliever_employee_id: reliever, site_id: site.id, start_date: row.start_date, end_date: row.end_date } : { decision_note: note.trim() || null };
    mutation.mutate({ action: mode, data });
  };
  const begin = (next, event) => { event.preventDefault(); setMode(next); setErrors({}); setNote(''); };
  return <Sheet open onOpenChange={open => { if (!open && !mutation.isPending) onClose(); }}><SheetContent className={drawerClass} closeDisabled={mutation.isPending}>
    <SheetHeader className="border-b border-slate-100 px-6 pb-5 pt-6 pr-16 text-left"><SheetTitle>Leave details</SheetTitle><SheetDescription>Review the request, cover and return.</SheetDescription></SheetHeader>
    {query.isPending ? <div className="space-y-6 p-6"><Skeleton className="h-16" /><Skeleton className="h-24" /><Skeleton className="h-40" /></div>
      : query.isError ? <div className="p-6"><ErrorState title="Unable to load leave details" retry={() => query.refetch()} /></div>
        : <><div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-6 py-5">
          <div className="flex items-start justify-between gap-2"><GuardSummary employee={employee} /><StatusBadge status={row.status} /></div>
          {!employee && employeeQuery.isError && <ErrorState title="Guard details unavailable" retry={() => employeeQuery.refetch()} />}
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><p className="text-xs font-medium uppercase tracking-wide text-slate-500">{context.types.find(type => type.id === row.leave_type_id)?.name || 'Leave type unavailable'}</p><p className="mt-2 font-semibold text-slate-900">{rangeLabel(row)}</p><p className="mt-2 text-xs text-slate-500">Current site · {site?.site_name || employee?.current_site_name || 'No current site recorded'}</p>
            {row.actual_return_date && <p className="mt-2 text-sm text-slate-600">Returned {dateLabel(row.actual_return_date, true)} · {row.days} days used</p>}
            {row.overdue_return && <p className="mt-2 text-sm font-medium text-red-700">Overdue return · no return recorded</p>}
          </div>
          {row.warnings?.map(warning => <p key={warning} className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">{warning}</p>)}
          <section><h3 className="mb-2 text-sm font-semibold text-slate-900">Reason</h3><p className="whitespace-pre-wrap break-words text-sm leading-6 text-slate-600">{row.reason}</p></section>
          <section><h3 className="mb-2 text-sm font-semibold text-slate-900">Document</h3>{!row.document_url ? <p className="text-sm text-slate-500">No document attached.</p> : document.isPending ? <Skeleton className="h-11 w-40" /> : document.isError ? <ErrorState title="Unable to open the document" retry={() => document.refetch()} /> : <Button asChild variant="outline" className="min-h-11"><a href={document.data.url} target="_blank" rel="noopener noreferrer">View document<ExternalLink className="ml-2 h-4 w-4" /></a></Button>}</section>
          <section><h3 className="mb-2 text-sm font-semibold text-slate-900">Relief cover</h3>{covers.isPending ? <Skeleton className="h-12" /> : covers.isError ? <ErrorState title="Unable to load relief cover" retry={() => covers.refetch()} /> : !covers.data.length ? <p className="text-sm font-medium text-amber-700">No reliever assigned</p> : <ul className="space-y-2">{covers.data.map(cover => <li key={cover.id} className="rounded-lg border border-slate-200 p-3 text-sm"><p className="font-medium text-slate-700"><EmployeeName id={cover.reliever_employee_id} employees={context.employees} /></p><p className="mt-1 text-xs text-slate-500">{dateLabel(cover.start_date)} – {dateLabel(cover.end_date, true)} · {context.sites.find(item => item.id === cover.site_id)?.site_name || 'Site details unavailable'}</p>{row.actual_return_date && <p className="mt-1 text-xs text-slate-500">Cover ends no later than the guard’s return.</p>}</li>)}</ul>}</section>
          <section><h3 className="mb-4 text-sm font-semibold text-slate-900">Timeline</h3><ol className="ml-2 space-y-5 border-l border-slate-200 pl-5 text-sm">
            <li className="relative"><span className="absolute -left-[25px] top-1 h-2 w-2 rounded-full bg-slate-700" /><p className="font-medium text-slate-800">Requested</p><p className="mt-1 text-xs text-slate-500">{actor(row.requested_by)}</p><p className="mt-1 text-xs text-slate-500">{timeLabel(row.created_at)} EAT</p></li>
            <li className="relative"><span className={`absolute -left-[25px] top-1 h-2 w-2 rounded-full ${row.decided_at ? 'bg-slate-700' : 'bg-slate-200'}`} /><p className="font-medium text-slate-800">{row.decided_at ? 'Decision recorded' : 'Awaiting decision'}</p>{row.decided_at && <><p className="mt-1 text-xs text-slate-500">{actor(row.decided_by)}</p><p className="mt-1 text-xs text-slate-500">{timeLabel(row.decided_at)} EAT</p>{row.decision_note && <p className="mt-2 whitespace-pre-wrap break-words text-sm text-slate-600">{row.decision_note}</p>}</>}</li>
            <li className="relative"><span className={`absolute -left-[25px] top-1 h-2 w-2 rounded-full ${row.actual_return_date ? 'bg-slate-700' : 'bg-slate-200'}`} /><p className="font-medium text-slate-800">{row.actual_return_date ? 'Returned to work' : 'Return not recorded'}</p>{row.actual_return_date && <><p className="mt-1 text-xs text-slate-500">{dateLabel(row.actual_return_date, true)}</p><p className="mt-1 text-xs text-slate-400">Recording user and time are not available.</p></>}</li>
          </ol></section>
          {errors._form && <ErrorState title="Action could not be completed" message={errors._form} />}
          {mode && <form id="leave-action-form" onSubmit={submit} className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <h3 className="font-semibold text-slate-900">{mode === 'reject' ? 'Reject request' : mode === 'return' ? 'Confirm return' : mode === 'reliever' ? 'Assign reliever' : 'Approve request'}</h3>
            {['approve', 'reject'].includes(mode) && <Field id="decision-note" label={mode === 'reject' ? 'Decision note' : 'Decision note (optional)'} required={mode === 'reject'} error={errors.decision_note}><Textarea id="decision-note" autoFocus value={note} onChange={event => setNote(event.target.value)} maxLength={5000} disabled={mutation.isPending} {...errorProps('decision-note', errors.decision_note)} /></Field>}
            {mode === 'return' && <Field id="actual-return" label="First day back at work" error={errors.actual_return_date} hint="This date is excluded from leave days used." required><Input autoFocus id="actual-return" type="date" min={row.start_date} max={today} className="min-h-11" value={returnDate} onChange={event => setReturnDate(event.target.value)} disabled={mutation.isPending} {...errorProps('actual-return', errors.actual_return_date)} /></Field>}
            {mode === 'reliever' && <RelieverPicker id="detail-reliever" employee={employee} site={site} start={row.start_date} end={row.end_date} value={reliever} onChange={setReliever} disabled={mutation.isPending} error={errors.reliever_employee_id} />}
            {Object.entries(errors).filter(([key]) => !['_form', 'decision_note', 'actual_return_date', 'reliever_employee_id'].includes(key)).map(([key, message]) => <p key={key} role="alert" className="text-sm text-red-700">{message}</p>)}
          </form>}
        </div><div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 bg-white px-6 py-4">
          {mode ? <><Button variant="outline" className="min-h-11" disabled={mutation.isPending} onClick={() => { setMode(null); setErrors({}); }}>Cancel</Button><Button form="leave-action-form" type="submit" className={primaryClass} disabled={mutation.isPending}>{mutation.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}{mode === 'approve' ? 'Approve leave' : mode === 'reject' ? 'Reject leave' : mode === 'return' ? 'Confirm return' : 'Assign reliever'}</Button></>
            : <>{canDecide(user, row) && <Button variant="outline" className="min-h-11" onClick={event => begin('reject', event)}>Reject</Button>}{action && !(action === 'reliever' && !covers.isSuccess) ? <Button className={primaryClass} onClick={event => begin(action, event)}>{action === 'approve' ? <Check className="mr-2 h-4 w-4" /> : action === 'return' ? <CornerDownLeft className="mr-2 h-4 w-4" /> : <UserPlus className="mr-2 h-4 w-4" />}{action === 'approve' ? 'Approve' : action === 'return' ? 'Confirm return' : 'Assign reliever'}</Button> : <Button variant="outline" className="min-h-11" onClick={onClose}>Close</Button>}</>}
        </div></>}
  </SheetContent></Sheet>;
}
