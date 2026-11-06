import { useQuery } from '@tanstack/react-query';
import { AlertTriangle } from 'lucide-react';
import { Input } from '../ui/input';
import storesService from '@/services/storesService';
import { localDate } from '@/utils/localDate';

export const RETURN_CONDITIONS = [
  { value: 'good', label: 'Good: back in store' },
  { value: 'fair', label: 'Fair: back in store' },
  { value: 'poor', label: 'Poor: damaged' },
  { value: 'damaged', label: 'Damaged' },
  { value: 'lost', label: 'Lost' },
];

const formatDate = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString() : '—');

/** Request fields for bulk-return / offboard from the per-unit choices. Empty object when no unit was touched. */
export const buildUnitPayload = (units, state, date, storeId) => {
  const unit_returns = [];
  const unit_absconded = [];
  units.forEach((u) => {
    const st = state[u.unit_id];
    if (!st) return;
    if (st.action === 'returning') unit_returns.push({ unit_id: u.unit_id, condition: st.condition || 'good', notes: st.notes || null });
    else if (st.action === 'absconded') unit_absconded.push({ unit_id: u.unit_id, notes: st.notes?.trim() || null });
  });
  if (!unit_returns.length && !unit_absconded.length) return {};
  return { unit_returns, unit_absconded, unit_return_date: date, unit_receiving_store_id: storeId || undefined };
};

/** First problem the user must fix before submitting unit choices, or null. */
export const unitProblem = (units, state, date) => {
  const touched = units.filter((u) => ['returning', 'absconded'].includes(state[u.unit_id]?.action));
  if (!touched.length) return null;
  if (!date) return 'Choose the return date for the units';
  if (date > localDate()) return 'The unit return date cannot be in the future';
  const early = touched.find((u) => u.issue_date && date < u.issue_date);
  if (early) return `${early.unit_code} was issued on ${formatDate(early.issue_date)}; the return date cannot be earlier`;
  if (touched.some((u) => state[u.unit_id].action === 'absconded' && !state[u.unit_id].notes?.trim())) {
    return 'Notes are required for absconded units';
  }
  return null;
};

/**
 * Per-unit return / absconded choices for the individually tracked units a guard holds. Shared by the Return Assets
 * modal and the offboard wizard. `date` is the user's LOCAL date; `storeId` '' means the guard's region store (backend default).
 * `autoAbscond` (offboard with an absconded departure) shows the units read-only: the server marks them all absconded.
 */
const UnitHandlingList = ({
  units, state, setState, canAbscond, employeeRegionId, date, setDate, storeId, setStoreId, autoAbscond = false,
}) => {
  const storesQuery = useQuery({ queryKey: ['stores'], queryFn: () => storesService.list({ status_filter: 'active' }) });
  const stores = storesQuery.data || [];
  const regionStore = stores.find((s) => employeeRegionId && s.region_id === employeeRegionId);

  if (!units.length) return null;
  const anyReturning = units.some((u) => state[u.unit_id]?.action === 'returning' && state[u.unit_id]?.condition !== 'lost');
  const anyTouched = units.some((u) => ['returning', 'absconded'].includes(state[u.unit_id]?.action));

  return (
    <div className="space-y-3" data-testid="unit-handling">
      <div>
        <h4 className="text-sm font-semibold text-slate-900">Individually tracked units ({units.length})</h4>
        {autoAbscond && (
          <p className="text-xs text-red-600 mt-1">
            An absconded departure marks every unit below absconded. The holder stays on record and the units can be recovered later.
          </p>
        )}
      </div>

      {units.map((u) => {
        const st = state[u.unit_id] || { action: 'skip', condition: 'good', notes: '' };
        const update = (patch) => setState((prev) => ({ ...prev, [u.unit_id]: { ...st, ...patch } }));
        return (
          <div key={u.unit_id} className="border border-slate-200 rounded-lg p-4 space-y-3">
            <div>
              <p className="font-medium text-slate-900"><span className="font-mono">{u.unit_code}</span> <span className="text-slate-500 font-normal">· {u.item_name}</span></p>
              <p className="text-xs text-slate-500">{u.size ? `Size ${u.size} · ` : ''}issued {formatDate(u.issue_date)}</p>
            </div>
            {!autoAbscond && (
              <>
                <div className="flex flex-col sm:flex-row gap-3">
                  {[
                    { value: 'returning', label: 'Returning' },
                    ...(canAbscond ? [{ value: 'absconded', label: 'Mark Absconded' }] : []),
                    { value: 'skip', label: 'Not yet' },
                  ].map(({ value, label }) => (
                    <label key={value} className="flex items-center gap-2 cursor-pointer">
                      <input type="radio" name={`unit-action-${u.unit_id}`} checked={st.action === value} onChange={() => update({ action: value })} className="accent-slate-900" />
                      <span className={`text-sm ${value === 'absconded' ? 'text-red-600 font-medium' : 'text-slate-700'}`}>{label}</span>
                    </label>
                  ))}
                </div>
                {st.action === 'returning' && (
                  <div className="grid grid-cols-2 gap-3 pt-1">
                    <div className="space-y-1">
                      <label className="text-xs text-slate-500 font-medium">Condition</label>
                      <select
                        value={st.condition}
                        onChange={(e) => update({ condition: e.target.value })}
                        className="w-full border rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 border-slate-200"
                      >
                        {RETURN_CONDITIONS.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                      </select>
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs text-slate-500 font-medium">Notes</label>
                      <Input placeholder="Optional" value={st.notes} onChange={(e) => update({ notes: e.target.value })} />
                    </div>
                  </div>
                )}
                {st.action === 'absconded' && (
                  <div className="space-y-2 pt-1">
                    <div className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">
                      <AlertTriangle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
                      The unit stays on record with this guard as holder (status absconded) until it is recovered or written off.
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs text-slate-500 font-medium">Notes <span className="text-red-500">*</span></label>
                      <Input placeholder="Describe the absconding incident" value={st.notes} onChange={(e) => update({ notes: e.target.value })} className={!st.notes?.trim() ? 'border-red-300' : ''} />
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        );
      })}

      {!canAbscond && !autoAbscond && (
        <p className="text-xs text-slate-500">Only admin, director or HR can mark units absconded.</p>
      )}

      {anyTouched && !autoAbscond && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 border-t pt-3">
          <div className="space-y-1">
            <label className="text-xs text-slate-500 font-medium">Return date *</label>
            <Input type="date" max={localDate()} value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          {anyReturning && (
            <div className="space-y-1">
              <label className="text-xs text-slate-500 font-medium">Receiving store</label>
              <select
                value={storeId}
                onChange={(e) => setStoreId(e.target.value)}
                className="w-full border rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 border-slate-200"
              >
                <option value="">{regionStore ? `${regionStore.store_name} (guard's region)` : "Guard's region store (default)"}</option>
                {stores.filter((s) => s.id !== regionStore?.id).map((s) => <option key={s.id} value={s.id}>{s.store_name}</option>)}
              </select>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default UnitHandlingList;
