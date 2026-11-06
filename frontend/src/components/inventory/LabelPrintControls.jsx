import { useState } from 'react';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { DEFAULT_LAYOUT, LABEL_LAYOUT_KEY, readLabelLayout, layoutError, printLabels } from '@/utils/labelPrinting';

export default function LabelPrintControls({ labels = [], truncated = false, disabled = false }) {
  const [layout, setLayout] = useState(readLabelLayout);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const invalid = layoutError(layout);
  const update = next => {
    setLayout(next);
    if (!layoutError(next)) {
      try { localStorage.setItem(LABEL_LAYOUT_KEY, JSON.stringify(next)); }
      catch { setError('Layout could not be saved in this browser.'); }
    }
  };
  const print = async sample => {
    setError(''); setBusy(true);
    try {
      const rows = sample ? Array.from({ length: Number(layout.columns) * Number(layout.rows) }, (_, i) => ({ unit_code: `SMP-XXX-${String(i + 1).padStart(4, '0')}`, item_name: 'SAMPLE calibration label' })) : labels;
      await printLabels(rows, layout, { sample, truncated: !sample && truncated });
    } catch (e) { setError(e.message || 'Could not print labels.'); }
    finally { setBusy(false); }
  };
  return <div className="space-y-3 rounded-lg border p-4">
    <p className="font-medium">A4 label layout</p>
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      {Object.keys(DEFAULT_LAYOUT).map(key => <label key={key} className="text-sm capitalize">{key}{!['columns', 'rows'].includes(key) && ' (mm)'}
        <Input type="number" step={['columns', 'rows'].includes(key) ? '1' : '0.1'} value={layout[key]} onChange={e => update({ ...layout, [key]: e.target.value })} />
      </label>)}
    </div>
    <p className="text-xs text-slate-500">Default: A4 3 × 8. Print at actual size (100%), without headers or footers. Print a test sheet to check alignment.</p>
    {truncated && <p role="alert" className="text-red-700 font-medium">Selection truncated, narrow your selection. The 500-label limit was exceeded; printing this partial batch is blocked.</p>}
    {(invalid || error) && <p role="alert" className="text-red-700">{invalid || error}</p>}
    <div className="flex gap-2 flex-wrap">
      <Button onClick={() => print(false)} disabled={busy || disabled || !!invalid || truncated || !labels.length}>Print labels</Button>
      <Button variant="outline" onClick={() => print(true)} disabled={busy || !!invalid}>Print test sheet</Button>
      <Button variant="ghost" onClick={() => update({ ...DEFAULT_LAYOUT })}>Reset layout</Button>
    </div>
  </div>;
}
