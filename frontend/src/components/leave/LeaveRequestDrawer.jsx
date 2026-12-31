import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { CalendarDays, Loader2, Paperclip } from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Skeleton } from '@/components/ui/skeleton';
import EmployeeAutocomplete from '@/components/EmployeeAutocomplete';
import employeeService from '@/services/employeeService';
import storageService from '@/services/storageService';
import allocationService from '@/services/allocationService';
import leaveService from '@/services/leaveService';
import { leaveDays, addDays, dateLabel, formErrors, saveRequestAndCover } from '@/utils/leave';
import { Field, Choice, ErrorState, errorProps, GuardSummary, drawerClass, primaryClass } from './LeaveShared';

export function RelieverPicker({ id = 'reliever', employee, site, start, end, value, onChange, disabled, error }) {
  const enabled = Boolean(employee && site?.region_id && leaveDays(start, end));
  const query = useQuery({ queryKey: ['leave-available-guards', employee?.id, site?.region_id, start, end],
    queryFn: () => allocationService.getAvailableGuards({ region_id: site.region_id, start_date: start, end_date: end }), enabled, staleTime: 0 });
  const choices = (query.data || []).filter(row => row.id !== employee?.id);
  return <Field id={id} label="Reliever" error={error} hint={site ? 'Only guards free for the selected dates in this site’s region are shown.' : 'Choose an allocated guard to assign cover.'}>
    {!enabled ? <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-500">Choose a guard with a site and a valid date range first.</p>
      : query.isPending ? <Skeleton className="h-11 w-full" />
        : query.isError ? <ErrorState title="Unable to load available relievers" retry={() => query.refetch()} />
          : <EmployeeAutocomplete id={id} {...errorProps(id, error)} employees={choices} value={value || 'none'} onValueChange={next => onChange(next === 'none' ? '' : next)} includeNone noneLabel="No reliever yet" placeholder="Search available guards…" emptyText="No available guards in this region" triggerClassName="min-h-11" className="[&_[cmdk-item]]:min-h-11 [&_[cmdk-input]]:min-h-11" disabled={disabled} />}
  </Field>;
}

