import { useQuery } from '@tanstack/react-query';
import { AlertCircle, RefreshCw, UserRound } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Avatar, AvatarImage, AvatarFallback } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import employeeService from '@/services/employeeService';
import leaveService from '@/services/leaveService';
import { guardName, STATUS_LABELS, STATUS_STYLES } from '@/utils/leave';

export const primaryClass = 'min-h-11 bg-[#0F172A] text-white hover:bg-slate-800';
export const drawerClass = 'flex h-[100dvh] w-full max-w-full flex-col gap-0 p-0 sm:max-w-xl [&>button]:right-3 [&>button]:top-3 [&>button]:flex [&>button]:h-11 [&>button]:w-11 [&>button]:items-center [&>button]:justify-center';
export function ErrorState({ title = 'Unable to load this information', retry, message }) {
  return <div role="alert" className="rounded-xl border border-slate-200 bg-white p-5 text-sm">
    <div className="flex gap-3"><AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" /><div className="min-w-0"><p className="font-medium text-slate-900">{title}</p><p className="mt-1 break-words text-slate-500">{message || 'Your changes are safe. Please try again.'}</p></div></div>
    {retry && <Button type="button" variant="outline" className="mt-3 min-h-11" onClick={retry}><RefreshCw className="mr-2 h-4 w-4" />Retry</Button>}
  </div>;
}
export function Field({ id, label, error, required, hint, children, className = '' }) {
  return <div className={`min-w-0 space-y-2 ${className}`}><Label htmlFor={id} className="text-slate-700">{label}{required && <span aria-hidden="true"> *</span>}</Label>{children}
    {hint && <p className="text-xs leading-5 text-slate-500">{hint}</p>}
    {error && <p id={`${id}-error`} role="alert" className="text-sm text-red-700">{error}</p>}
  </div>;
}
export const errorProps = (id, error) => ({ 'aria-invalid': Boolean(error), 'aria-describedby': error ? `${id}-error` : undefined });
export function Choice({ id, value, onChange, options, placeholder, disabled, error }) {
  return <Select value={value || ''} onValueChange={onChange} disabled={disabled}>
    <SelectTrigger id={id} {...errorProps(id, error)} className="min-h-11 w-full min-w-0 bg-white"><SelectValue placeholder={placeholder} /></SelectTrigger>
    <SelectContent>{options.map(option => <SelectItem className="min-h-11" key={option.value} value={option.value}>{option.label}</SelectItem>)}</SelectContent>
  </Select>;
}
export function GuardSummary({ employee, compact = false }) {
  const name = guardName(employee);
  return <div className="flex min-w-0 items-center gap-3">
    <Avatar className={compact ? 'h-9 w-9 shrink-0' : 'h-12 w-12 shrink-0'}>
      <AvatarImage src={employee?.photo_url} alt="" /><AvatarFallback className="bg-slate-100 text-sm font-medium text-slate-600">{employee ? name.split(' ').filter(Boolean).slice(0, 2).map(s => s[0]).join('') : <UserRound className="h-4 w-4" />}</AvatarFallback>
    </Avatar><div className="min-w-0"><p className="truncate font-medium text-slate-900">{name}</p><p className="text-xs text-slate-500">{employee?.guard_no || employee?.employee_id || 'Guard number unavailable'}</p></div>
  </div>;
}
export function StatusBadge({ status }) {
  return <Badge variant="outline" className={`whitespace-nowrap font-medium ${STATUS_STYLES[status] || ''}`}>{STATUS_LABELS[status] || 'Unknown status'}</Badge>;
}
export function EmployeeName({ id, employees }) {
  const known = employees.find(employee => employee.id === id);
  const query = useQuery({ queryKey: ['employee', id], queryFn: () => employeeService.getById(id), enabled: Boolean(id && !known), retry: false });
  if (!known && query.isPending) return <Skeleton className="inline-block h-4 w-20" />;
  return <span>{guardName(known || query.data)}</span>;
}
export function CoverSummary({ requestId, employees }) {
  const query = useQuery({ queryKey: ['leave-relievers', requestId], queryFn: () => leaveService.relievers(requestId), staleTime: 30_000 });
  if (query.isPending) return <Skeleton className="h-4 w-24" />;
  if (query.isError) return <button type="button" className="min-h-11 text-xs text-slate-600 underline focus-visible:outline focus-visible:outline-2" onClick={event => { event.stopPropagation(); query.refetch(); }}>Relievers unavailable · Retry</button>;
  if (!query.data.length) return <span className="text-xs font-medium text-amber-700">No reliever</span>;
  return <div className="text-xs text-slate-600"><EmployeeName id={query.data[0].reliever_employee_id} employees={employees} />{query.data.length > 1 && <span> +{query.data.length - 1}</span>}</div>;
}
export function LeaveStateBadge({ onLeave, overdue, className = '' }) {
  if (!onLeave && !overdue) return null;
  return <Badge variant="outline" data-testid="leave-state-badge" className={`whitespace-nowrap font-medium ${overdue ? 'border-red-200 bg-red-50 text-red-700' : 'border-amber-200 bg-amber-50 text-amber-800'} ${className}`}>{overdue ? 'Overdue return' : 'On leave'}</Badge>;
}
