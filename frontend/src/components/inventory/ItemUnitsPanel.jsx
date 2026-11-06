import { useState } from 'react';
import { Link } from 'react-router-dom';
import LabelPrintControls from './LabelPrintControls';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Card, CardContent } from '../ui/card';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Badge } from '../ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../ui/table';
import { Loader2, Plus, X, Copy, TrendingDown, RefreshCw, Eye, Undo2, AlertTriangle } from 'lucide-react';
import { toast } from 'sonner';
import { formatApiError } from '@/utils/errors';
import assetUnitService from '@/services/assetUnitService';
import storesService from '@/services/storesService';
import regionService from '@/services/regionService';
import { localDate } from '@/utils/localDate';

const STATUSES = ['in_store', 'issued', 'damaged', 'lost', 'absconded', 'written_off'];
const STATUS_STYLE = {
  in_store: 'bg-emerald-100 text-emerald-700',
  issued: 'bg-blue-100 text-blue-700',
  damaged: 'bg-amber-100 text-amber-700',
  lost: 'bg-red-100 text-red-700',
  absconded: 'bg-red-100 text-red-700',
  written_off: 'bg-slate-200 text-slate-600',
};
const label = (s) => s.replace('_', ' ');
const today = () => localDate();   // the user's local date, not UTC (KI-19)
const RETURN_OPTIONS = [
  { value: 'good', label: 'Good: back in store' },
  { value: 'fair', label: 'Fair: back in store' },
  { value: 'poor', label: 'Poor: damaged' },
  { value: 'damaged', label: 'Damaged' },
  { value: 'lost', label: 'Lost' },
];
const PAGE_SIZE = 25;
const MIN_REASON = 10;

const Modal = ({ title, children, onClose }) => (
  <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
    <div className="bg-white rounded-xl shadow-xl w-full max-w-lg mx-4 max-h-[90vh] overflow-y-auto">
      <div className="flex items-center justify-between px-6 py-4 border-b">
        <h3 className="font-semibold text-slate-900">{title}</h3>
        <button onClick={onClose} aria-label="Close"><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
      </div>
      <div className="p-6">{children}</div>
    </div>
  </div>
);

const Field = ({ label: text, error, children }) => (
  <div>
    <label className="text-sm font-medium text-slate-700 block mb-1">{text}</label>
    {children}
    {error && <p className="text-xs text-red-600 mt-1">{error}</p>}
  </div>
);

const StatusBadge = ({ status }) => <Badge className={`capitalize ${STATUS_STYLE[status] || 'bg-slate-100 text-slate-700'}`}>{label(status)}</Badge>;

/**
 * Units tab of an individually tracked inventory item: stock per store/status (from /asset-units/summary),
 * the unit list, and (admin/director/hr only) register / write off / replace.
 * Zone managers get a read-only view scoped by the backend to their zones.
 */
