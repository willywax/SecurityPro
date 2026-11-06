import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Badge } from '../components/ui/badge';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { Loader2, Plus, Pencil, X, Save, Store } from 'lucide-react';
import { toast } from 'sonner';
import { formatApiError } from '@/utils/errors';
import { useAuth } from '../context/AuthContext';
import storesService from '@/services/storesService';
import regionService from '@/services/regionService';

const CENTRAL = 'central';   // Select cannot hold an empty value; maps to region_id = null
const WRITE_ROLES = ['admin', 'director', 'hr'];

const emptyForm = { store_name: '', region: CENTRAL, location: '', address: '', phone: '', notes: '', status: 'active' };

const StoresPage = () => {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const canWrite = WRITE_ROLES.includes(user?.role);

  const [editing, setEditing] = useState(null);   // null | 'new' | store object
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState('');

  const storesQuery = useQuery({ queryKey: ['stores'], queryFn: () => storesService.list() });
  const regionsQuery = useQuery({ queryKey: ['regions', 'all'], queryFn: () => regionService.getAll(), enabled: canWrite });

  const stores = storesQuery.data || [];
  const regions = regionsQuery.data || [];
  const takenRegionIds = new Set(stores.filter(s => s.region_id && s.id !== editing?.id).map(s => s.region_id));
  const hasCentral = stores.some(s => !s.region_id && s.id !== editing?.id);

  const saveMutation = useMutation({
    mutationFn: (payload) => (editing === 'new' ? storesService.create(payload) : storesService.update(editing.id, payload)),
    onSuccess: () => {
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      toast.success(editing === 'new' ? 'Store created' : 'Store updated');
      setEditing(null);
    },
    onError: (err) => toast.error(formatApiError(err, 'Failed to save store')),
  });

  const openNew = () => {
    setError('');
    setForm({ ...emptyForm, region: hasCentral ? '' : CENTRAL });
    setEditing('new');
  };

  const openEdit = (store) => {
    setError('');
    setForm({
      store_name: store.store_name,
      region: store.region_id || CENTRAL,
      location: store.location || '',
      address: store.address || '',
      phone: store.phone || '',
      notes: store.notes || '',
      status: store.status,
    });
    setEditing(store);
  };

  const submit = () => {
    if (!form.store_name.trim()) { setError('Store name is required'); return; }
    if (!form.region) { setError('Choose a region (or Central store)'); return; }
    const payload = {
      store_name: form.store_name.trim(),
      region_id: form.region === CENTRAL ? null : form.region,
      location: form.location || null,
      address: form.address || null,
      phone: form.phone || null,
      notes: form.notes || null,
    };
    if (editing !== 'new') payload.status = form.status;
    saveMutation.mutate(payload);
  };

  const set = (key, value) => { setForm(f => ({ ...f, [key]: value })); setError(''); };

  if (storesQuery.isLoading) {
    return <div className="flex items-center justify-center py-20"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  }
  if (storesQuery.isError) {
    return <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(storesQuery.error, 'Failed to load stores')}</CardContent></Card>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Stores</h1>
          <p className="text-slate-500 text-sm mt-1">One store per region, plus an optional central store</p>
        </div>
        {canWrite && !editing && (
          <Button onClick={openNew} className="bg-[#0F172A] hover:bg-slate-800">
            <Plus className="w-4 h-4 mr-2" /> Add Store
          </Button>
        )}
      </div>

      {editing && canWrite && (
        <Card>
          <CardContent className="p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-slate-900">{editing === 'new' ? 'New store' : `Edit ${editing.store_name}`}</h2>
              <button onClick={() => setEditing(null)} aria-label="Close"><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Store Name *</label>
                <Input value={form.store_name} onChange={e => set('store_name', e.target.value)} placeholder="e.g. Arusha Store" />
              </div>
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Region *</label>
                <Select value={form.region} onValueChange={v => set('region', v)}>
                  <SelectTrigger><SelectValue placeholder="Select region" /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={CENTRAL} disabled={hasCentral}>Central store (no region){hasCentral ? ' — already exists' : ''}</SelectItem>
                    {regions.map(r => (
                      <SelectItem key={r.id} value={r.id} disabled={takenRegionIds.has(r.id)}>
                        {r.region_name}{r.region_code ? ` (${r.region_code})` : ' (no code yet)'}{takenRegionIds.has(r.id) ? ' — has a store' : ''}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {editing !== 'new' && editing.unit_count > 0 && (
                  <p className="text-xs text-slate-500 mt-1">This store holds units, so its region cannot change.</p>
                )}
              </div>
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Location</label>
                <Input value={form.location} onChange={e => set('location', e.target.value)} />
              </div>
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Phone</label>
                <Input value={form.phone} onChange={e => set('phone', e.target.value)} />
              </div>
              <div className="sm:col-span-2">
                <label className="text-sm font-medium text-slate-700 block mb-1">Address</label>
                <Input value={form.address} onChange={e => set('address', e.target.value)} />
              </div>
              <div className="sm:col-span-2">
                <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
                <Input value={form.notes} onChange={e => set('notes', e.target.value)} />
              </div>
              {editing !== 'new' && (
                <div>
                  <label className="text-sm font-medium text-slate-700 block mb-1">Status</label>
                  <Select value={form.status} onValueChange={v => set('status', v)}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="active">Active</SelectItem>
                      <SelectItem value="inactive">Inactive</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              )}
            </div>
            {error && <p className="text-sm text-red-600">{error}</p>}
            <div className="flex gap-2">
              <Button onClick={submit} disabled={saveMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                {saveMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Save className="w-4 h-4 mr-2" />} Save
              </Button>
              <Button variant="outline" onClick={() => setEditing(null)}>Cancel</Button>
            </div>
          </CardContent>
        </Card>
      )}

      <p className="text-sm text-slate-500">Owned units and value cover in store, issued and damaged. Lost and absconded are separate, excluded from owned totals. Registered includes every status, including written off. These figures cover individually tracked units.</p>
      {stores.length === 0 ? (
        <Card><CardContent className="py-12 text-center">
          <Store className="w-10 h-10 text-slate-300 mx-auto mb-3" />
          <p className="text-slate-500">No stores to show</p>
        </CardContent></Card>
      ) : (
        <Card>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Store</TableHead>
                <TableHead>Region</TableHead>
                <TableHead>Location</TableHead>
                <TableHead>Phone</TableHead>
                <TableHead className="text-right">Registered (all statuses)</TableHead>
                <TableHead className="text-right">Owned units</TableHead>
                <TableHead className="text-right">Issued units</TableHead>
                <TableHead className="text-right">Lost units</TableHead>
                <TableHead className="text-right">Absconded units</TableHead>
                <TableHead className="text-right">Owned value (TZS)</TableHead>
                <TableHead>Status</TableHead>
                {canWrite && <TableHead />}
              </TableRow>
            </TableHeader>
            <TableBody>
              {stores.map(s => (
                <TableRow key={s.id}>
                  <TableCell className="font-medium text-slate-900">{s.store_name}</TableCell>
                  <TableCell className="text-slate-600">
                    {s.region_id
                      ? <>{s.region_name}{s.region_code ? <span className="ml-2 font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded">{s.region_code}</span> : <span className="ml-2 text-xs text-amber-600">no code</span>}</>
                      : <span className="italic text-slate-500">Central store</span>}
                  </TableCell>
                  <TableCell className="text-slate-600">{s.location || '—'}</TableCell>
                  <TableCell className="text-slate-600">{s.phone || '—'}</TableCell>
                  <TableCell className="text-right">{s.unit_count}</TableCell>
                  {[s.owned_unit_count, s.issued_unit_count, s.lost_unit_count, s.absconded_unit_count, s.unit_value].map((value, index) => <TableCell key={index} className="text-right">{Number(value ?? 0).toLocaleString()}</TableCell>)}
                  <TableCell>
                    <Badge className={s.status === 'active' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}>{s.status}</Badge>
                  </TableCell>
                  {canWrite && (
                    <TableCell className="text-right">
                      <Button variant="ghost" size="sm" onClick={() => openEdit(s)}><Pencil className="w-4 h-4 mr-1" /> Edit</Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}
    </div>
  );
};

export default StoresPage;
