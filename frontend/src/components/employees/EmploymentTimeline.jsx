import { Loader2 } from 'lucide-react';
import { Card, CardContent } from '../ui/card';

const STATUS_STYLE = {
  active: { dot: 'bg-emerald-500', label: 'Active' },
  hired: { dot: 'bg-emerald-500', label: 'Hired' },
  rehired: { dot: 'bg-emerald-500', label: 'Rehired' },
  resigned: { dot: 'bg-slate-400', label: 'Resigned' },
  terminated: { dot: 'bg-red-500', label: 'Terminated' },
  absconded: { dot: 'bg-orange-500', label: 'Absconded' },
  contract_expired: { dot: 'bg-amber-500', label: 'Contract Expired' },
  inactive: { dot: 'bg-slate-400', label: 'Inactive' },
  on_leave: { dot: 'bg-amber-500', label: 'On Leave' },
};

const styleFor = (status) => STATUS_STYLE[status] || { dot: 'bg-slate-400', label: status };
const fmt = (v) => (v ? new Date(v).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '');
const fmtMonth = (v) => (v ? new Date(v).toLocaleDateString(undefined, { month: 'short', year: 'numeric' }) : '');
const humanize = (value) => (value || '').replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());

function eventTitle(ev) {
  if (!ev.previous_status && ev.new_status === 'active') return 'First Employment';
  if (!ev.previous_status) return `Initial status: ${styleFor(ev.new_status).label}`;
  return styleFor(ev.new_status).label;
}

function gapLabel(prevEnd, nextStart) {
  if (!prevEnd || !nextStart) return null;
  const days = Math.round((new Date(nextStart) - new Date(prevEnd)) / 86400000);
  if (days < 1) return null;
  const months = Math.round(days / 30);
  const length = months >= 1 ? `${months} month${months !== 1 ? 's' : ''}` : `${days} day${days !== 1 ? 's' : ''}`;
  return `Gap: ${fmtMonth(prevEnd)} → ${fmtMonth(nextStart)} (${length})`;
}

/** Employment periods as sections (newest first) with the status-change events inside each. */
export default function EmploymentTimeline({ periods = [], history = [], loading }) {
  if (loading) {
    return <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>;
  }
  if (!periods.length && !history.length) {
    return <Card><CardContent className="py-6 text-center text-slate-500 text-sm">No employment history recorded</CardContent></Card>;
  }

  const total = Math.max(periods.length, ...history.map((h) => h.employment_period_number || 0), 1);
  const byNumber = new Map();
  const ensure = (n) => {
    if (!byNumber.has(n)) byNumber.set(n, { number: n, period: null, events: [] });
    return byNumber.get(n);
  };
  periods.forEach((p) => { ensure(p.period_number).period = p; });
  // events without a period number go to the latest period
  history.forEach((h) => { ensure(h.employment_period_number || total).events.push(h); });
  const sections = [...byNumber.values()].sort((a, b) => b.number - a.number);

  return (
    <div className="space-y-2">
      {sections.map((section, idx) => {
        const { period, number } = section;
        const older = sections[idx + 1];
        const gap = older?.period?.end_date && period?.start_date ? gapLabel(older.period.end_date, period.start_date) : null;
        const isCurrent = period?.status === 'active';
        const events = [...section.events].sort((a, b) => new Date(b.changed_at) - new Date(a.changed_at));
        return (
          <div key={number}>
            <Card className={isCurrent ? 'border-emerald-200' : ''}>
              <CardContent className="p-4">
                <p className="text-sm font-semibold text-slate-900">
                  {isCurrent ? 'Current ' : ''}Period {number}
                  {period && (
                    <span className="font-normal text-slate-500">
                      {' — '}{fmtMonth(period.start_date)} → {period.end_date ? fmtMonth(period.end_date) : 'Now'}
                    </span>
                  )}
                </p>
                {events.length === 0 ? (
                  <p className="text-xs text-slate-400 mt-2">No status changes recorded</p>
                ) : (
                  <ol className="mt-3 space-y-3 border-l border-slate-200 ml-1.5">
                    {events.map((ev) => (
                      <li key={ev.id} className="relative pl-5">
                        <span className={`absolute -left-[5px] top-1.5 w-2.5 h-2.5 rounded-full ${styleFor(ev.new_status).dot}`} />
                        <p className="text-sm text-slate-900">
                          <span className="text-slate-500">{fmt(ev.changed_at)} — </span>
                          <span className="font-medium">{eventTitle(ev)}</span>
                        </p>
                        <p className="text-xs text-slate-500">By: {ev.changed_by_name || 'System'}</p>
                        {ev.reason && ev.reason !== ev.new_status && ev.reason !== 'Rehired' && (
                          <p className="text-xs text-slate-500">Reason: {humanize(ev.reason)}</p>
                        )}
                        {ev.notes && <p className="text-xs text-slate-500">Note: &ldquo;{ev.notes}&rdquo;</p>}
                        {ev.employment_period_number && (
                          <p className="text-xs text-slate-400">Period {ev.employment_period_number} of {total}</p>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
              </CardContent>
            </Card>
            {gap && <p className="text-xs text-slate-400 text-center py-2">{gap}</p>}
          </div>
        );
      })}
    </div>
  );
}