const ItemUnitsPanel = ({ item, canWrite }) => {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('all');
  const [search, setSearch] = useState('');
  const [modal, setModal] = useState(null);     // 'register' | 'writeoff' | 'replace' | 'details' | 'codes' | 'return' | 'abscond'
  const [target, setTarget] = useState(null);   // unit for writeoff/replace/details
  const [codes, setCodes] = useState([]);
  const [batchLabels, setBatchLabels] = useState([]);
  const [form, setForm] = useState({});
  const [errors, setErrors] = useState({});

  const summaryQuery = useQuery({
    queryKey: ['asset-units', 'summary', item.id],
    queryFn: () => assetUnitService.summary({ item_id: item.id }),
  });
  const listQuery = useQuery({
    queryKey: ['asset-units', 'list', { item_id: item.id, page, status, search }],
    queryFn: () => assetUnitService.list({
      item_id: item.id, page, page_size: PAGE_SIZE,
      status_filter: status !== 'all' ? status : undefined,
      search: search.trim() || undefined,
    }),
    placeholderData: (prev) => prev,
  });
  const storesQuery = useQuery({ queryKey: ['stores'], queryFn: () => storesService.list({ status_filter: 'active' }), enabled: canWrite });
  const regionsQuery = useQuery({ queryKey: ['regions', 'all'], queryFn: () => regionService.getAll(), enabled: canWrite && modal === 'register' });
  const detailQuery = useQuery({
    queryKey: ['asset-unit', target?.id],
    queryFn: () => assetUnitService.get(target.id),
    enabled: modal === 'details' && !!target,
  });

  const summary = summaryQuery.data;
  const units = listQuery.data?.asset_units || [];
  const totalPages = listQuery.data?.total_pages || 1;
  const stores = storesQuery.data || [];
  const codedRegions = (regionsQuery.data || []).filter(r => r.region_code);

  const byStore = {};
  (summary?.rows || []).forEach(r => {
    byStore[r.store_id] = byStore[r.store_id] || { name: r.store_name, code: r.region_code, counts: {} };
    byStore[r.store_id].counts[r.status] = r.count;
  });

  const refresh = () => {
    ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
    queryClient.invalidateQueries({ queryKey: ['asset-unit'] });
    queryClient.invalidateQueries({ queryKey: ['inventory'] });
  };
  const onError = (err) => toast.error(formatApiError(err, 'Request failed'));
  const close = () => { setModal(null); setTarget(null); setErrors({}); };
  const set = (k, v) => { setForm(f => ({ ...f, [k]: v })); setErrors(e => ({ ...e, [k]: undefined })); };

  const registerMutation = useMutation({
    mutationFn: assetUnitService.register,
    onSuccess: (result) => { refresh(); setCodes(result.codes); setBatchLabels(result.units); setModal('codes'); },
    onError,
  });
  const writeOffMutation = useMutation({
    mutationFn: ({ id, reason }) => assetUnitService.writeOff(id, { reason }),
    onSuccess: () => { refresh(); toast.success('Unit written off'); close(); },
    onError,
  });
  const returnMutation = useMutation({
    mutationFn: assetUnitService.return,
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['employee'] });
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      refresh();
      toast.success(target?.status === 'issued' ? 'Unit returned' : 'Unit recovered');
      close();
    },
    onError,
  });
  const abscondMutation = useMutation({
    mutationFn: assetUnitService.abscond,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['employee'] });
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      refresh();
      toast.success('Unit marked absconded');
      close();
    },
    onError,
  });
  const replaceMutation = useMutation({
    mutationFn: ({ id, data }) => assetUnitService.replace(id, data),
    onSuccess: (unit) => { refresh(); setCodes([unit.unit_code]); setBatchLabels([unit]); toast.success(`Replacement registered as ${unit.unit_code}`); setModal('codes'); },
    onError,
  });

  const openRegister = () => {
    setErrors({});
    setForm({ store_id: '', quantity: '1', series_region_code: '', condition: 'good', size: '', unit_cost: '', purchase_date: '', serials: '', notes: '' });
    setModal('register');
  };
  const openWriteOff = (unit) => { setErrors({}); setForm({ reason: '' }); setTarget(unit); setModal('writeoff'); };
  const openReturn = (unit) => {
    setErrors({});
    setForm({ condition: 'good', store_id: '', return_date: today(), notes: '' });
    setTarget(unit);
    setModal('return');
  };
  const openAbscond = (unit) => { setErrors({}); setForm({ absconded_date: today(), notes: '' }); setTarget(unit); setModal('abscond'); };
  const openReplace = (unit) => {
    setErrors({});
    setForm({ store_id: unit.store_id, condition: 'good', size: unit.size || '', manufacturer_serial: '', notes: '' });
    setTarget(unit);
    setModal('replace');
  };

  const chosenStore = stores.find(s => s.id === form.store_id);
  const needsSeries = !!chosenStore && !chosenStore.region_id;

  const submitRegister = () => {
    const e = {};
    const qty = Number(form.quantity);
    if (!form.store_id) e.store_id = 'Choose a store';
    if (!Number.isInteger(qty) || qty < 1 || qty > 500) e.quantity = 'Whole number from 1 to 500';
    if (needsSeries && !form.series_region_code) e.series_region_code = 'Choose the series region';
    if (chosenStore?.region_id && !chosenStore.region_code) e.store_id = `${chosenStore.region_name} has no region code yet. Set one on the Regions page first.`;
    if (form.unit_cost && (isNaN(Number(form.unit_cost)) || Number(form.unit_cost) < 0)) e.unit_cost = 'Must be a number';
    const serials = form.serials.split('\n').map(s => s.trim());
    const anySerial = serials.some(Boolean);
    const filled = serials.filter(Boolean);
    if (anySerial && filled.length !== qty) e.serials = `Enter exactly ${qty} serial number(s), one per line, or leave empty`;
    if (Object.keys(e).length) { setErrors(e); return; }
    registerMutation.mutate({
      item_id: item.id,
      store_id: form.store_id,
      quantity: qty,
      series_region_code: needsSeries ? form.series_region_code : undefined,
      condition: form.condition,
      size: form.size.trim() || undefined,
      unit_cost: form.unit_cost ? Number(form.unit_cost) : undefined,
      purchase_date: form.purchase_date || undefined,
      manufacturer_serials: anySerial ? filled : undefined,
      notes: form.notes.trim() || undefined,
    });
  };

  const submitWriteOff = () => {
    if ((form.reason || '').trim().length < MIN_REASON) { setErrors({ reason: `Give a reason of at least ${MIN_REASON} characters` }); return; }
    writeOffMutation.mutate({ id: target.id, reason: form.reason.trim() });
  };

  const submitReturn = () => {
    const e = {};
    if (!form.return_date) e.return_date = 'Required';
    else if (form.return_date > today()) e.return_date = 'Cannot be in the future';
    else if (target.issue_date && form.return_date < target.issue_date) e.return_date = `Cannot be before the issue date (${target.issue_date})`;
    if (Object.keys(e).length) { setErrors(e); return; }
    returnMutation.mutate({
      returns: [{ unit_id: target.id, condition: form.condition, notes: form.notes.trim() || undefined }],
      return_date: form.return_date,
      receiving_store_id: form.condition === 'lost' ? undefined : (form.store_id || undefined),
    });
  };

  const submitAbscond = () => {
    const e = {};
    if (!form.absconded_date) e.absconded_date = 'Required';
    else if (form.absconded_date > today()) e.absconded_date = 'Cannot be in the future';
    else if (target.issue_date && form.absconded_date < target.issue_date) e.absconded_date = `Cannot be before the issue date (${target.issue_date})`;
    if (!(form.notes || '').trim()) e.notes = 'Describe what happened';
    if (Object.keys(e).length) { setErrors(e); return; }
    abscondMutation.mutate({ unit_codes: [target.unit_code], absconded_date: form.absconded_date, notes: form.notes.trim() });
  };

  const submitReplace = () => {
    replaceMutation.mutate({
      id: target.id,
      data: {
        store_id: form.store_id || undefined,
        condition: form.condition,
        size: form.size.trim() || undefined,
        manufacturer_serial: form.manufacturer_serial.trim() || undefined,
        notes: form.notes.trim() || undefined,
      },
    });
  };

  const copyCodes = async () => {
    try { await navigator.clipboard.writeText(codes.join('\n')); toast.success('Codes copied'); }
    catch { toast.error('Could not copy; select the codes manually'); }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <p className="text-sm text-slate-500">
          Units of this item are tracked one by one (code <span className="font-mono">{item.short_code}-REGION-0001</span>).
          Issue them to a guard from the guard's Assets tab; the numbers below come from the units' statuses.
        </p>
        {canWrite && (
          <Button size="sm" onClick={openRegister} className="bg-emerald-600 hover:bg-emerald-700"><Plus className="w-4 h-4 mr-1" /> Register units</Button>
        )}
      </div>

      {/* Derived totals: registered always equals the sum of the status counts */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3" data-testid="unit-tiles">
        {[
          { label: 'Registered', value: item.registered_count ?? 0, color: 'text-slate-900' },
          { label: 'In store', value: item.unit_counts?.in_store ?? 0, color: 'text-emerald-700' },
          { label: 'Issued', value: item.unit_counts?.issued ?? 0, color: 'text-blue-700' },
          { label: 'Damaged', value: item.unit_counts?.damaged ?? 0, color: 'text-amber-700' },
          { label: 'Lost', value: item.unit_counts?.lost ?? 0, color: 'text-red-600' },
          { label: 'Absconded', value: item.unit_counts?.absconded ?? 0, color: 'text-red-600' },
          { label: 'Written off', value: item.unit_counts?.written_off ?? 0, color: 'text-slate-600' },
          { label: 'Value on hand', value: `TZS ${(item.total_value ?? 0).toLocaleString()}`, color: 'text-slate-900' },
        ].map(({ label: text, value, color }) => (
          <Card key={text}><CardContent className="p-3">
            <p className="text-[11px] text-slate-500 uppercase tracking-wide">{text}</p>
            <p className={`text-lg font-bold mt-0.5 ${color}`}>{value}</p>
          </CardContent></Card>
        ))}
      </div>
      <p className="text-xs text-slate-500 -mt-3">Value on hand covers in store, issued and damaged units. Lost and absconded units are shown separately until they are recovered or written off.</p>

      {/* Stock per store */}
      <Card>
        <CardContent className="p-0">
          {summaryQuery.isLoading ? (
            <div className="flex justify-center py-8"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
          ) : summaryQuery.isError ? (
            <p className="py-8 text-center text-red-600 text-sm">{formatApiError(summaryQuery.error, 'Failed to load unit summary')}</p>
          ) : Object.keys(byStore).length === 0 ? (
            <p className="py-8 text-center text-slate-500 text-sm">No units registered yet</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Store</TableHead>
                  {STATUSES.map(s => <TableHead key={s} className="text-right capitalize">{label(s)}</TableHead>)}
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(byStore).map(([id, s]) => (
                  <TableRow key={id}>
                    <TableCell className="font-medium">{s.name}{s.code && <span className="ml-2 font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded">{s.code}</span>}</TableCell>
                    {STATUSES.map(st => <TableCell key={st} className="text-right">{s.counts[st] || 0}</TableCell>)}
                  </TableRow>
                ))}
                <TableRow className="bg-slate-50 font-semibold">
                  <TableCell>Total ({summary.total})</TableCell>
                  {STATUSES.map(st => <TableCell key={st} className="text-right">{summary.totals_by_status?.[st] || 0}</TableCell>)}
                </TableRow>
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Link className="text-blue-700 underline" to={`/asset-labels?item_id=${item.id}`}>Print / reprint item labels</Link>
      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3">
        <Input value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} placeholder="Search code or manufacturer serial..." className="sm:max-w-xs" />
        <Select value={status} onValueChange={v => { setStatus(v); setPage(1); }}>
          <SelectTrigger className="w-full sm:w-[180px]"><SelectValue placeholder="All statuses" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            {STATUSES.map(s => <SelectItem key={s} value={s} className="capitalize">{label(s)}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>

      {/* Units */}
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Code</TableHead>
              <TableHead>Gen</TableHead>
              <TableHead>Store</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Held by</TableHead>
              <TableHead>Condition</TableHead>
              <TableHead>Size</TableHead>
              <TableHead>Mfr serial</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {listQuery.isLoading ? (
              <TableRow><TableCell colSpan={9} className="text-center py-8"><Loader2 className="w-5 h-5 animate-spin inline text-slate-400" /></TableCell></TableRow>
            ) : listQuery.isError ? (
              <TableRow><TableCell colSpan={9} className="text-center py-8 text-red-600">{formatApiError(listQuery.error, 'Failed to load units')}</TableCell></TableRow>
            ) : units.length === 0 ? (
              <TableRow><TableCell colSpan={9} className="text-center py-8 text-slate-500">No units found</TableCell></TableRow>
            ) : units.map(u => (
              <TableRow key={u.id}>
                <TableCell className="font-mono font-medium"><Link className="text-blue-700 underline" to={`/asset-units/${u.id}`}>{u.unit_code}</Link></TableCell>
                <TableCell className="text-slate-600">{u.generation}</TableCell>
                <TableCell className="text-slate-600">{u.store_name}</TableCell>
                <TableCell><StatusBadge status={u.status} /></TableCell>
                <TableCell className="text-slate-600">
                  {u.holder_name ? <>{u.holder_name}{u.issue_date && <span className="block text-xs text-slate-400">since {u.issue_date}</span>}</> : '—'}
                </TableCell>
                <TableCell className="capitalize text-slate-600">{u.condition}</TableCell>
                <TableCell className="text-slate-600">{u.size || '—'}</TableCell>
                <TableCell className="text-slate-600">{u.manufacturer_serial || '—'}</TableCell>
                <TableCell className="text-right whitespace-nowrap">
                  <Button variant="ghost" size="sm" onClick={() => { setTarget(u); setModal('details'); }}><Eye className="w-4 h-4 mr-1" /> History</Button>
                  {canWrite && u.status === 'issued' && (
                    <>
                      <Button variant="ghost" size="sm" onClick={() => openReturn(u)}><Undo2 className="w-4 h-4 mr-1" /> Return</Button>
                      <Button variant="ghost" size="sm" className="text-red-600" onClick={() => openAbscond(u)}><AlertTriangle className="w-4 h-4 mr-1" /> Absconded</Button>
                    </>
                  )}
                  {canWrite && (u.status === 'lost' || u.status === 'absconded') && (
                    <Button variant="ghost" size="sm" onClick={() => openReturn(u)}><Undo2 className="w-4 h-4 mr-1" /> Recover</Button>
                  )}
                  {canWrite && ['in_store', 'damaged', 'lost', 'absconded'].includes(u.status) && (
                    <Button variant="ghost" size="sm" className="text-red-600" onClick={() => openWriteOff(u)}><TrendingDown className="w-4 h-4 mr-1" /> Write off</Button>
                  )}
                  {canWrite && u.status === 'written_off' && (
                    <Button variant="ghost" size="sm" onClick={() => openReplace(u)}><RefreshCw className="w-4 h-4 mr-1" /> Replace</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
      {totalPages > 1 && (
        <div className="flex items-center justify-end gap-3 text-sm text-slate-600">
          <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</Button>
          <span>Page {page} of {totalPages}</span>
          <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(p => p + 1)}>Next</Button>
        </div>
      )}

      {/* Register */}
      {modal === 'register' && (
        <Modal title="Register units" onClose={close}>
          <div className="space-y-3">
            <Field label="Receiving store *" error={errors.store_id}>
              <Select value={form.store_id} onValueChange={v => set('store_id', v)}>
                <SelectTrigger className={errors.store_id ? 'border-red-500' : ''}><SelectValue placeholder={storesQuery.isLoading ? 'Loading...' : 'Select store'} /></SelectTrigger>
                <SelectContent>
                  {stores.map(s => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.store_name}{s.region_id ? (s.region_code ? ` (${s.region_code})` : ' (region has no code)') : ' (central)'}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            {needsSeries && (
              <Field label="Series region *" error={errors.series_region_code}>
                <Select value={form.series_region_code} onValueChange={v => set('series_region_code', v)}>
                  <SelectTrigger className={errors.series_region_code ? 'border-red-500' : ''}><SelectValue placeholder="Choose the region code for these units" /></SelectTrigger>
                  <SelectContent>
                    {codedRegions.map(r => <SelectItem key={r.id} value={r.region_code}>{r.region_name} ({r.region_code})</SelectItem>)}
                  </SelectContent>
                </Select>
                <p className="text-xs text-slate-500 mt-1">The central store has no region, so pick which region's series these codes belong to.</p>
              </Field>
            )}
            <div className="grid grid-cols-2 gap-3">
              <Field label="Quantity *" error={errors.quantity}>
                <Input type="number" min="1" max="500" value={form.quantity} onChange={e => set('quantity', e.target.value)} className={errors.quantity ? 'border-red-500' : ''} />
              </Field>
              <Field label="Condition">
                <Select value={form.condition} onValueChange={v => set('condition', v)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="good">Good</SelectItem>
                    <SelectItem value="fair">Fair</SelectItem>
                    <SelectItem value="poor">Poor</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Size"><Input value={form.size} onChange={e => set('size', e.target.value)} placeholder="Optional" /></Field>
              <Field label="Unit cost (TZS)" error={errors.unit_cost}><Input type="number" min="0" value={form.unit_cost} onChange={e => set('unit_cost', e.target.value)} /></Field>
            </div>
            <Field label="Purchase date"><Input type="date" max={today()} value={form.purchase_date} onChange={e => set('purchase_date', e.target.value)} /></Field>
            <Field label="Manufacturer serials (one per line, optional)" error={errors.serials}>
              <textarea
                rows={3}
                value={form.serials}
                onChange={e => set('serials', e.target.value)}
                className={`w-full rounded-md border px-3 py-2 text-sm font-mono ${errors.serials ? 'border-red-500' : 'border-slate-200'}`}
              />
            </Field>
            <Field label="Notes"><Input value={form.notes} onChange={e => set('notes', e.target.value)} placeholder="Optional" /></Field>
            <div className="flex gap-2 pt-2">
              <Button onClick={submitRegister} disabled={registerMutation.isPending} className="bg-emerald-600 hover:bg-emerald-700">
                {registerMutation.isPending && <Loader2 className="w-4 h-4 animate-spin mr-2" />} Register
              </Button>
              <Button variant="outline" onClick={close}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Result: the new codes */}
      {modal === 'codes' && (
        <Modal title={codes.length === 1 ? 'Unit registered' : `${codes.length} units registered`} onClose={close}>
          <p className="text-sm text-slate-600 mb-3">Print labels for this newly registered batch or copy the codes.</p>
          <div className="max-h-64 overflow-y-auto rounded-md border bg-slate-50 p-3 font-mono text-sm leading-6" data-testid="registered-codes">
            {codes.map(c => <div key={c}>{c}</div>)}
          </div>
          <LabelPrintControls labels={batchLabels} />
          <div className="flex gap-2 pt-4">
            <Button variant="outline" onClick={copyCodes}><Copy className="w-4 h-4 mr-2" /> Copy codes</Button>
            <Button onClick={close} className="bg-[#0F172A] hover:bg-slate-800">Done</Button>
          </div>
        </Modal>
      )}

      {/* Write off */}
      {modal === 'writeoff' && target && (
        <Modal title={`Write off ${target.unit_code}`} onClose={close}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600">This unit leaves stock for good. A written-off code can later be reused by a replacement unit.</p>
            <Field label={`Reason * (at least ${MIN_REASON} characters)`} error={errors.reason}>
              <Input value={form.reason} onChange={e => set('reason', e.target.value)} className={errors.reason ? 'border-red-500' : ''} placeholder="What happened to it?" />
            </Field>
            <div className="flex gap-2 pt-2">
              <Button variant="destructive" onClick={submitWriteOff} disabled={writeOffMutation.isPending}>
                {writeOffMutation.isPending && <Loader2 className="w-4 h-4 animate-spin mr-2" />} Write off
              </Button>
              <Button variant="outline" onClick={close}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Replace */}
      {modal === 'replace' && target && (
        <Modal title={`Replace ${target.unit_code}`} onClose={close}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600">Registers a new physical unit that reuses the exact code <span className="font-mono">{target.unit_code}</span> (generation {target.generation + 1}).</p>
            <Field label="Store">
              <Select value={form.store_id} onValueChange={v => set('store_id', v)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{stores.map(s => <SelectItem key={s.id} value={s.id}>{s.store_name}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Condition">
                <Select value={form.condition} onValueChange={v => set('condition', v)}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="good">Good</SelectItem>
                    <SelectItem value="fair">Fair</SelectItem>
                    <SelectItem value="poor">Poor</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Size"><Input value={form.size} onChange={e => set('size', e.target.value)} /></Field>
            </div>
            <Field label="Manufacturer serial"><Input value={form.manufacturer_serial} onChange={e => set('manufacturer_serial', e.target.value)} placeholder="Optional" /></Field>
            <Field label="Notes"><Input value={form.notes} onChange={e => set('notes', e.target.value)} placeholder="Optional" /></Field>
            <div className="flex gap-2 pt-2">
              <Button onClick={submitReplace} disabled={replaceMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                {replaceMutation.isPending && <Loader2 className="w-4 h-4 animate-spin mr-2" />} Register replacement
              </Button>
              <Button variant="outline" onClick={close}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Return / recover */}
      {modal === 'return' && target && (
        <Modal title={`${target.status === 'issued' ? 'Return' : 'Recover'} ${target.unit_code}`} onClose={close}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600">
              {target.status === 'issued'
                ? `Held by ${target.holder_name || 'the holder'}${target.issue_date ? ` since ${target.issue_date}` : ''}.`
                : `This unit is ${label(target.status)}. Recording it as found puts it back in a store.`}
            </p>
            <Field label="Condition *">
              <select
                value={form.condition}
                onChange={e => set('condition', e.target.value)}
                className="w-full border rounded-md px-3 py-2 text-sm bg-white border-slate-200"
              >
                {RETURN_OPTIONS.filter(o => target.status === 'issued' || o.value !== 'lost').map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </Field>
            {form.condition !== 'lost' && (
              <Field label="Receiving store">
                <select
                  value={form.store_id}
                  onChange={e => set('store_id', e.target.value)}
                  className="w-full border rounded-md px-3 py-2 text-sm bg-white border-slate-200"
                >
                  <option value="">Holder's region store (default)</option>
                  {stores.map(s => <option key={s.id} value={s.id}>{s.store_name}</option>)}
                </select>
              </Field>
            )}
            <Field label="Date *" error={errors.return_date}>
              <Input type="date" max={today()} min={target.issue_date || undefined} value={form.return_date} onChange={e => set('return_date', e.target.value)} />
            </Field>
            <Field label="Notes"><Input value={form.notes} onChange={e => set('notes', e.target.value)} placeholder="Optional" /></Field>
            <div className="flex gap-2 pt-2">
              <Button onClick={submitReturn} disabled={returnMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                {returnMutation.isPending && <Loader2 className="w-4 h-4 animate-spin mr-2" />} {target.status === 'issued' ? 'Return unit' : 'Recover unit'}
              </Button>
              <Button variant="outline" onClick={close}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Mark absconded */}
      {modal === 'abscond' && target && (
        <Modal title={`Mark ${target.unit_code} absconded`} onClose={close}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600">The unit stays on record with {target.holder_name || 'its holder'} as holder until it is recovered or written off.</p>
            <Field label="Date *" error={errors.absconded_date}>
              <Input type="date" max={today()} min={target.issue_date || undefined} value={form.absconded_date} onChange={e => set('absconded_date', e.target.value)} />
            </Field>
            <Field label="Notes *" error={errors.notes}>
              <Input value={form.notes} onChange={e => set('notes', e.target.value)} className={errors.notes ? 'border-red-500' : ''} placeholder="Describe the incident" />
            </Field>
            <div className="flex gap-2 pt-2">
              <Button variant="destructive" onClick={submitAbscond} disabled={abscondMutation.isPending}>
                {abscondMutation.isPending && <Loader2 className="w-4 h-4 animate-spin mr-2" />} Mark absconded
              </Button>
              <Button variant="outline" onClick={close}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* History */}
      {modal === 'details' && target && (
        <Modal title={`History of ${target.unit_code} (generation ${target.generation})`} onClose={close}>
          {detailQuery.isLoading ? (
            <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>
          ) : detailQuery.isError ? (
            <p className="text-red-600 text-sm">{formatApiError(detailQuery.error, 'Failed to load history')}</p>
          ) : (
            <ol className="space-y-3">
              {(detailQuery.data?.events || []).map(ev => (
                <li key={ev.id} className="border-l-2 border-slate-200 pl-3">
                  <div className="flex items-center gap-2">
                    <span className="font-medium capitalize text-slate-900">{ev.event_type.replace(/_/g, ' ')}</span>
                    {ev.to_status && <StatusBadge status={ev.to_status} />}
                  </div>
                  <p className="text-xs text-slate-500">
                    {ev.event_date ? `${ev.event_date} · ` : ''}{new Date(ev.created_at).toLocaleString()}{ev.actor_name ? ` · ${ev.actor_name}` : ''}
                    {ev.condition ? ` · ${ev.condition}` : ''}{ev.cross_region ? ' · cross-region' : ''}
                  </p>
                  {ev.notes && <p className="text-sm text-slate-600 mt-0.5">{ev.notes}</p>}
                </li>
              ))}
            </ol>
          )}
        </Modal>
      )}
    </div>
  );
};

export default ItemUnitsPanel;
