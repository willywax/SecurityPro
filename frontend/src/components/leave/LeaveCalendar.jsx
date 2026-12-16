import { ChevronLeft, ChevronRight, CalendarDays } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { GuardSummary, StatusBadge } from './LeaveShared';
import { monthRange, parseDay, calendarBar, dateLabel, rangeLabel, STATUS_STYLES, STATUS_LABELS, guardName } from '@/utils/leave';

export default function LeaveCalendar({ rows, month, onMonthChange, today, onOpen }) {
  const range = monthRange(month) || monthRange(today.slice(0, 7));
  const visible = rows.filter(row => calendarBar(row, range)).sort((a, b) => a.start_date.localeCompare(b.start_date));
  const grouped = new Map();
  visible.forEach(row => grouped.set(row.employee_id, [...(grouped.get(row.employee_id) || []), row]));
  const groups = [...grouped.values()];
  const move = delta => { const date = parseDay(range.start); date.setUTCMonth(date.getUTCMonth() + delta); onMonthChange(date.toISOString().slice(0, 7)); };
  const label = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(parseDay(range.start));
  const todayBar = today >= range.start && today <= range.end ? calendarBar({ start_date: today, end_date: today }, range) : null;
  return <section aria-label="Leave calendar" className="min-w-0 rounded-xl border border-slate-200 bg-white">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4"><h2 className="font-semibold text-slate-900">{label}</h2><div className="flex gap-1">
      <Button variant="outline" className="h-11 w-11 p-0" aria-label="Previous month" onClick={() => move(-1)}><ChevronLeft className="h-4 w-4" /></Button>
      <Button variant="outline" className="h-11" onClick={() => onMonthChange(today.slice(0, 7))}>Today</Button>
      <Button variant="outline" className="h-11 w-11 p-0" aria-label="Next month" onClick={() => move(1)}><ChevronRight className="h-4 w-4" /></Button>
    </div></div>
    {!visible.length ? <div className="px-5 py-16 text-center"><CalendarDays className="mx-auto mb-3 h-8 w-8 text-slate-300" /><p className="font-medium text-slate-800">No leave in {label}</p><p className="mt-1 text-sm text-slate-500">Try another month or clear your filters.</p></div> : <>
      <div className="divide-y divide-slate-100 md:hidden">{visible.map(row => <button key={row.id} onClick={() => onOpen(row.id)} className="flex w-full flex-col gap-3 p-4 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-slate-700"><div className="flex items-center justify-between gap-2"><span className="text-xs font-medium text-slate-500">{dateLabel(row.start_date, true)}</span><StatusBadge status={row.status} /></div><GuardSummary employee={row.employee} compact /><div className="text-sm text-slate-700">{row.type_name} · {rangeLabel(row)}</div></button>)}</div>
      <div className="hidden max-w-full overflow-x-auto md:block"><div className="min-w-[820px]">
        <div className="grid grid-cols-[210px_1fr] border-b border-slate-100"><div className="px-4 py-3 text-xs font-medium uppercase tracking-wider text-slate-400">Guard</div><div className="grid" style={{ gridTemplateColumns: `repeat(${range.days}, minmax(0, 1fr))` }}>{Array.from({ length: range.days }, (_, i) => <span key={i} className={`py-3 text-center text-[10px] ${today === `${month}-${String(i + 1).padStart(2, '0')}` ? 'font-bold text-blue-700' : 'text-slate-400'}`}>{i + 1}</span>)}</div></div>
        <div className="relative">{groups.map(group => <div key={group[0].employee_id} className="grid grid-cols-[210px_1fr] border-b border-slate-100 last:border-0"><div className="flex items-center px-4 py-4"><GuardSummary employee={group[0].employee} compact /></div><div className="relative py-2" style={{ backgroundImage: `linear-gradient(to right, #f1f5f9 1px, transparent 1px)`, backgroundSize: `${100 / range.days}% 100%` }}>
          {group.map(row => { const bar = calendarBar(row, range); return <div key={row.id} className="relative h-12"><button className={`absolute top-0.5 h-11 min-w-1 overflow-hidden rounded-md border px-1.5 text-left text-xs font-medium focus-visible:z-20 focus-visible:outline focus-visible:outline-2 focus-visible:outline-slate-900 ${STATUS_STYLES[row.status]}`} style={{ left: `${bar.left}%`, width: `${bar.width}%` }} title={`${guardName(row.employee)} · ${row.type_name} · ${rangeLabel(row)} · ${STATUS_LABELS[row.status]}`} aria-label={`${guardName(row.employee)}, ${row.type_name}, ${rangeLabel(row)}, ${STATUS_LABELS[row.status]}`} onClick={() => onOpen(row.id)}><span className="block truncate">{row.type_name}</span><span className="block truncate text-[10px] opacity-80">{STATUS_LABELS[row.status]}</span></button></div>; })}
        </div></div>)}{todayBar && <div aria-hidden="true" className="pointer-events-none absolute bottom-0 left-[210px] right-0 top-0"><div className="absolute bottom-0 top-0 border-l-2 border-blue-500/70" style={{ left: `${todayBar.left + todayBar.width / 2}%` }} /></div>}</div>
      </div></div>
    </>}
    <div className="flex flex-wrap gap-x-4 gap-y-2 border-t border-slate-100 px-4 py-3" aria-label="Calendar legend">{Object.entries(STATUS_LABELS).map(([key, value]) => <span key={key} className="flex items-center gap-1.5 text-xs text-slate-500"><span className={`h-2.5 w-2.5 rounded-sm border ${STATUS_STYLES[key]}`} />{value}</span>)}<span className="flex items-center gap-1.5 text-xs text-slate-500"><span className="h-3 border-l-2 border-blue-500" />Today</span></div>
  </section>;
}
