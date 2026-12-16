import { useEffect, useMemo, useRef, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarDays, CalendarClock, Clock3, AlertCircle, Plus, Search, ArrowUpRight, RefreshCw, ChevronLeft, ChevronRight, ListFilter } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { useFilterState } from '@/hooks/useFilterState';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import leaveService from '@/services/leaveService';
import { LEAVE_ROLES, tanzaniaToday, filterLeaves, inSummary, rangeLabel, STATUS_LABELS, monthRange } from '@/utils/leave';
import { Field, Choice, ErrorState, GuardSummary, CoverSummary, StatusBadge, primaryClass } from '@/components/leave/LeaveShared';
import LeaveCalendar from '@/components/leave/LeaveCalendar';
import LeaveRequestDrawer from '@/components/leave/LeaveRequestDrawer';
import LeaveDetailsDrawer from '@/components/leave/LeaveDetailsDrawer';

const DEFAULTS = { search: '', status: 'all', type: 'all', zone: 'all', site: 'all', summary: '', tab: 'requests', month: '', page: '1' };
const CARDS = [
  { key: 'pending', label: 'Pending', caption: 'Awaiting a decision', icon: Clock3 },
  { key: 'on_leave', label: 'On leave now', caption: 'Approved · away today', icon: CalendarDays },
  { key: 'starting', label: 'Starting in 7 days', caption: 'Approved · next seven days', icon: CalendarClock },
  { key: 'overdue', label: 'Overdue return', caption: 'Return not yet recorded', icon: AlertCircle },
];
const PAGE_SIZE = 12;
export default function LeavePage() {
  const { user } = useAuth();
  const allowed = LEAVE_ROLES.has(user?.role);
  const client = useQueryClient();
  const { filters, setFilters: persistFilters } = useFilterState(DEFAULTS);
  // Match IssuancesPage: rapid URL edits must not restore a just-cleared filter.
  const pendingFilters = useRef({});
  useEffect(() => {
    if (Object.entries(pendingFilters.current).every(([key, value]) => filters[key] === value)) pendingFilters.current = {};
  }, [filters]);
  const setFilters = changes => {
    pendingFilters.current = { ...pendingFilters.current, ...changes };
    persistFilters(pendingFilters.current);
  };
  const setFilter = (key, value) => setFilters({ [key]: value });
  const [today, setToday] = useState(tanzaniaToday);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState(null);
  useEffect(() => { const timer = setInterval(() => setToday(tanzaniaToday()), 60_000); return () => clearInterval(timer); }, []);
  const contextQuery = useQuery({ queryKey: ['leave-context', user?.org_id, user?.role], queryFn: () => leaveService.context(user.role), enabled: allowed, staleTime: 60_000, refetchOnWindowFocus: true });
  const requestsQuery = useQuery({ queryKey: ['leave-requests', user?.org_id, user?.role], queryFn: leaveService.listAll, enabled: allowed, staleTime: 30_000, refetchOnWindowFocus: true });
  const context = contextQuery.data;
  const loading = contextQuery.isPending || requestsQuery.isPending;
  const failed = contextQuery.isError || requestsQuery.isError;
  const rows = useMemo(() => {
    if (!context || !requestsQuery.data) return [];
    const employees = new Map(context.employees.map(row => [row.id, row]));
    const regions = new Map(context.regions.map(row => [row.id, row]));
    const types = new Map(context.types.map(row => [row.id, row]));
    return requestsQuery.data.map(row => ({ ...row, employee: employees.get(row.employee_id),
      type_name: types.get(row.leave_type_id)?.name || 'Type unavailable', zone_id: regions.get(employees.get(row.employee_id)?.region_id)?.zone_id }));
  }, [context, requestsQuery.data]);
  const filtered = filterLeaves(rows, filters, today);
  const summaryRows = filterLeaves(rows, { ...filters, status: 'all', summary: '' }, today);
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const page = Math.min(Number(filters.page), totalPages);
  const visible = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const tab = filters.tab === 'calendar' ? 'calendar' : 'requests';
  const month = monthRange(filters.month) ? filters.month : today.slice(0, 7);
  const activeFilter = Object.keys(DEFAULTS).filter(key => !['page', 'tab', 'month'].includes(key)).some(key => filters[key] !== DEFAULTS[key]);
  const clear = () => setFilters({ search: '', status: 'all', type: 'all', zone: 'all', site: 'all', summary: '', page: '1' });
  const refresh = () => { contextQuery.refetch(); requestsQuery.refetch(); client.invalidateQueries({ queryKey: ['leave-relievers'] }); };
  const invalidate = () => {
    ['leave-requests', 'leave-context', 'leave-request', 'leave-relievers', 'leave-available-guards', 'employees', 'employee', 'allocations', 'available-guards', 'daily-logs'].forEach(key => client.invalidateQueries({ queryKey: [key] }));
  };
  if (!allowed) return <Navigate to="/dashboard" replace />;
  const availableZones = context ? context.zones.filter(zone => user.role !== 'zone_manager' || context.employees.some(employee => context.regions.some(region => region.id === employee.region_id && region.zone_id === zone.id))) : [];
  const availableSites = context?.sites.filter(site => filters.zone === 'all' || context.regions.some(region => region.id === site.region_id && region.zone_id === filters.zone)) || [];
  return <div className="mx-auto w-full min-w-0 max-w-[1440px] space-y-6" data-testid="leave-page">
    <header className="flex flex-wrap items-center justify-between gap-4"><div><h1 className="text-2xl font-bold tracking-tight text-slate-900">Leave</h1><p className="mt-1 text-sm text-slate-500">Plan time away, arrange cover and keep track of returns.</p></div><Button className={primaryClass} onClick={() => setCreating(true)} disabled={loading || failed}><Plus className="mr-2 h-4 w-4" />Request leave</Button></header>
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Leave summary">{CARDS.map(({ key, label, caption, icon: Icon }) => {
      const count = summaryRows.filter(row => inSummary(row, key, today)).length;
      const overdue = key === 'overdue' && count > 0 && !loading && !failed;
      return <button key={key} type="button" aria-pressed={filters.summary === key} disabled={loading || failed} onClick={() => setFilters({ summary: filters.summary === key ? '' : key, status: 'all', tab: 'requests' })}
        className={`min-w-0 rounded-xl border bg-white p-4 text-left transition hover:shadow-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-700 ${filters.summary === key ? 'border-slate-700 ring-1 ring-slate-700' : overdue ? 'border-red-200' : 'border-slate-200'}`}>
        <div className="mb-4 flex items-center justify-between"><span className={`flex h-8 w-8 items-center justify-center rounded-lg ${overdue ? 'bg-red-50 text-red-600' : 'bg-slate-50 text-slate-500'}`}><Icon className="h-4 w-4" /></span><ArrowUpRight className="h-3.5 w-3.5 text-slate-300" /></div>
        {loading ? <Skeleton className="mb-2 h-8 w-12" /> : <p className={`text-3xl font-semibold tracking-tight ${overdue ? 'text-red-700' : 'text-slate-900'}`}>{failed ? '—' : count}</p>}
        <p className="mt-1 text-sm font-medium text-slate-700">{label}</p><p className="mt-1 hidden text-xs text-slate-400 sm:block">{caption}</p>
      </button>;
    })}</div>
    <Tabs value={tab} onValueChange={value => setFilter('tab', value)} className="space-y-4">
      <div className="flex items-center justify-between gap-3"><TabsList className="h-12 bg-slate-100 p-1"><TabsTrigger value="requests" className="min-h-11 px-4"><ListFilter className="mr-2 h-4 w-4" />Requests</TabsTrigger><TabsTrigger value="calendar" className="min-h-11 px-4"><CalendarDays className="mr-2 h-4 w-4" />Calendar</TabsTrigger></TabsList>
        <Button variant="outline" className="h-11 w-11 shrink-0 p-0" aria-label="Refresh leave" disabled={contextQuery.isFetching || requestsQuery.isFetching} onClick={refresh}><RefreshCw className={`h-4 w-4 ${contextQuery.isFetching || requestsQuery.isFetching ? 'animate-spin' : ''}`} /></Button>
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-4"><div className="grid min-w-0 grid-cols-2 gap-3 xl:grid-cols-[minmax(180px,1.5fr)_repeat(4,minmax(120px,1fr))]">
        <Field id="leave-search" label="Search guard" className="col-span-2 xl:col-span-1"><div className="relative"><Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400" /><Input id="leave-search" className="min-h-11 pl-9" placeholder="Name or guard number" value={filters.search} onChange={event => setFilter('search', event.target.value)} /></div></Field>
        <Field id="filter-status" label="Status"><Choice id="filter-status" value={filters.status} onChange={value => setFilters({ status: value, summary: '' })} options={[{ value: 'all', label: 'All statuses' }, ...Object.entries(STATUS_LABELS).map(([value, label]) => ({ value, label }))]} /></Field>
        <Field id="filter-type" label="Type"><Choice id="filter-type" value={filters.type} onChange={value => setFilter('type', value)} options={[{ value: 'all', label: 'All leave types' }, ...(context?.types || []).map(row => ({ value: row.id, label: row.name }))]} /></Field>
        <Field id="filter-zone" label="Zone"><Choice id="filter-zone" value={filters.zone} onChange={value => setFilters({ zone: value, site: 'all' })} options={[{ value: 'all', label: user.role === 'zone_manager' ? 'My zones' : 'All zones' }, ...availableZones.map(row => ({ value: row.id, label: row.zone_name }))]} /></Field>
        <Field id="filter-site" label="Current site"><Choice id="filter-site" value={filters.site} onChange={value => setFilter('site', value)} options={[{ value: 'all', label: 'All sites' }, ...availableSites.map(row => ({ value: row.id, label: row.site_name }))]} /></Field>
      </div><div className="mt-2 flex min-h-11 flex-wrap items-center justify-between gap-2"><p className="text-xs leading-5 text-slate-400">{filters.summary ? `${CARDS.find(card => card.key === filters.summary)?.label || 'Summary'} · ` : ''}Summary follows guard, type, zone and site filters.</p>{activeFilter && <Button variant="ghost" className="min-h-11 text-xs" onClick={clear}>Clear filters</Button>}</div></div>
    <TabsContent value={tab}>
    {failed ? <ErrorState title="Leave could not be loaded" message="We could not load the complete request list. Counts and calendar are unavailable until it is complete." retry={refresh} />
      : loading ? <div aria-label="Loading leave requests" className="space-y-3">{[1, 2, 3, 4].map(key => <Skeleton key={key} className="h-24 rounded-xl" />)}</div>
        : tab === 'calendar' ? <LeaveCalendar rows={filtered} month={month} onMonthChange={value => setFilter('month', value)} today={today} onOpen={setSelected} />
          : !filtered.length ? <div className="rounded-xl border border-slate-200 bg-white px-5 py-16 text-center"><CalendarDays className="mx-auto mb-4 h-10 w-10 text-slate-300" /><h2 className="font-semibold text-slate-900">{activeFilter ? 'No requests match these filters' : 'No leave requests yet'}</h2><p className="mt-2 text-sm text-slate-500">{activeFilter ? 'Try another guard, status or site.' : 'Use Request leave to plan a guard’s time away.'}</p>{activeFilter && <Button variant="outline" className="mt-4 min-h-11" onClick={clear}>Clear filters</Button>}</div>
            : <section aria-label="Leave requests" className="overflow-hidden rounded-xl border border-slate-200 bg-white">
              <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3"><h2 className="text-sm font-semibold text-slate-800">Requests <span className="ml-1 font-normal text-slate-400">{filtered.length}</span></h2><span className="text-xs text-slate-400">{(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, filtered.length)} of {filtered.length}</span></div>
              <div className="hidden grid-cols-[minmax(150px,1.4fr)_minmax(100px,0.8fr)_minmax(180px,1.4fr)_minmax(100px,0.8fr)_110px] gap-4 border-b border-slate-100 bg-slate-50/60 px-4 py-3 text-xs font-medium text-slate-400 xl:grid"><span>Guard</span><span>Current site</span><span>Leave</span><span>Reliever</span><span>Status</span></div>
              <div className="divide-y divide-slate-100">{visible.map(row => <article key={row.id} className="grid min-w-0 grid-cols-1 gap-3 p-4 transition hover:bg-slate-50/50 sm:grid-cols-2 xl:grid-cols-[minmax(150px,1.4fr)_minmax(100px,0.8fr)_minmax(180px,1.4fr)_minmax(100px,0.8fr)_110px] xl:items-center xl:gap-4">
                <button type="button" onClick={() => setSelected(row.id)} className="min-h-11 min-w-0 rounded-md text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-slate-700" aria-label={`Open leave for ${row.employee?.first_name || 'guard'} ${row.employee?.last_name || ''}`}><GuardSummary employee={row.employee} compact /></button>
                <p className="min-w-0 text-sm text-slate-500"><span className="mr-2 text-xs text-slate-400 xl:hidden">Current site</span>{row.employee?.current_site_name || context.sites.find(site => site.id === row.employee?.current_site_id)?.site_name || 'No current site'}</p>
                <button type="button" className="min-h-11 min-w-0 rounded-md text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-slate-700" onClick={() => setSelected(row.id)}><p className="text-sm font-medium text-slate-700">{row.type_name}</p><p className="mt-1 text-xs leading-5 text-slate-500">{rangeLabel(row)}</p></button>
                <div className="flex min-h-11 items-center gap-2 xl:block"><span className="text-xs text-slate-400 xl:hidden">Cover</span><CoverSummary requestId={row.id} employees={context.employees} /></div>
                <div className="flex items-center gap-3"><StatusBadge status={row.status} />{row.overdue_return && <span className="text-xs text-red-700 xl:hidden">Overdue return</span>}</div>
              </article>)}</div>
              <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3"><p className="text-xs text-slate-500">Page {page} of {totalPages}</p><div className="flex gap-2"><Button variant="outline" className="h-11 w-11 p-0" aria-label="Previous page" disabled={page <= 1} onClick={() => setFilter('page', String(page - 1))}><ChevronLeft className="h-4 w-4" /></Button><Button variant="outline" className="h-11 w-11 p-0" aria-label="Next page" disabled={page >= totalPages} onClick={() => setFilter('page', String(page + 1))}><ChevronRight className="h-4 w-4" /></Button></div></div>
            </section>}
    </TabsContent></Tabs>
    {context && <LeaveRequestDrawer open={creating} onOpenChange={setCreating} context={context} onCreated={invalidate} onSaved={id => { invalidate(); setSelected(id); }} />}
    {selected && context && <LeaveDetailsDrawer key={selected} id={selected} onClose={() => setSelected(null)} context={context} user={user} today={today} onChanged={invalidate} />}
  </div>;
}
