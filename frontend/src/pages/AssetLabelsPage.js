import { useQuery } from '@tanstack/react-query';
import { useFilterState } from '@/hooks/useFilterState';
import assetUnitService from '@/services/assetUnitService';
import storesService from '@/services/storesService';
import inventoryService from '@/services/inventoryService';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import LabelPrintControls from '@/components/inventory/LabelPrintControls';
import { UnitCodeSearch } from './AssetUnitDetail';

const DEFAULTS = { item_id: '', store_id: '', status_filter: '', search: '', series_region_code: '', serial_from: '', serial_to: '' };
export default function AssetLabelsPage() {
  const { filters, setFilter, clearFilters } = useFilterState(DEFAULTS);
  const invalidRange = ['serial_from', 'serial_to'].some(k => filters[k] && !/^[1-9]\d*$/.test(filters[k])) || (filters.serial_from && filters.serial_to && Number(filters.serial_from) > Number(filters.serial_to));
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v.trim()));
  const query = useQuery({ queryKey: ['asset-units', 'labels', params], queryFn: () => assetUnitService.labels(params), enabled: !invalidRange });
  const stores = useQuery({ queryKey: ['stores', 'label-options'], queryFn: () => storesService.list() });
  const items = useQuery({ queryKey: ['inventory', 'labels'], queryFn: () => inventoryService.list().then(result => result.items || []) });
  return <div className="space-y-5">
    <h1 className="text-2xl font-bold">Asset labels</h1>
    <UnitCodeSearch />
    <div className="grid sm:grid-cols-3 gap-3">
      <label>Item<select className="border rounded h-10 w-full" value={filters.item_id} onChange={e => setFilter('item_id', e.target.value)}><option value="">All individual items</option>{items.data?.filter(i => i.tracking_mode === 'individual').map(i => <option key={i.id} value={i.id}>{i.item_name}</option>)}</select></label>
      <label>Code or manufacturer serial<Input value={filters.search} onChange={e => setFilter('search', e.target.value)} /></label>
      <label>Store<select className="border rounded h-10 w-full" value={filters.store_id} onChange={e => setFilter('store_id', e.target.value)}><option value="">All stores</option>{stores.data?.map(s => <option key={s.id} value={s.id}>{s.store_name}</option>)}</select></label>
      <label>Status<select className="border rounded h-10 w-full" value={filters.status_filter} onChange={e => setFilter('status_filter', e.target.value)}><option value="">All except written off</option>{['in_store', 'issued', 'damaged', 'lost', 'absconded', 'written_off'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label>
      <label>Series region code<Input value={filters.series_region_code} onChange={e => setFilter('series_region_code', e.target.value.toUpperCase())} /></label>
      <label>First serial<Input type="number" min="1" value={filters.serial_from} onChange={e => setFilter('serial_from', e.target.value)} /></label>
      <label>Last serial<Input type="number" min="1" value={filters.serial_to} onChange={e => setFilter('serial_to', e.target.value)} /></label>
    </div>
    {filters.item_id && <p>Selection restricted to the inventory item you opened.</p>}
    <Button variant="outline" onClick={clearFilters}>Clear filters</Button>
    {(stores.isError || items.isError) && <p role="alert">Could not load filter options.</p>}
    {invalidRange ? <p role="alert">Enter positive whole serial numbers, first no greater than last.</p> : query.isError ? <p role="alert">Could not load labels. Please try again.</p> : query.isFetching ? <p>Loading selection…</p> : <p>{query.data?.total ?? 0} matching labels</p>}
    <LabelPrintControls labels={query.data?.labels} truncated={query.data?.truncated} disabled={query.isFetching || query.isError || !!invalidRange} />
    {!query.isFetching && !query.isError && !invalidRange && <ul className="max-h-72 overflow-auto border rounded p-3 font-mono text-sm">{query.data?.labels?.map(row => <li key={row.unit_id}>{row.unit_code} — {row.item_name}{row.size && ` (${row.size})`}</li>)}</ul>}
  </div>;
}
