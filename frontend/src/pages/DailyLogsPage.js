import { Link, useNavigate } from 'react-router-dom';
import { useQuery, keepPreviousData } from '@tanstack/react-query';
import { Card, CardContent } from '../components/ui/card';
import { Skeleton } from '../components/ui/skeleton';
import { Button } from '../components/ui/button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../components/ui/select';
import { ClipboardList, Plus, MapPin, AlertTriangle, Users } from 'lucide-react';
import dailyLogService from '@/services/dailyLogService';
import zoneService from '@/services/zoneService';
import siteService from '@/services/siteService';
import { useZoneScope } from '@/hooks/useZoneScope';
import { useFilterState } from '@/hooks/useFilterState';

const LOG_STATUS = {
  complete: { label: 'Complete', className: 'bg-emerald-100 text-emerald-700 border-emerald-200' },
  morning_only: { label: 'Evening Pending', className: 'bg-amber-100 text-amber-700 border-amber-200' },
  evening_only: { label: 'Morning Pending', className: 'bg-amber-100 text-amber-700 border-amber-200' },
  incomplete: { label: 'Incomplete', className: 'bg-red-100 text-red-700 border-red-200' },
};

const STATUS_CONFIG = {
  normal: { label: 'Normal', className: 'bg-emerald-100 text-emerald-700 border-emerald-200' },
  incident: { label: 'Incident', className: 'bg-amber-100 text-amber-700 border-amber-200' },
  critical: { label: 'Critical', className: 'bg-red-100 text-red-700 border-red-200' },
};

const StatusBadge = ({ status }) => {
  const cfg = STATUS_CONFIG[status] || STATUS_CONFIG.normal;
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border ${cfg.className}`}>
      {cfg.label}
    </span>
  );
};

const formatDate = (d) => {
  if (!d) return '';
  const dt = new Date(d + 'T00:00:00');
  return dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
};

const formatTime = (dt) => {
  if (!dt) return '';
  return new Date(dt).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
};

const defaultDateFrom = () => {
  const today = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Dar_es_Salaam', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
  const date = new Date(`${today}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 30);
  return date.toISOString().slice(0, 10);
};

// 'default' distinguishes the initial date from an explicitly cleared date in the URL.
const FILTER_DEFAULTS = { zone_id: 'all', site_id: 'all', date_from: '', date_to: '', log_status: 'all', date_mode: 'default', page: '1' };

