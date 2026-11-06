import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, AlertTriangle } from 'lucide-react';
import { toast } from 'sonner';
import { Input } from '../ui/input';
import { Badge } from '../ui/badge';
import { LoadingButton } from '@/components/common/LoadingButton';
import assetUnitService from '@/services/assetUnitService';
import storesService from '@/services/storesService';
import { formatApiError } from '@/utils/errors';
import { localDate } from '@/utils/localDate';
import { parseUnitCodes } from '@/utils/unitCodes';

/**
 * Issue individually tracked units of one item to an employee by unit code: typed, pasted, or a range such as
 * RIF-DSM-0001..0010 expanded here. Codes are checked against the server before submitting (lookup), the request is
 * all-or-nothing on the server, and units from another region's store are flagged (never blocked).
 */
const IssueUnitsPanel = ({ employee, item }) => {
  const queryClient = useQueryClient();
  const [text, setText] = useState('');
  const [issueDate, setIssueDate] = useState(localDate());
  const [notes, setNotes] = useState('');
  const [storeId, setStoreId] = useState('');          // '' = the guard's region store (the default list to pick from)
  const [debounced, setDebounced] = useState([]);

  const { codes, errors: parseErrors } = useMemo(() => parseUnitCodes(text), [text]);

  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(codes), 400);
    return () => window.clearTimeout(t);
  }, [codes]);

  const storesQuery = useQuery({ queryKey: ['stores'], queryFn: () => storesService.list({ status_filter: 'active' }) });
  const stores = storesQuery.data || [];
  const regionStore = stores.find((s) => employee?.region_id && s.region_id === employee.region_id);
  const pickStoreId = storeId === '__all' ? '' : (storeId || regionStore?.id || '');

  // Units available to pick from the chosen store (default: the guard's region store).
  const availableQuery = useQuery({
    queryKey: ['asset-units', 'issue-picker', item.item_id, pickStoreId],
    queryFn: () => assetUnitService.list({
      item_id: item.item_id, store_id: pickStoreId || undefined, status_filter: 'in_store', page_size: 100,
    }),
    enabled: !storesQuery.isLoading,
  });
  const available = availableQuery.data?.asset_units || [];

  const lookupQuery = useQuery({
    queryKey: ['asset-units', 'lookup', debounced],
    queryFn: () => assetUnitService.lookup(debounced),
    enabled: debounced.length > 0 && debounced.length <= 500,
  });
  const rows = lookupQuery.data || [];
  const rowByCode = Object.fromEntries(rows.map((r) => [r.unit_code, r]));
  const settled = debounced.length === codes.length && debounced.every((c, i) => c === codes[i]) && !lookupQuery.isFetching;

  const storeById = Object.fromEntries(stores.map((s) => [s.id, s]));
  const problems = [];
  const crossRegion = [];
  if (settled) {
    codes.forEach((c) => {
      const r = rowByCode[c];
      if (!r || !r.found) problems.push(`${c}: not found`);
      else if (!r.issuable) problems.push(`${c}: ${String(r.status).replace('_', ' ')}`);
      else if (r.item_name && r.item_name !== item.item_name) problems.push(`${c}: is ${r.item_name}, not ${item.item_name}`);
      else {
        const unitRegion = storeById[r.store_id]?.region_id;
        if (unitRegion && employee?.region_id && unitRegion !== employee.region_id) crossRegion.push(c);
      }
    });
  }

  const issueMutation = useMutation({
    mutationFn: assetUnitService.issue,
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['employee', employee.id] });
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['asset-unit'] });
      const cross = result.cross_region_codes?.length ? ` (${result.cross_region_codes.length} from another region)` : '';
      toast.success(`${result.codes.length} unit${result.codes.length === 1 ? '' : 's'} issued to ${employee.first_name}${cross}`);
      setText('');
      setNotes('');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to issue units')),
  });

  const canSubmit = codes.length > 0 && !parseErrors.length && settled && !problems.length && !!issueDate && issueDate <= localDate();

  const submit = () => {
    if (!canSubmit) return;
    issueMutation.mutate({
      holder_type: 'employee',
      holder_id: employee.id,
      unit_codes: codes,
      issue_date: issueDate,
      notes: notes.trim() || undefined,
    });
  };

  const addCode = (code) => {
    if (codes.includes(code)) return;
    setText((t) => `${t.trim()}${t.trim() ? '\n' : ''}${code}`);
  };

  return (
    <div className="space-y-3" data-testid="issue-units">
      <p className="text-xs text-slate-500">
        {item.item_name} is tracked unit by unit. Type or paste unit codes, or a range like <span className="font-mono">{item.short_code || 'RIF'}-DSM-0001..0010</span>.
      </p>

      <div>
        <div className="flex items-center justify-between gap-2 mb-1">
          <label className="text-xs font-medium text-slate-600">
            Available in store ({availableQuery.data?.total ?? 0})
          </label>
          <select
            value={storeId}
            onChange={(e) => setStoreId(e.target.value)}
            className="border rounded-md px-2 py-1 text-xs bg-white border-slate-200 max-w-[55%]"
            aria-label="Store to pick units from"
          >
            <option value="">{regionStore ? `${regionStore.store_name} (guard's region)` : 'All stores'}</option>
            {stores.filter((s) => s.id !== regionStore?.id).map((s) => <option key={s.id} value={s.id}>{s.store_name}</option>)}
            {regionStore && <option value="__all">All stores</option>}
          </select>
        </div>
        <div className="border border-slate-200 rounded-lg p-2 max-h-28 overflow-y-auto flex flex-wrap gap-1.5">
          {availableQuery.isLoading ? (
            <Loader2 className="w-4 h-4 animate-spin text-slate-400 m-1" />
          ) : available.length === 0 ? (
            <span className="text-xs text-slate-400 p-1">No units in this store. Choose another store or type codes.</span>
          ) : available.map((u) => (
            <button
              type="button"
              key={u.id}
              onClick={() => addCode(u.unit_code)}
              disabled={codes.includes(u.unit_code)}
              className={`font-mono text-xs px-2 py-1 rounded border ${codes.includes(u.unit_code) ? 'bg-blue-50 border-blue-200 text-blue-400' : 'bg-white border-slate-200 hover:bg-slate-50'}`}
              title={u.size ? `Size ${u.size}` : undefined}
            >
              {u.unit_code}{u.size ? ` · ${u.size}` : ''}
            </button>
          ))}
        </div>
      </div>

      <div>
        <label className="text-sm font-medium text-slate-700 block mb-1">Unit codes *</label>
        <textarea
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="RIF-DSM-0001, RIF-DSM-0004&#10;RIF-DSM-0007..0010"
          className="w-full rounded-md border border-slate-200 px-3 py-2 text-sm font-mono"
        />
        {parseErrors.map((e) => <p key={e} className="text-xs text-red-600 mt-1">{e}</p>)}
      </div>

      {codes.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">
            {codes.length} unit{codes.length === 1 ? '' : 's'}{!settled && <Loader2 className="w-3 h-3 animate-spin inline ml-2" />}
          </p>
          <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
            {codes.map((c) => {
              const r = settled ? rowByCode[c] : null;
              const bad = settled && (!r || !r.found || !r.issuable || (r.item_name && r.item_name !== item.item_name));
              const cross = crossRegion.includes(c);
              return (
                <Badge
                  key={c}
                  variant="outline"
                  className={`font-mono text-[11px] ${!settled ? 'bg-slate-50 text-slate-600' : bad ? 'bg-red-50 text-red-700 border-red-200' : cross ? 'bg-amber-50 text-amber-700 border-amber-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'}`}
                >
                  {c}
                </Badge>
              );
            })}
          </div>
          {problems.length > 0 && (
            <div className="p-2.5 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">
              {problems.slice(0, 6).map((p) => <div key={p}>{p}</div>)}
              {problems.length > 6 && <div>and {problems.length - 6} more</div>}
              <div className="mt-1 font-medium">Nothing is issued unless every unit can be issued.</div>
            </div>
          )}
          {crossRegion.length > 0 && !problems.length && (
            <div className="flex items-start gap-2 p-2.5 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800">
              <AlertTriangle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
              {crossRegion.length} unit{crossRegion.length === 1 ? ' comes' : 's come'} from a store in another region than {employee.first_name}'s. This is allowed and will be recorded.
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-sm font-medium text-slate-700 block mb-1">Issue Date *</label>
          <Input type="date" max={localDate()} value={issueDate} onChange={(e) => setIssueDate(e.target.value)} />
        </div>
        <div>
          <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
          <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional" />
        </div>
      </div>

      <LoadingButton className="w-full bg-blue-600 hover:bg-blue-700" loading={issueMutation.isPending} disabled={!canSubmit} onClick={submit}>
        Issue {codes.length > 0 ? `${codes.length} unit${codes.length === 1 ? '' : 's'} ` : ''}to {employee.first_name}
      </LoadingButton>
    </div>
  );
};

export default IssueUnitsPanel;