export default function LeaveRequestDrawer({ open, onOpenChange, context, onSaved, onCreated, defaultEmployeeId }) {
  const blank = { employee_id: '', leave_type_id: '', start_date: '', end_date: '', reason: '', document_url: '', reliever_employee_id: '' };
  const [form, setForm] = useState(blank);
  const [file, setFile] = useState(null);
  const [errors, setErrors] = useState({});
  const [savedRequest, setSavedRequest] = useState(null);
  const savedRef = useRef(null);
  const uploadedRef = useRef(null);
  const formRef = useRef(null);
  // Opened from an employee page: prefill that guard (still editable) unless a request is mid-save.
  useEffect(() => {
    if (open && defaultEmployeeId && !savedRef.current) setForm(current => current.employee_id ? current : { ...current, employee_id: defaultEmployeeId });
  }, [open, defaultEmployeeId]);
  const employee = context.employees.find(row => row.id === form.employee_id);
  const site = context.sites.find(row => row.id === employee?.current_site_id);
  const type = context.types.find(row => row.id === form.leave_type_id);
  const days = leaveDays(form.start_date, form.end_date);
  const activeEmployees = context.employees.filter(row => ['active', 'rehired'].includes(row.employment_status) && row.employee_type === 'guard');
  const contract = useQuery({ queryKey: ['employee', employee?.id, 'active-contract'], queryFn: async () => { try { return await employeeService.getActiveContract(employee.id); } catch (error) { if (error.response?.status === 404) return null; throw error; } }, enabled: open && Boolean(employee), retry: false });
  const documents = useQuery({ queryKey: ['employee', employee?.id, 'documents'], queryFn: () => storageService.getEmployeeDocuments(employee.id), enabled: open && Boolean(employee) });
  const set = (key, value) => {
    setForm(current => ({ ...current, [key]: value, ...(['employee_id', 'start_date', 'end_date'].includes(key) ? { reliever_employee_id: '' } : {}), ...(key === 'employee_id' ? { document_url: '' } : {}) }));
    setErrors(current => ({ ...current, [key]: '', _form: '' }));
    if (key === 'employee_id') { setFile(null); uploadedRef.current = null; }
  };
  const mutation = useMutation({ retry: false, mutationFn: async () => {
    let documentPath = form.document_url || uploadedRef.current;
    if (!savedRef.current && file && !uploadedRef.current) {
      try {
        const uploaded = await storageService.uploadDocument(form.employee_id, file, 'other', `Leave supporting document — ${file.name}`);
        if (!uploaded.gcs_path) throw new Error('The upload did not return a document path. Please retry.');
        uploadedRef.current = uploaded.gcs_path; documentPath = uploaded.gcs_path;
      } catch (error) { throw { ...error, response: { data: { detail: `Document upload failed: ${error.response?.data?.detail || error.message || 'Please retry.'}` } } }; }
    }
    return saveRequestAndCover({ savedRequest: savedRef.current,
      payload: { employee_id: form.employee_id, leave_type_id: form.leave_type_id, start_date: form.start_date, end_date: form.end_date, reason: form.reason.trim(), document_url: documentPath || null },
      cover: form.reliever_employee_id ? { reliever_employee_id: form.reliever_employee_id, site_id: site.id, start_date: form.start_date, end_date: form.end_date } : null,
      create: leaveService.create, assign: leaveService.assign,
      onCreated: row => { savedRef.current = row; setSavedRequest(row); onCreated(row); },
    });
  }, onSuccess: row => {
    toast.success('Leave request submitted');
    if (row.warnings?.length) toast.warning(row.warnings.join('. '));
    setForm(blank); setFile(null); setSavedRequest(null); savedRef.current = null; uploadedRef.current = null; setErrors({});
    onSaved(row.id); onOpenChange(false);
  }, onError: error => {
    const next = formErrors(error);
    if (savedRef.current) next._form = 'The leave request is saved. Cover was not assigned. Retry the assignment or choose “No reliever yet” to finish without it.';
    setErrors(next);
  } });
  const submit = event => {
    event.preventDefault(); if (mutation.isPending) return;
    const next = {};
    if (!form.employee_id) next.employee_id = 'Choose a guard.';
    if (!form.leave_type_id) next.leave_type_id = 'Choose a leave type.';
    if (!days) next.start_date = 'Choose a valid start and end date.';
    if (!form.reason.trim()) next.reason = 'Add a reason for this request.';
    if (type?.requires_document && !file && !form.document_url && !uploadedRef.current) next.document_url = 'This leave type requires a document.';
    if (form.reliever_employee_id && !site) next.reliever_employee_id = 'The guard needs a site before cover can be assigned.';
    setErrors(next);
    if (Object.keys(next).length) { requestAnimationFrame(() => formRef.current?.querySelector('[aria-invalid="true"]')?.focus()); return; }
    mutation.mutate();
  };
  const locked = mutation.isPending || Boolean(savedRequest);
  return <Sheet open={open} onOpenChange={value => { if (!mutation.isPending) onOpenChange(value); }}><SheetContent className={drawerClass} closeDisabled={mutation.isPending} onInteractOutside={event => { if (mutation.isPending) event.preventDefault(); }}>
    <SheetHeader className="border-b border-slate-100 px-6 pb-5 pt-6 pr-16 text-left"><SheetTitle>Request leave</SheetTitle><SheetDescription>Plan time away and arrange cover for your guard.</SheetDescription></SheetHeader>
    <form ref={formRef} onSubmit={submit} noValidate className="flex min-h-0 flex-1 flex-col">
      <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
        {errors._form && <ErrorState title={savedRequest ? 'Request saved · cover needs attention' : 'Request not submitted'} message={errors._form} />}
        <Field id="leave-guard" label="Guard" error={errors.employee_id} required>
          <EmployeeAutocomplete id="leave-guard" {...errorProps('leave-guard', errors.employee_id)} employees={activeEmployees} value={form.employee_id} onValueChange={value => set('employee_id', value)} placeholder="Search by name or guard number…" triggerClassName="min-h-11" className="[&_[cmdk-item]]:min-h-11 [&_[cmdk-input]]:min-h-11" disabled={locked} />
        </Field>
        {employee && <div className="space-y-3 rounded-xl bg-slate-50 p-4"><GuardSummary employee={employee} compact /><div className="grid grid-cols-2 gap-3 text-xs"><div><p className="text-slate-400">Current site</p><p className="mt-1 font-medium text-slate-700">{site?.site_name || employee.current_site_name || 'Unallocated'}</p></div><div><p className="text-slate-400">Contract ends</p>{contract.isPending ? <Skeleton className="mt-1 h-4 w-20" /> : contract.isError ? <button type="button" className="min-h-11 underline" onClick={() => contract.refetch()}>Unavailable · Retry</button> : <p className="mt-1 font-medium text-slate-700">{contract.data?.end_date ? dateLabel(contract.data.end_date, true) : 'No end date recorded'}</p>}</div></div></div>}
        <Field id="leave-type" label="Leave type" required error={errors.leave_type_id}><Choice id="leave-type" value={form.leave_type_id} onChange={value => set('leave_type_id', value)} options={context.types.filter(row => row.active).map(row => ({ value: row.id, label: row.name }))} placeholder="Choose leave type" disabled={locked} error={errors.leave_type_id} /></Field>
        <div className="grid grid-cols-1 gap-4 min-[400px]:grid-cols-2">
          <Field id="leave-start" label="First day of leave" required error={errors.start_date}><Input id="leave-start" type="date" className="min-h-11 min-w-0" value={form.start_date} onChange={event => set('start_date', event.target.value)} disabled={locked} {...errorProps('leave-start', errors.start_date)} /></Field>
          <Field id="leave-end" label="Last day of leave" required error={errors.end_date}><Input id="leave-end" type="date" min={form.start_date || undefined} className="min-h-11 min-w-0" value={form.end_date} onChange={event => set('end_date', event.target.value)} disabled={locked} {...errorProps('leave-end', errors.end_date)} /></Field>
        </div>
        <div aria-live="polite" className="flex gap-2 rounded-lg bg-blue-50 px-3 py-3 text-sm text-blue-800"><CalendarDays className="mt-0.5 h-4 w-4 shrink-0" /><span>{days ? `${days} ${days === 1 ? 'day' : 'days'} · returns to work ${dateLabel(addDays(form.end_date, 1), true)}` : 'Select dates to calculate calendar days.'}</span></div>
        {contract.data?.end_date && form.end_date > contract.data.end_date && <p className="text-sm text-amber-700">These dates extend beyond the current contract. The request can still be submitted.</p>}
        <Field id="leave-reason" label="Reason" required error={errors.reason}><Textarea id="leave-reason" rows={3} maxLength={5000} value={form.reason} onChange={event => set('reason', event.target.value)} placeholder="Briefly explain the reason for leave…" disabled={locked} {...errorProps('leave-reason', errors.reason)} /></Field>
        <Field id="leave-document" label="Supporting document" required={type?.requires_document} error={errors.document_url} hint="PDF or image, up to 20 MB. Saved in the guard’s documents.">
          {employee && documents.isError && <ErrorState title="Existing documents could not be loaded" retry={() => documents.refetch()} />}
          {employee && documents.data?.some(doc => doc.gcs_path) && <><Label htmlFor="leave-existing-document" className="sr-only">Existing supporting document</Label><Choice id="leave-existing-document" value={form.document_url || 'none'} onChange={value => { set('document_url', value === 'none' ? '' : value); setFile(null); uploadedRef.current = null; }} options={[{ value: 'none', label: 'Upload a new document or leave empty' }, ...documents.data.filter(doc => doc.gcs_path).map(doc => ({ value: doc.gcs_path, label: doc.title || doc.original_filename || 'Employee document' }))]} placeholder="Use an existing document" disabled={locked} /></>}
          <Input id="leave-document" type="file" accept="application/pdf,image/jpeg,image/png,image/webp" className="min-h-11 text-xs file:mr-2" disabled={locked || !employee} {...errorProps('leave-document', errors.document_url)} onChange={event => {
            const next = event.target.files?.[0];
            if (next && (next.size > 20 * 1024 * 1024 || !['application/pdf', 'image/jpeg', 'image/png', 'image/webp'].includes(next.type))) { setErrors(current => ({ ...current, document_url: 'Choose a PDF, JPG, PNG or WebP file under 20 MB.' })); setFile(null); uploadedRef.current = null; event.target.value = ''; return; }
            setFile(next || null); uploadedRef.current = null; set('document_url', '');
          }} />
          {file && <p className="flex items-center gap-2 break-all text-xs text-slate-500"><Paperclip className="h-3 w-3 shrink-0" />{file.name}{uploadedRef.current ? ' · uploaded' : ''}</p>}
        </Field>
        <div className="border-t border-slate-100 pt-5"><p className="mb-3 text-xs font-medium uppercase tracking-wider text-slate-400">Optional cover</p><RelieverPicker employee={employee} site={site} start={form.start_date} end={form.end_date} value={form.reliever_employee_id} onChange={value => set('reliever_employee_id', value)} disabled={mutation.isPending} error={errors.reliever_employee_id} /></div>
      </div>
      <div className="flex justify-end gap-3 border-t border-slate-100 bg-white px-6 py-4"><Button type="button" variant="outline" className="min-h-11" disabled={mutation.isPending} onClick={() => onOpenChange(false)}>Close</Button><Button type="submit" className={primaryClass} disabled={mutation.isPending}>{mutation.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}{savedRequest ? (form.reliever_employee_id ? 'Retry assignment' : 'Finish request') : 'Request leave'}</Button></div>
    </form>
  </SheetContent></Sheet>;
}
