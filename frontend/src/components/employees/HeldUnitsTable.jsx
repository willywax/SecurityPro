import { Badge } from '../ui/badge';
import { Button } from '../ui/button';

const formatDate = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString() : '—');

/** Individually tracked units a guard currently holds (status issued), shown next to the count-based issuances. */
const HeldUnitsTable = ({ units, canReturn, onReturn }) => {
  if (!units.length) return null;
  return (
    <div>
      <h4 className="text-sm font-semibold text-slate-900 mb-2">Individually tracked units</h4>
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-sm" data-testid="held-units">
          <thead className="bg-slate-50 border-b border-slate-200">
            <tr>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Unit code</th>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Item</th>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Kit?</th>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Size</th>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Issued</th>
              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Condition</th>
              {canReturn && <th className="text-right px-3 py-2.5 font-medium text-slate-600">Actions</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {units.map((u) => (
              <tr key={u.unit_id} className="hover:bg-slate-50">
                <td className="px-3 py-2.5 font-mono font-medium text-slate-900">{u.unit_code}</td>
                <td className="px-3 py-2.5">
                  <p className="font-medium text-slate-900">{u.item_name || '—'}</p>
                  <p className="text-xs text-slate-500">{u.store_name ? `from ${u.store_name}` : u.asset_type_name || ''}</p>
                </td>
                <td className="px-3 py-2.5">
                  {u.is_required_kit ? (
                    <Badge className="bg-red-100 text-red-700 text-[10px]">Required</Badge>
                  ) : u.is_kit_item ? (
                    <Badge className="bg-amber-100 text-amber-700 text-[10px]">Optional</Badge>
                  ) : null}
                </td>
                <td className="px-3 py-2.5 text-slate-600">{u.size || '—'}</td>
                <td className="px-3 py-2.5 text-slate-600">{formatDate(u.issue_date)}</td>
                <td className="px-3 py-2.5 text-slate-600 capitalize">{u.condition}</td>
                {canReturn && (
                  <td className="px-3 py-2.5 text-right">
                    <Button size="sm" variant="outline" onClick={() => onReturn(u.unit_id)}>Return</Button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default HeldUnitsTable;
