import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { useZoneScope } from '@/hooks/useZoneScope';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Checkbox } from '@/components/ui/checkbox';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { AlertTriangle, Download, Info, Loader2, Search, Send, Users, X } from 'lucide-react';
import { BackButton } from '@/components/common/BackButton';
import { LoadingButton } from '@/components/common/LoadingButton';
import smsService from '@/services/smsService';
import employeeService from '@/services/employeeService';
import clientService from '@/services/clientService';
import zoneService from '@/services/zoneService';
import regionService from '@/services/regionService';
import siteService from '@/services/siteService';
import allocationService from '@/services/allocationService';
import { formatApiError } from '@/utils/errors';
import {
  ISSUE_LABELS, PLACEHOLDERS, PLACEHOLDER_LABELS, buildRecipients, countSegments, describeTimeZone, downloadCsv,
  hasAnyRecipient, insertPlaceholder, localInputToIso, minScheduleInput, nonGsmCharacters, parseManualNumbers, toCsv,
} from '@/utils/sms';
import { TestModeBanner, formatDateTime, useSmsSettings } from '@/components/sms/SmsBits';

const EMPTY_FILTER = { employee_type: 'all', zone_id: 'all', region_id: 'all', site_id: 'all', unallocated: false };
const EMPLOYEE_PAGE = 50;

const useDebounced = (value, delay) => {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
};

const ISSUE_CSV_COLUMNS = [
  { label: 'Problem', value: (i) => ISSUE_LABELS[i.reason] || i.reason },
  { key: 'recipient_type', label: 'Type' },
  { key: 'name', label: 'Name' },
  { key: 'phone', label: 'Phone as stored' },
  { key: 'duplicate_of', label: 'Duplicate of' },
  { key: 'recipient_id', label: 'Record id' },
];

const Count = ({ label, value, tone = 'text-slate-900' }) => (
  <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
    <p className="text-xs text-slate-500">{label}</p>
    <p className={`text-lg font-semibold tabular-nums ${tone}`}>{value ?? 0}</p>
  </div>
);

