import { useEffect, useRef, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { Badge } from '../components/ui/badge';
import { Loader2, PackageCheck, AlertTriangle, RotateCcw, X } from 'lucide-react';
import issuanceService from '@/services/issuanceService';
import { toast } from 'sonner';
import { useFilterState } from '@/hooks/useFilterState';

const FILTER_DEFAULTS = { status: 'all', issued_to_type: 'all', zone_id: 'all', region_id: 'all', asset_type_id: 'all', date_from: '', date_to: '', page: '1' };

const statusColors = {
  active: 'bg-blue-100 text-blue-700',
  partially_returned: 'bg-amber-100 text-amber-700',
  fully_returned: 'bg-emerald-100 text-emerald-700',
  lost: 'bg-red-100 text-red-700',
};

const Modal = ({ title, children, onClose }) => (
  <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
    <div className="bg-white rounded-xl shadow-xl w-full max-w-md mx-4">
      <div className="flex items-center justify-between px-6 py-4 border-b">
        <h3 className="font-semibold text-slate-900">{title}</h3>
        <button onClick={onClose}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
      </div>
      <div className="p-6">{children}</div>
    </div>
  </div>
);

const IssuancesPage = () => {
  const queryClient = useQueryClient();
  const { filters, setFilters: persistFilters, clearFilters: resetFilters, hasActiveFilters } = useFilterState(FILTER_DEFAULTS);
  // Keep rapid edits together until the persisted filters reflect every pending change.
  const pendingFilters = useRef({});
  useEffect(() => {
    if (Object.entries(pendingFilters.current).every(([key, value]) => filters[key] === value)) {
      pendingFilters.current = {};
    }
  }, [filters]);
  const setFilters = changes => {
    pendingFilters.current = { ...pendingFilters.current, ...changes };
    persistFilters(pendingFilters.current);
  };
  const clearFilters = () => {
    pendingFilters.current = {};
    resetFilters();
  };
  const statusFilter = filters.status;
  const typeFilter = filters.issued_to_type;
  const page = Number(filters.page);
  const [returning, setReturning] = useState(null);
  const [returnForm, setReturnForm] = useState({ quantity_returned: '', return_condition: 'good', actual_return_date: new Date().toISOString().split('T')[0], notes: '' });
  const [returnErrors, setReturnErrors] = useState({});

  const { data: zones = [], isError: zonesError } = useQuery({
    queryKey: ['issuance-zones'], queryFn: issuanceService.getZones,
  });
  const { data: regions = [], isError: regionsError } = useQuery({
    queryKey: ['issuance-regions', filters.zone_id],
    queryFn: () => issuanceService.getRegions(filters.zone_id),
    enabled: filters.zone_id !== 'all',
  });
  const { data: assetTypes = [], isError: assetTypesError } = useQuery({
    queryKey: ['issuance-asset-types'], queryFn: issuanceService.getAssetTypes,
  });
  const invalidDateRange = Boolean(filters.date_from && filters.date_to && filters.date_from > filters.date_to);
  const legacyStatus = ['partially_returned', 'fully_returned'].includes(statusFilter);

  const { data: issuanceData, isLoading, isError, isFetching } = useQuery({
    queryKey: ['issuances', filters],
    queryFn: () => issuanceService.listPaginated({
      status_filter: legacyStatus ? statusFilter : undefined,
      return_status: legacyStatus ? 'all' : statusFilter,
      zone_id: filters.zone_id !== 'all' ? filters.zone_id : undefined,
      region_id: filters.region_id !== 'all' ? filters.region_id : undefined,
      asset_type_id: filters.asset_type_id !== 'all' ? filters.asset_type_id : undefined,
      date_from: filters.date_from || undefined,
      date_to: filters.date_to || undefined,
      issued_to_type: typeFilter !== 'all' ? typeFilter : undefined,
      page,
      page_size: 50,
    }),
    enabled: !invalidDateRange,
    staleTime: 30_000,
  });
  const issuances = issuanceData?.issuances || [];
  const total = issuanceData?.total || 0;
  const totalPages = issuanceData?.total_pages || 0;

  const returnMutation = useMutation({
    mutationFn: ({ id, data }) => issuanceService.return(id, data),
    onSuccess: () => {
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      toast.success('Return recorded');
      setReturning(null);
    },
    onError: (err) => toast.error(err?.response?.data?.detail || 'Return failed'),
  });

  const openReturn = (iss) => {
    setReturning(iss);
    const outstanding = iss.quantity_issued - iss.quantity_returned;
    setReturnForm({
      quantity_returned: String(outstanding),
      return_condition: 'good',
      actual_return_date: new Date().toISOString().split('T')[0],
      notes: '',
    });
    setReturnErrors({});
  };

  const submitReturn = () => {
    const e = {};
    if (!returnForm.quantity_returned || Number(returnForm.quantity_returned) <= 0) e.quantity_returned = 'Must be > 0';
    if (Object.keys(e).length) { setReturnErrors(e); return; }
    returnMutation.mutate({
      id: returning.id,
      data: {
        quantity_returned: Number(returnForm.quantity_returned),
        return_condition: returnForm.return_condition,
        actual_return_date: returnForm.actual_return_date || undefined,
        notes: returnForm.notes || undefined,
      },
    });
  };

  const overdueCount = issuances.filter(i => i.is_overdue).length;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Issuances</h1>
          <p className="text-slate-500 text-sm mt-1">Track assets issued to employees and sites</p>
        </div>
        {overdueCount > 0 && (
          <div className="flex items-center gap-2 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 text-amber-700 text-sm">
            <AlertTriangle className="w-4 h-4" /> {overdueCount} overdue return{overdueCount !== 1 ? 's' : ''}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Select value={filters.zone_id} onValueChange={value => setFilters({ zone_id: value, region_id: 'all', page: '1' })}>
          <SelectTrigger aria-label="Zone" className="w-full sm:w-[180px]"><SelectValue placeholder="Zone" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Zones</SelectItem>
            {zones.map(zone => <SelectItem key={zone.id} value={zone.id}>{zone.zone_name}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={filters.region_id} disabled={filters.zone_id === 'all'} onValueChange={value => setFilters({ region_id: value, page: '1' })}>
          <SelectTrigger aria-label="Region" className="w-full sm:w-[180px]"><SelectValue placeholder="Region" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Regions</SelectItem>
            {regions.map(region => <SelectItem key={region.id} value={region.id}>{region.region_name}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={filters.asset_type_id} onValueChange={value => setFilters({ asset_type_id: value, page: '1' })}>
          <SelectTrigger aria-label="Asset Type" className="w-full sm:w-[180px]"><SelectValue placeholder="Asset Type" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Asset Types</SelectItem>
            {assetTypes.map(type => <SelectItem key={type.id} value={type.id}>{type.type_name}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={statusFilter} onValueChange={value => setFilters({ status: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[200px]"><SelectValue placeholder="Status" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Statuses</SelectItem>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="partially_returned">Partially Returned</SelectItem>
            <SelectItem value="returned">Returned</SelectItem>
            {statusFilter === 'fully_returned' && <SelectItem value="fully_returned">Fully Returned</SelectItem>}
            <SelectItem value="lost">Lost</SelectItem>
            <SelectItem value="absconded">Absconded</SelectItem>
          </SelectContent>
        </Select>
        <Select value={typeFilter} onValueChange={value => setFilters({ issued_to_type: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[180px]"><SelectValue placeholder="Recipient Type" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Recipients</SelectItem>
            <SelectItem value="employee">Employee</SelectItem>
            <SelectItem value="site">Site</SelectItem>
          </SelectContent>
        </Select>
        <label className="text-sm text-slate-600">From
          <Input aria-label="Issue date from" type="date" value={filters.date_from} max={filters.date_to || undefined}
            onChange={event => setFilters({ date_from: event.target.value, page: '1' })} />
        </label>
        <label className="text-sm text-slate-600">To
          <Input aria-label="Issue date to" type="date" value={filters.date_to} min={filters.date_from || undefined}
            onChange={event => setFilters({ date_to: event.target.value, page: '1' })} />
        </label>
        {hasActiveFilters && (
          <Button variant="ghost" onClick={clearFilters} className="text-gray-500">
            Clear Filters
          </Button>
        )}
      </div>

      {(zonesError || regionsError || assetTypesError) && <p role="alert" className="text-sm text-red-600">Some filter options could not be loaded. Please reload to try again.</p>}
      <p className="text-sm text-slate-500">Issued/returned tiles and the table cover count items only. Outstanding includes individually tracked units under the selected filters.</p>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-4" aria-busy={isFetching}>
        {[
          ['Count items: issued', 'total_issued'], ['Count items: returned', 'total_returned'],
          ['Units: outstanding', 'unit_outstanding'], ['Units: value outstanding (TZS)', 'unit_value_outstanding'],
          ['Outstanding (includes units)', 'total_outstanding'], ['Value outstanding (includes units, TZS)', 'total_value_outstanding'],
        ].map(([label, key]) => (
          <Card key={key}><CardContent className="pt-5">
            <p className="text-sm text-slate-500">{label}</p>
            <p className="text-2xl font-semibold text-slate-900">
              {issuanceData?.summary && !invalidDateRange && !isError
                ? Number(issuanceData.summary[key]).toLocaleString('en-TZ', key.includes('value_outstanding') ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : {})
                : '—'}
            </p>
          </CardContent></Card>
        ))}
      </div>

      {invalidDateRange ? (
        <p role="alert" className="text-red-600">Date from must be on or before date to.</p>
      ) : isLoading ? (
        <div className="flex items-center justify-center py-12"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>
      ) : isError ? (
        <Card><CardContent className="py-12 text-center text-red-600">Failed to load issuances</CardContent></Card>
      ) : issuances.length === 0 ? (
        <Card><CardContent className="py-12 text-center">
          <PackageCheck className="w-10 h-10 text-slate-300 mx-auto mb-3" />
          <p className="text-slate-500">No count-item issuance rows found</p>
        </CardContent></Card>
      ) : (
        <>
        <Card>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Item</TableHead>
                <TableHead>Issued To</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Zone</TableHead>
                <TableHead>Region</TableHead>
                <TableHead className="text-right">Qty</TableHead>
                <TableHead className="text-right">Returned</TableHead>
                <TableHead>Issue Date</TableHead>
                <TableHead>Expected Return</TableHead>
                <TableHead>Status</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {issuances.map(iss => {
                const isOverdue = iss.is_overdue;
                return (
                  <TableRow key={iss.id} className={isOverdue ? 'bg-amber-50' : ''}>
                    <TableCell className="font-medium text-slate-900">
                      {iss.item_name || '—'}
                      {iss.asset_type_name && <span className="block text-xs text-slate-400">{iss.asset_type_name}</span>}
                    </TableCell>
                    <TableCell>{iss.issued_to_name}</TableCell>
                    <TableCell className="capitalize text-slate-600">{iss.issued_to_type}</TableCell>
                    <TableCell>{iss.zone_name || '—'}</TableCell>
                    <TableCell>{iss.region_name || '—'}</TableCell>
                    <TableCell className="text-right">{iss.quantity_issued}</TableCell>
                    <TableCell className="text-right">{iss.quantity_returned}</TableCell>
                    <TableCell className="text-slate-600">{iss.issue_date}</TableCell>
                    <TableCell className={isOverdue ? 'text-amber-700 font-medium' : 'text-slate-600'}>
                      {iss.expected_return_date || '—'}
                      {isOverdue && <span className="ml-1 text-xs">(overdue)</span>}
                    </TableCell>
                    <TableCell>
                      <Badge className={statusColors[iss.status] || 'bg-slate-100 text-slate-700'}>
                        {iss.status.replace('_', ' ')}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {(iss.status === 'active' || iss.status === 'partially_returned') && (
                        <Button size="sm" variant="outline" onClick={() => openReturn(iss)}>
                          <RotateCcw className="w-3 h-3 mr-1" /> Return
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </Card>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <p className="text-sm text-slate-500">
            Showing {(page - 1) * 50 + 1}-{Math.min(page * 50, total)} of {total}
            {isFetching && <span className="ml-2">Updating...</span>}
          </p>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setFilters({ page: String(Math.max(1, page - 1)) })}
              disabled={page <= 1 || isFetching}
            >
              Previous
            </Button>
            <span className="text-sm text-slate-600">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setFilters({ page: String(Math.min(totalPages, page + 1)) })}
              disabled={page >= totalPages || isFetching}
            >
              Next
            </Button>
          </div>
        </div>
        </>
      )}

      {returning && (
        <Modal title={`Return: ${returning.item_name}`} onClose={() => setReturning(null)}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600">
              Outstanding: <strong>{returning.quantity_issued - returning.quantity_returned}</strong> unit(s)
            </p>
            <div>
              <label className="text-sm font-medium text-slate-700 block mb-1">Quantity Returning *</label>
              <Input
                type="number"
                min="1"
                max={returning.quantity_issued - returning.quantity_returned}
                value={returnForm.quantity_returned}
                onChange={e => setReturnForm(f => ({ ...f, quantity_returned: e.target.value }))}
                className={returnErrors.quantity_returned ? 'border-red-500' : ''}
              />
              {returnErrors.quantity_returned && <p className="text-xs text-red-600 mt-1">{returnErrors.quantity_returned}</p>}
            </div>
            <div>
              <label className="text-sm font-medium text-slate-700 block mb-1">Return Condition</label>
              <Select value={returnForm.return_condition} onValueChange={v => setReturnForm(f => ({ ...f, return_condition: v }))}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {['good', 'fair', 'poor', 'damaged', 'lost'].map(c => (
                    <SelectItem key={c} value={c} className="capitalize">{c}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="text-sm font-medium text-slate-700 block mb-1">Return Date</label>
              <Input type="date" value={returnForm.actual_return_date} onChange={e => setReturnForm(f => ({ ...f, actual_return_date: e.target.value }))} />
            </div>
            <div>
              <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
              <Input value={returnForm.notes} onChange={e => setReturnForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional" />
            </div>
            <div className="flex gap-2 pt-2">
              <Button onClick={submitReturn} disabled={returnMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                {returnMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null} Confirm Return
              </Button>
              <Button variant="outline" onClick={() => setReturning(null)}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
};

export default IssuancesPage;