const DailyLogsPage = () => {
  const navigate = useNavigate();
  const { isFullAccess } = useZoneScope();
  const { filters, setFilters, hasActiveFilters } = useFilterState(FILTER_DEFAULTS);

  const zoneFilter = filters.zone_id;
  const siteFilter = filters.site_id;
  const dateFrom = filters.date_from || (filters.date_mode === 'default' && !filters.date_to ? defaultDateFrom() : '');
  const page = Math.max(1, Number.parseInt(filters.page, 10) || 1);
  const updateFilters = (updates) => setFilters({ ...updates, page: '1' });
  const dateTo = filters.date_to;
  const logStatus = filters.log_status;

  const zonesQuery = useQuery({
    queryKey: ['zones', 'filter'],
    queryFn: () => zoneService.getAll(),
    enabled: isFullAccess,
  });
  const zones = zonesQuery.data || [];

  const sitesQuery = useQuery({
    queryKey: ['sites', 'filter'],
    queryFn: () => siteService.getAll(),
  });
  const sites = sitesQuery.data?.data || [];

  const params = { page, limit: 25, all_dates: !dateFrom && !dateTo };
  if (zoneFilter !== 'all') params.zone_id = zoneFilter;
  if (siteFilter !== 'all') params.site_id = siteFilter;
  if (dateFrom) params.date_from = dateFrom;
  if (dateTo) params.date_to = dateTo;
  if (logStatus !== 'all') params.log_status = logStatus;

  const logsQuery = useQuery({
    queryKey: ['daily-logs', params],
    queryFn: () => dailyLogService.getAll(params),
    staleTime: 60 * 1000,
    refetchOnWindowFocus: false,
    refetchOnMount: true,
    placeholderData: keepPreviousData,
  });
  const logs = logsQuery.data?.data || [];
  const total = logsQuery.data?.total || 0;
  const totalPages = logsQuery.data?.total_pages || 0;

  const filteredSites = zoneFilter !== 'all'
    ? sites.filter(s => {
        // For zone filter, ideally we'd filter by zone — sites list doesn't have zone_id directly,
        // so we just show all sites when no reliable zone→site mapping exists on the client.
        return true;
      })
    : sites;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Daily Logs</h1>
          <p className="text-slate-500 text-sm mt-1">Shift reports submitted by zone managers</p>
        </div>
        <Button
          onClick={() => navigate('/daily-logs/new')}
          className="bg-[#0F172A] hover:bg-slate-800 gap-2"
        >
          <Plus className="w-4 h-4" />
          Submit New Log
        </Button>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3">
        <Select value={logStatus} onValueChange={(value) => updateFilters({ log_status: value })}>
          <SelectTrigger className="w-[170px]"><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="all">All statuses</SelectItem><SelectItem value="complete">Complete</SelectItem><SelectItem value="incomplete">Incomplete</SelectItem><SelectItem value="pending">Pending</SelectItem></SelectContent>
        </Select>
        {isFullAccess && (
          <Select value={zoneFilter} onValueChange={(v) => updateFilters({ zone_id: v, site_id: 'all' })}>
            <SelectTrigger className="w-[160px]">
              <SelectValue placeholder="All Zones" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Zones</SelectItem>
              {zones.map(z => (
                <SelectItem key={z.id} value={z.id}>{z.zone_name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}

        <Select value={siteFilter} onValueChange={(value) => updateFilters({ site_id: value })}>
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="All Sites" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Sites</SelectItem>
            {filteredSites.map(s => (
              <SelectItem key={s.id} value={s.id}>{s.site_name}</SelectItem>
            ))}
          </SelectContent>
        </Select>

        <div className="flex items-center gap-2">
          <input
            type="date"
            value={dateFrom}
            onChange={e => updateFilters({ date_from: e.target.value, date_mode: 'custom' })}
            className="h-9 px-3 text-sm border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-slate-400"
            placeholder="From"
          />
          <span className="text-slate-400 text-sm">–</span>
          <input
            type="date"
            value={dateTo}
            onChange={e => updateFilters({ date_from: dateFrom, date_to: e.target.value, date_mode: 'custom' })}
            className="h-9 px-3 text-sm border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-slate-400"
            placeholder="To"
          />
        </div>

        {(hasActiveFilters || dateFrom || dateTo) && (
          <Button variant="ghost" onClick={() => setFilters({ ...FILTER_DEFAULTS, date_mode: 'all' })} className="text-gray-500">
            Clear Filters
          </Button>
        )}
      </div>

      <p className="text-sm text-slate-500" aria-live="polite">
        {dateFrom === defaultDateFrom() && !dateTo ? 'Showing last 30 days' : !dateFrom && !dateTo ? 'Showing all dates' : 'Showing selected dates'}
        {logsQuery.isFetching && !logsQuery.isLoading && ' Updating...'}
      </p>

      {/* Content */}
      {logsQuery.isLoading ? (
        <div className="space-y-3" role="status" aria-label="Loading daily logs">
          {Array.from({ length: 10 }, (_, index) => (
            <Card key={index} aria-hidden="true">
              <CardContent className="py-4 px-5 min-h-[112px] sm:min-h-[80px]">
                <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                  <div className="flex-1 min-w-0">
                    <Skeleton className="h-6 w-2/3" />
                    <Skeleton className="h-5 w-5/6 mt-1" />
                  </div>
                  <Skeleton className="h-5 w-36 shrink-0" />
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : logsQuery.isError ? (
        <Card><CardContent className="py-12 text-center text-red-600" role="alert">
          <p>{logsQuery.error?.response?.data?.detail || 'Failed to load daily logs'}</p>
          <Button variant="outline" className="mt-3" onClick={() => logsQuery.refetch()}>Retry</Button>
        </CardContent></Card>
      ) : logs.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="py-16 text-center">
            <ClipboardList className="w-12 h-12 text-slate-300 mx-auto mb-4" />
            <h3 className="text-lg font-medium text-slate-900 mb-1">No logs found</h3>
            <p className="text-slate-500 text-sm mb-4">Submit a daily log to get started</p>
            <Button
              onClick={() => navigate('/daily-logs/new')}
              className="bg-[#0F172A] hover:bg-slate-800"
            >
              <Plus className="w-4 h-4 mr-2" />
              Submit New Log
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {logs.map(log => (
            <Link className="block" key={log.id} to={`/daily-logs/${log.id}`}>
              <Card className="hover:border-slate-300 transition-colors cursor-pointer">
                <CardContent className="py-4 px-5 min-h-[112px] sm:min-h-[80px]">
                  <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                    {/* Left: site + date info */}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-semibold text-slate-900 truncate">{log.site_name || 'Unknown Site'}</p>
                        <StatusBadge status={log.overall_status} />
                        <span className={`inline-flex px-2 py-0.5 rounded text-xs font-medium border ${(LOG_STATUS[log.log_status] || LOG_STATUS.incomplete).className}`}>{(LOG_STATUS[log.log_status] || LOG_STATUS.incomplete).label}</span>
                        {log.incident_count > 0 && (
                          <span className="inline-flex items-center gap-1 text-xs text-amber-600">
                            <AlertTriangle className="w-3 h-3" />
                            {log.incident_count} incident{log.incident_count !== 1 ? 's' : ''}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-3 mt-1 text-sm text-slate-500 flex-wrap">
                        <span className="flex items-center gap-1">
                          <MapPin className="w-3.5 h-3.5" />
                          {log.zone_name || 'No zone'}
                        </span>
                        <span>{formatDate(log.log_date)}</span>
                        <span>Morning {log.morning_submitted ? '✓' : '✗'} · Evening {log.evening_submitted ? '✓' : '✗'}</span>
                        <span>{formatTime(log.submission_time)}</span>
                        {log.submitted_by_name && <span>by {log.submitted_by_name}</span>}
                      </div>
                    </div>

                    {/* Right: attendance summary */}
                    <div className="flex items-center gap-3 text-sm shrink-0">
                      <Users className="w-4 h-4 text-slate-400" />
                      <span className="font-medium text-slate-900">{log.present_count}</span>
                      <span className="text-slate-400">/ {log.total_guards} present</span>
                      {log.log_status !== 'complete' && <Button size="sm" variant="outline" onClick={e=>{e.preventDefault();navigate(`/daily-logs/new?site_id=${log.site_id}&date=${log.log_date}&shift=${log.morning_submitted?'evening':'morning'}`)}}>Complete Log</Button>}
                    </div>
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
      {!logsQuery.isLoading && !logsQuery.isError && (
        <div className="flex items-center justify-between gap-3 text-sm">
          <span className="text-slate-500">{total} logs - Page {page} of {Math.max(1, totalPages)}</span>
          <div className="flex gap-2">
            <Button variant="outline" disabled={page <= 1 || logsQuery.isFetching}
              onClick={() => setFilters({ page: String(page - 1) })}>Previous</Button>
            <Button variant="outline" disabled={page >= totalPages || logsQuery.isFetching}
              onClick={() => setFilters({ page: String(page + 1) })}>Next</Button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DailyLogsPage;