const SmsCompose = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { isZoneScoped } = useZoneScope();
  const settings = useSmsSettings();
  const limits = settings.data || { max_recipients: 1000, confirm_above: 50, max_segments: 5 };

  // ---------------- recipients state
  const [tab, setTab] = useState('employees');
  const [empFilter, setEmpFilter] = useState(EMPTY_FILTER);
  const [empSearch, setEmpSearch] = useState('');
  const [empLimit, setEmpLimit] = useState(EMPLOYEE_PAGE);
  const [selectedEmployees, setSelectedEmployees] = useState({}); // id -> name
  const [selectAllMatching, setSelectAllMatching] = useState(false);
  const [clientSearch, setClientSearch] = useState('');
  const [selectedClients, setSelectedClients] = useState({}); // id -> name
  const [manualText, setManualText] = useState('');

  // ---------------- message state
  const [name, setName] = useState('');
  const [message, setMessage] = useState('');
  const textareaRef = useRef(null);
  const [when, setWhen] = useState('now');
  const [scheduleAt, setScheduleAt] = useState('');
  const [confirmOpen, setConfirmOpen] = useState(false);

  const debouncedEmpSearch = useDebounced(empSearch, 300);
  const debouncedClientSearch = useDebounced(clientSearch, 300);
  const setFilterField = (key, value) => {
    setEmpFilter((prev) => {
      const next = { ...prev, [key]: value };
      if (key === 'zone_id') next.region_id = 'all';
      if (key === 'site_id' && value !== 'all') next.unallocated = false;
      return next;
    });
    setEmpLimit(EMPLOYEE_PAGE);
  };

  // ---------------- lookups (all scoped by the backend for zone managers)
  const zonesQuery = useQuery({ queryKey: ['zones', 'filter'], queryFn: () => zoneService.getAll() });
  const regionsQuery = useQuery({
    queryKey: ['regions', 'filter', empFilter.zone_id],
    queryFn: () => regionService.getAll({ zone_id: empFilter.zone_id !== 'all' ? empFilter.zone_id : undefined }),
  });
  const sitesQuery = useQuery({ queryKey: ['sites', 'options'], queryFn: () => siteService.getOptions() });
  const zones = zonesQuery.data || [];
  const zoneIds = useMemo(() => new Set(zones.map((z) => z.id)), [zones]);
  // /regions is not zone-scoped: show a zone manager only the regions of their zones.
  const regions = (regionsQuery.data || []).filter((r) => !isZoneScoped || zoneIds.has(r.zone_id));
  const sites = sitesQuery.data || [];

  const siteMode = empFilter.site_id !== 'all';
  const employeesQuery = useQuery({
    queryKey: ['sms', 'employee-picker', { ...empFilter, search: debouncedEmpSearch, limit: empLimit }],
    enabled: tab === 'employees',
    placeholderData: (prev) => prev,
    queryFn: async () => {
      if (siteMode) {
        // /employees cannot filter by site: list the site's current guards instead.
        const guards = await allocationService.getSiteGuards(empFilter.site_id);
        const term = debouncedEmpSearch.trim().toLowerCase();
        const rows = guards
          .filter((g) => g.status === 'active')
          .map((g) => ({ id: g.employee_id, name: g.employee_name || 'Unnamed', guard_no: g.guard_no, phone: g.phone, site: g.site_name }))
          .filter((g) => !term || `${g.name} ${g.guard_no || ''}`.toLowerCase().includes(term));
        return { rows, total: rows.length };
      }
      const result = await employeeService.getAll({
        page: 1,
        page_size: Math.min(empLimit, 500),
        search: debouncedEmpSearch || undefined,
        employee_type: empFilter.employee_type,
        zone_id: empFilter.zone_id !== 'all' ? empFilter.zone_id : undefined,
        region_id: empFilter.region_id !== 'all' ? empFilter.region_id : undefined,
        availability_status: empFilter.unallocated ? 'available' : undefined,
      });
      return {
        rows: result.data.map((e) => ({ id: e.id, name: e.full_name, guard_no: e.guard_no, phone: e.phone_1, site: e.current_site_name })),
        total: result.total,
      };
    },
  });
  const employeeRows = employeesQuery.data?.rows || [];
  const employeeTotal = employeesQuery.data?.total || 0;

  const clientsQuery = useQuery({
    queryKey: ['sms', 'client-picker', debouncedClientSearch],
    enabled: tab === 'clients' && !isZoneScoped,
    placeholderData: (prev) => prev,
    queryFn: () => clientService.getAll({ page: 1, page_size: 100, search: debouncedClientSearch || undefined, status_filter: 'active' }),
  });
  const clientRows = clientsQuery.data?.data || [];

  // ---------------- payload + live preview/review (server renders and counts)
  const manual = useMemo(() => parseManualNumbers(manualText), [manualText]);
  const recipients = useMemo(() => buildRecipients({
    employeeIds: Object.keys(selectedEmployees),
    selectAllMatching,
    employeeFilter: empFilter,
    clientIds: Object.keys(selectedClients),
    manualText,
    zoneScoped: isZoneScoped,
  }), [selectedEmployees, selectAllMatching, empFilter, selectedClients, manualText, isZoneScoped]);
  const trimmed = message.trim();
  const previewBody = useMemo(() => ({ message: trimmed, recipients }), [trimmed, recipients]);
  const debouncedBody = useDebounced(previewBody, 600);
  const previewReady = Boolean(debouncedBody.message) && hasAnyRecipient(debouncedBody.recipients);
  const previewQuery = useQuery({
    queryKey: ['sms', 'preview', debouncedBody],
    enabled: previewReady,
    queryFn: () => smsService.preview(debouncedBody),
    placeholderData: (prev) => prev,
    staleTime: 0,
    retry: false,
  });
  const review = previewReady ? previewQuery.data : null;
  const reviewCurrent = previewReady && debouncedBody === previewBody && !previewQuery.isFetching && !previewQuery.isError;

  // ---------------- message helpers
  const seg = countSegments(trimmed);
  const unicodeChars = nonGsmCharacters(trimmed);
  const usesPlaceholders = PLACEHOLDERS.some((p) => message.includes(`{${p}}`));
  const insert = (key) => {
    const el = textareaRef.current;
    const { value, cursor } = insertPlaceholder(message, key, el?.selectionStart, el?.selectionEnd);
    setMessage(value);
    window.requestAnimationFrame(() => {
      if (el) {
        el.focus();
        el.setSelectionRange(cursor, cursor);
      }
    });
  };

  const scheduledIso = when === 'later' ? localInputToIso(scheduleAt) : null;
  const scheduleError = when === 'later' && (!scheduledIso || new Date(scheduledIso) <= new Date(Date.now() + 60 * 1000))
    ? 'Pick a time at least a couple of minutes from now' : null;

  const blockers = [];
  if (!trimmed) blockers.push('Write a message');
  if (!hasAnyRecipient(recipients)) blockers.push('Choose at least one recipient');
  if (review) {
    if (review.valid_count === 0) blockers.push('No valid recipients');
    if (review.over_recipient_limit) blockers.push(`More than ${review.max_recipients} recipients; split the send`);
    if (review.max_segments > limits.max_segments) blockers.push(`A message is ${review.max_segments} SMS parts; the limit is ${limits.max_segments}`);
  }
  if (scheduleError) blockers.push(scheduleError);
  const canSend = blockers.length === 0 && reviewCurrent && review;

  const createMutation = useMutation({
    mutationFn: () => smsService.create({
      name: name.trim() || undefined,
      message: trimmed,
      recipients,
      scheduled_at: scheduledIso || undefined,
      confirm: true, // the confirm dialog below is the user's confirmation
    }),
    onSuccess: (campaign) => {
      queryClient.invalidateQueries({ queryKey: ['sms'] });
      setConfirmOpen(false);
      if (campaign.scheduled_at) toast.success(`Scheduled for ${formatDateTime(campaign.scheduled_at)}`);
      else if (campaign.status === 'sending') toast.success('Sending started; the rest continues in the background');
      else toast.success(campaign.dry_run ? 'Test send recorded (nothing was sent)' : 'SMS sent');
      navigate(`/sms/${campaign.id}`);
    },
    onError: (error) => {
      setConfirmOpen(false);
      toast.error(formatApiError(error, 'Could not send the SMS'));
    },
  });

  // ---------------- selection helpers
  const toggleEmployee = (row, checked) => setSelectedEmployees((prev) => {
    const next = { ...prev };
    if (checked) next[row.id] = row.name;
    else delete next[row.id];
    return next;
  });
  const selectVisibleEmployees = () => setSelectedEmployees((prev) => {
    const next = { ...prev };
    employeeRows.forEach((r) => { next[r.id] = r.name; });
    return next;
  });
  const toggleClient = (row, checked) => setSelectedClients((prev) => {
    const next = { ...prev };
    if (checked) next[row.id] = row.client_name;
    else delete next[row.id];
    return next;
  });
  const selectedEmployeeCount = Object.keys(selectedEmployees).length;
  const selectedClientCount = Object.keys(selectedClients).length;

  const downloadIssues = () => {
    downloadCsv(`sms-recipient-problems-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(review?.issues || [], ISSUE_CSV_COLUMNS));
  };
  const issuesByReason = (review?.issues || []).reduce((acc, i) => {
    (acc[i.reason] = acc[i.reason] || []).push(i);
    return acc;
  }, {});

  return (
    <div className="space-y-6" data-testid="sms-compose-page">
      <div className="flex items-start gap-3">
        <BackButton to="/sms" label="Back to SMS" />
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">New SMS</h1>
          <p className="text-slate-500 text-sm mt-1">Choose recipients, write the message, review and send.</p>
        </div>
      </div>

      <TestModeBanner dryRun={settings.data?.dry_run || review?.dry_run} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-6 min-w-0">
          {/* ---------------- 1. recipients */}
          <Card>
            <CardHeader className="pb-3"><CardTitle className="text-base">1. Recipients</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              {isZoneScoped && (
                <div className="flex items-start gap-2 rounded-md bg-blue-50 border border-blue-200 px-3 py-2 text-sm text-blue-900">
                  <Info className="w-4 h-4 mt-0.5 shrink-0" />
                  <span>You can message employees in your zones only. The zone, region and site lists show only your zones; anyone outside them is left out when sending.{zonesQuery.isSuccess && zones.length === 0 && ' You have no zones assigned yet.'}</span>
                </div>
              )}
              <Tabs value={tab} onValueChange={setTab}>
                <TabsList>
                  <TabsTrigger value="employees">Employees{selectAllMatching ? ' (all matching)' : selectedEmployeeCount ? ` (${selectedEmployeeCount})` : ''}</TabsTrigger>
                  {!isZoneScoped && <TabsTrigger value="clients">Clients{selectedClientCount ? ` (${selectedClientCount})` : ''}</TabsTrigger>}
                  {!isZoneScoped && <TabsTrigger value="manual">Manual{manual.valid.length ? ` (${manual.valid.length})` : ''}</TabsTrigger>}
                </TabsList>

                <TabsContent value="employees" className="space-y-3 pt-2">
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    <Select value={empFilter.employee_type} onValueChange={(v) => setFilterField('employee_type', v)}>
                      <SelectTrigger><SelectValue placeholder="Type" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">Guards and staff</SelectItem>
                        <SelectItem value="guard">Guards</SelectItem>
                        <SelectItem value="staff">Staff</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select value={empFilter.zone_id} onValueChange={(v) => setFilterField('zone_id', v)}>
                      <SelectTrigger><SelectValue placeholder="Zone" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">{isZoneScoped ? 'All my zones' : 'All zones'}</SelectItem>
                        {zones.map((z) => <SelectItem key={z.id} value={z.id}>{z.zone_name}</SelectItem>)}
                      </SelectContent>
                    </Select>
                    <Select value={empFilter.region_id} onValueChange={(v) => setFilterField('region_id', v)}>
                      <SelectTrigger><SelectValue placeholder="Region" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All regions</SelectItem>
                        {regions.map((r) => <SelectItem key={r.id} value={r.id}>{r.region_name}</SelectItem>)}
                      </SelectContent>
                    </Select>
                    <Select value={empFilter.site_id} onValueChange={(v) => setFilterField('site_id', v)}>
                      <SelectTrigger><SelectValue placeholder="Site" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All sites</SelectItem>
                        {sites.map((s) => <SelectItem key={s.id} value={s.id}>{s.site_name}</SelectItem>)}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                    <div className="relative flex-1">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                      <Input value={empSearch} onChange={(e) => { setEmpSearch(e.target.value); setEmpLimit(EMPLOYEE_PAGE); }} className="pl-9" placeholder="Search name, ID or phone" />
                    </div>
                    <label className="flex items-center gap-2 text-sm text-slate-700">
                      <Checkbox checked={empFilter.unallocated} disabled={siteMode} onCheckedChange={(v) => setFilterField('unallocated', Boolean(v))} />
                      Unallocated only
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-3 rounded-md bg-slate-50 border border-slate-200 px-3 py-2">
                    <label className="flex items-center gap-2 text-sm font-medium text-slate-800">
                      <Checkbox checked={selectAllMatching} onCheckedChange={(v) => setSelectAllMatching(Boolean(v))} data-testid="sms-select-all-matching" />
                      Select all matching these filters
                    </label>
                    <span className="text-xs text-slate-500">
                      {selectAllMatching
                        ? 'Every active employee matching the filters above (search excluded) is included; the list is worked out when you send.'
                        : `${selectedEmployeeCount} ticked`}
                    </span>
                    {!selectAllMatching && (
                      <div className="ml-auto flex gap-2">
                        <Button type="button" variant="outline" size="sm" onClick={selectVisibleEmployees} disabled={!employeeRows.length}>Tick all shown</Button>
                        <Button type="button" variant="ghost" size="sm" onClick={() => setSelectedEmployees({})} disabled={!selectedEmployeeCount}>Clear</Button>
                      </div>
                    )}
                  </div>

                  <div className={`max-h-[360px] overflow-y-auto rounded-md border border-slate-200 divide-y ${selectAllMatching ? 'opacity-60' : ''}`}>
                    {employeesQuery.isLoading ? (
                      <div className="flex justify-center py-8"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
                    ) : employeeRows.length === 0 ? (
                      <p className="py-8 text-center text-sm text-slate-500">No active employees match.</p>
                    ) : employeeRows.map((row) => (
                      <label key={row.id} className="flex items-center gap-3 px-3 py-2 hover:bg-slate-50 cursor-pointer">
                        <Checkbox
                          checked={selectAllMatching || Boolean(selectedEmployees[row.id])}
                          disabled={selectAllMatching}
                          onCheckedChange={(v) => toggleEmployee(row, Boolean(v))}
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-slate-900 truncate">{row.name}{row.guard_no && <span className="ml-2 font-mono text-xs text-slate-500">{row.guard_no}</span>}</p>
                          <p className="text-xs text-slate-500 truncate">{row.site || 'Unallocated'}</p>
                        </div>
                        <span className={`text-xs font-mono ${row.phone ? 'text-slate-600' : 'text-red-600'}`}>{row.phone || 'No phone'}</span>
                      </label>
                    ))}
                  </div>
                  {!siteMode && employeeRows.length < employeeTotal && (
                    <div className="flex items-center justify-between text-sm text-slate-500">
                      <span>Showing {employeeRows.length} of {employeeTotal}</span>
                      {empLimit < 500 ? (
                        <Button type="button" variant="outline" size="sm" onClick={() => setEmpLimit((n) => Math.min(n + EMPLOYEE_PAGE * 2, 500))}>Load more</Button>
                      ) : <span>Narrow the search or use “Select all matching”.</span>}
                    </div>
                  )}
                  {!selectAllMatching && selectedEmployeeCount > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(selectedEmployees).slice(0, 30).map(([id, label]) => (
                        <span key={id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                          {label}
                          <button type="button" aria-label={`Remove ${label}`} onClick={() => toggleEmployee({ id }, false)}><X className="w-3 h-3" /></button>
                        </span>
                      ))}
                      {selectedEmployeeCount > 30 && <span className="text-xs text-slate-500">+{selectedEmployeeCount - 30} more</span>}
                    </div>
                  )}
                </TabsContent>

                {!isZoneScoped && (
                  <TabsContent value="clients" className="space-y-3 pt-2">
                    <div className="flex items-center gap-3">
                      <div className="relative flex-1">
                        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                        <Input value={clientSearch} onChange={(e) => setClientSearch(e.target.value)} className="pl-9" placeholder="Search active clients" />
                      </div>
                      <Button type="button" variant="ghost" size="sm" onClick={() => setSelectedClients({})} disabled={!selectedClientCount}>Clear</Button>
                    </div>
                    <div className="max-h-[360px] overflow-y-auto rounded-md border border-slate-200 divide-y">
                      {clientsQuery.isLoading ? (
                        <div className="flex justify-center py-8"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
                      ) : clientRows.length === 0 ? (
                        <p className="py-8 text-center text-sm text-slate-500">No active clients match.</p>
                      ) : clientRows.map((c) => (
                        <label key={c.id} className="flex items-center gap-3 px-3 py-2 hover:bg-slate-50 cursor-pointer">
                          <Checkbox checked={Boolean(selectedClients[c.id])} onCheckedChange={(v) => toggleClient(c, Boolean(v))} />
                          <div className="min-w-0 flex-1">
                            <p className="text-sm font-medium text-slate-900 truncate">{c.client_name}</p>
                            <p className="text-xs text-slate-500 truncate">{c.contact_person || 'No contact person'}</p>
                          </div>
                          <span className={`text-xs font-mono ${c.phone_1 ? 'text-slate-600' : 'text-red-600'}`}>{c.phone_1 || 'No phone'}</span>
                        </label>
                      ))}
                    </div>
                    {clientsQuery.data?.total > clientRows.length && <p className="text-xs text-slate-500">Showing the first {clientRows.length} of {clientsQuery.data.total}; search to find others.</p>}
                  </TabsContent>
                )}

                {!isZoneScoped && (
                  <TabsContent value="manual" className="space-y-2 pt-2">
                    <Label htmlFor="sms-manual">Phone numbers, one per line</Label>
                    <Textarea id="sms-manual" rows={8} value={manualText} onChange={(e) => setManualText(e.target.value)} placeholder={'0712 345 678\n+255754000001'} className="font-mono" />
                    <p className="text-xs text-slate-500">
                      {manual.valid.length} valid
                      {manual.invalid.length > 0 && <span className="text-red-600"> · {manual.invalid.length} invalid ({manual.invalid.slice(0, 5).join(', ')}{manual.invalid.length > 5 ? '…' : ''})</span>}
                      {manual.duplicates > 0 && <span> · {manual.duplicates} repeated</span>}
                      . Tanzanian mobile numbers only (07…, 06…, +255…).
                    </p>
                  </TabsContent>
                )}
              </Tabs>
            </CardContent>
          </Card>

          {/* ---------------- 2. message */}
          <Card>
            <CardHeader className="pb-3"><CardTitle className="text-base">2. Message</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="sms-name">Campaign name (optional)</Label>
                <Input id="sms-name" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="e.g. Night shift reminder" />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm text-slate-600">Insert:</span>
                {PLACEHOLDERS.map((p) => (
                  <Button key={p} type="button" variant="outline" size="sm" onClick={() => insert(p)}>{PLACEHOLDER_LABELS[p]}</Button>
                ))}
              </div>
              <Textarea
                ref={textareaRef}
                rows={6}
                maxLength={2000}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder="Habari {first_name}, ..."
                data-testid="sms-message"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className={seg.segments > limits.max_segments ? 'text-red-600 font-medium' : 'text-slate-600'}>
                  {trimmed.length} characters · {seg.segments} SMS part{seg.segments === 1 ? '' : 's'}
                  {seg.segments > 0 && ` · ${seg.remaining} left in this part`}
                  {seg.isUnicode ? ' · Unicode' : ''}
                </span>
                {usesPlaceholders && <span className="text-xs text-slate-500">Placeholders change the length per person; the review shows the real count.</span>}
              </div>
              {seg.isUnicode && (
                <div className="flex items-start gap-2 rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-900">
                  <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                  <span>
                    {unicodeChars.slice(0, 8).join(' ')} {unicodeChars.length === 1 ? 'is' : 'are'} not in the standard SMS alphabet, so each part holds 70 characters instead of 160 and costs more. Replace {unicodeChars.length === 1 ? 'it' : 'them'} to save credit.
                  </span>
                </div>
              )}
            </CardContent>
          </Card>

          {/* ---------------- 3. when */}
          <Card>
            <CardHeader className="pb-3"><CardTitle className="text-base">3. When</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <div className="flex gap-4" role="radiogroup" aria-label="When to send">
                {[['now', 'Send now'], ['later', 'Schedule']].map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2 text-sm text-slate-800 cursor-pointer">
                    <input type="radio" name="sms-when" value={value} checked={when === value} onChange={() => setWhen(value)} className="accent-slate-900" />
                    {label}
                  </label>
                ))}
              </div>
              {when === 'later' && (
                <div className="space-y-1">
                  <Input type="datetime-local" value={scheduleAt} min={minScheduleInput()} onChange={(e) => setScheduleAt(e.target.value)} className="w-[240px]" />
                  <p className="text-xs text-slate-500">Time zone: {describeTimeZone()}</p>
                  {scheduleAt && scheduleError && <p className="text-xs text-red-600">{scheduleError}</p>}
                  <p className="text-xs text-slate-500">Scheduled messages are sent by the server's scheduler; you can cancel until sending starts.</p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* ---------------- 4. review */}
        <div className="space-y-4 xl:sticky xl:top-4 self-start">
          <Card>
            <CardHeader className="pb-3 flex flex-row items-center justify-between space-y-0">
              <CardTitle className="text-base">4. Review</CardTitle>
              {previewReady && previewQuery.isFetching && <Loader2 className="w-4 h-4 animate-spin text-slate-400" />}
            </CardHeader>
            <CardContent className="space-y-4">
              {!previewReady ? (
                <p className="text-sm text-slate-500">Choose recipients and write a message to see who will receive it.</p>
              ) : previewQuery.isError ? (
                <p className="text-sm text-red-600">{formatApiError(previewQuery.error, 'Could not check the recipients')}</p>
              ) : !review ? (
                <div className="flex justify-center py-6"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
              ) : (
                <>
                  <div className="grid grid-cols-2 gap-2">
                    <Count label="Will receive" value={review.valid_count} tone="text-emerald-700" />
                    <Count label="SMS parts (total)" value={review.total_segments} />
                    <Count label="Invalid number" value={review.invalid_count} tone={review.invalid_count ? 'text-red-700' : undefined} />
                    <Count label="No phone" value={review.no_phone_count} tone={review.no_phone_count ? 'text-red-700' : undefined} />
                    <Count label="Duplicates removed" value={review.duplicate_count} />
                    <Count label="Not found / inactive" value={review.not_found_count} />
                    {(isZoneScoped || review.out_of_zone_count > 0) && <Count label="Outside your zones" value={review.out_of_zone_count} tone={review.out_of_zone_count ? 'text-amber-700' : undefined} />}
                    <Count label="Longest message" value={`${review.max_segments} part${review.max_segments === 1 ? '' : 's'}`} tone={review.max_segments > limits.max_segments ? 'text-red-700' : undefined} />
                  </div>
                  {review.is_unicode && <p className="text-xs text-amber-700">Some messages use Unicode (70 characters per part).</p>}

                  {review.issues?.length > 0 && (
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-medium text-slate-800">Left out ({review.issues.length}{review.issues_truncated ? '+' : ''})</p>
                        <Button type="button" variant="outline" size="sm" onClick={downloadIssues}><Download className="w-4 h-4 mr-1" />CSV</Button>
                      </div>
                      {Object.entries(issuesByReason).map(([reason, list]) => (
                        <details key={reason} className="rounded-md border border-slate-200 px-3 py-2 text-sm">
                          <summary className="cursor-pointer text-slate-700">{ISSUE_LABELS[reason] || reason}: {list.length}</summary>
                          <ul className="mt-2 space-y-1 text-xs text-slate-600 max-h-40 overflow-y-auto">
                            {list.slice(0, 50).map((i, n) => (
                              <li key={`${reason}-${n}`}>
                                {i.name || (i.recipient_type === 'manual' ? 'Manual number' : `Unknown ${i.recipient_type}`)}
                                {i.phone && <span className="font-mono"> · {i.phone}</span>}
                                {i.duplicate_of && <span> · same number as {i.duplicate_of}</span>}
                              </li>
                            ))}
                            {list.length > 50 && <li>…and {list.length - 50} more (download the CSV)</li>}
                          </ul>
                        </details>
                      ))}
                    </div>
                  )}

                  {review.samples?.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-sm font-medium text-slate-800">First {review.samples.length} message{review.samples.length === 1 ? '' : 's'}</p>
                      {review.samples.map((s, n) => (
                        <div key={n} className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                          <p className="text-xs text-slate-500 mb-1">{s.name || 'Manual number'} · {s.recipient_type}</p>
                          <p className="text-sm text-slate-800 whitespace-pre-wrap break-words">{s.text}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}

              {blockers.length > 0 && (
                <ul className="text-xs text-red-600 space-y-0.5">{blockers.map((b) => <li key={b}>• {b}</li>)}</ul>
              )}
              <LoadingButton
                className="w-full bg-[#0F172A] hover:bg-slate-800"
                loading={createMutation.isPending}
                disabled={!canSend || settings.isLoading || settings.isError || settings.data?.enabled === false}
                onClick={() => setConfirmOpen(true)}
                data-testid="sms-review-send"
              >
                <Send className="w-4 h-4 mr-2" />{when === 'later' ? 'Schedule…' : 'Send…'}
              </LoadingButton>
              {previewReady && !reviewCurrent && !previewQuery.isError && <p className="text-xs text-slate-500 text-center">Updating review…</p>}
            </CardContent>
          </Card>
        </div>
      </div>

      <AlertDialog open={confirmOpen} onOpenChange={(open) => !createMutation.isPending && setConfirmOpen(open)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className="flex items-center gap-2"><Users className="w-5 h-5" />
              {when === 'later' ? 'Schedule' : 'Send'} SMS to {review?.valid_count ?? 0} recipient{review?.valid_count === 1 ? '' : 's'}?
            </AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-2 text-sm text-slate-600">
                <p>
                  {when === 'later' ? `It will be sent on ${formatDateTime(scheduledIso)} (${describeTimeZone()}).` : 'It will be sent now.'}
                  {' '}About {review?.total_segments ?? 0} SMS part(s) in total.
                </p>
                {(review?.invalid_count || review?.no_phone_count || review?.duplicate_count || review?.out_of_zone_count || review?.not_found_count) ? (
                  <p>{(review.invalid_count || 0) + (review.no_phone_count || 0) + (review.duplicate_count || 0) + (review.out_of_zone_count || 0) + (review.not_found_count || 0)} selected recipient(s) are left out (see the review).</p>
                ) : null}
                {(settings.data?.dry_run || review?.dry_run) && <p className="font-semibold text-amber-700">TEST MODE: nothing will be sent.</p>}
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={createMutation.isPending}>Back</AlertDialogCancel>
            <LoadingButton
              className="bg-[#0F172A] hover:bg-slate-800"
              loading={createMutation.isPending}
              onClick={() => createMutation.mutate()}
              data-testid="sms-confirm-send"
            >
              {when === 'later' ? 'Schedule' : `Send to ${review?.valid_count ?? 0}`}
            </LoadingButton>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
};

export default SmsCompose;
