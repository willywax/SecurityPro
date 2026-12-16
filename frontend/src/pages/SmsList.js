import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useFilterState } from '@/hooks/useFilterState';
import { useAuth } from '@/context/AuthContext';
import { SMS_BALANCE_ROLES } from '@/constants/userRoles';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Card, CardContent } from '@/components/ui/card';
import { Search, Plus, ChevronLeft, ChevronRight, MessageSquare, Loader2 } from 'lucide-react';
import smsService from '@/services/smsService';
import { formatApiError } from '@/utils/errors';
import { isInProgress } from '@/utils/sms';
import { BalanceChip, CampaignStatusBadge, TestModeBanner, formatDateTime, useSmsSettings } from '@/components/sms/SmsBits';

const FILTER_DEFAULTS = { search: '', status: 'all', from: '', to: '', page: '1' };
const STATUSES = ['queued', 'sending', 'sent', 'partial', 'failed', 'cancelled'];
const PAGE_SIZE = 25;

// Date inputs are local calendar days; send the local day boundaries as instants.
const dayStart = (d) => (d ? new Date(`${d}T00:00:00`).toISOString() : undefined);
const dayEnd = (d) => (d ? new Date(`${d}T23:59:59.999`).toISOString() : undefined);

const SmsList = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { filters, setFilters, setFilter, clearFilters, hasActiveFilters } = useFilterState(FILTER_DEFAULTS);
  const page = Number(filters.page);
  const [debouncedSearch, setDebouncedSearch] = useState(filters.search);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(filters.search), 300);
    return () => window.clearTimeout(timer);
  }, [filters.search]);

  const settings = useSmsSettings();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['sms', 'campaigns', { page, search: debouncedSearch, status: filters.status, from: filters.from, to: filters.to }],
    queryFn: () => smsService.list({
      page,
      page_size: PAGE_SIZE,
      search: debouncedSearch || undefined,
      status: filters.status !== 'all' ? filters.status : undefined,
      date_from: dayStart(filters.from),
      date_to: dayEnd(filters.to),
    }),
    placeholderData: (prev) => prev,
    // Keep counts moving while something is being sent.
    refetchInterval: (query) => ((query.state.data?.campaigns || []).some(isInProgress) ? 10000 : false),
  });

  const campaigns = data?.campaigns || [];
  const total = data?.total || 0;
  const totalPages = data?.total_pages || 1;

  return (
    <div className="space-y-6" data-testid="sms-page">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">SMS</h1>
          <p className="text-slate-500 text-sm mt-1">Bulk SMS to guards, staff and clients</p>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          {SMS_BALANCE_ROLES.has(user?.role) && <BalanceChip />}
          <Link to="/sms/new"><Button className="bg-[#0F172A] hover:bg-slate-800"><Plus className="w-4 h-4 mr-2" />New SMS</Button></Link>
        </div>
      </div>

      <TestModeBanner dryRun={settings.data?.dry_run} />

      <div className="flex flex-col lg:flex-row gap-3 lg:items-end">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <Input value={filters.search} onChange={(e) => setFilters({ search: e.target.value, page: '1' })} className="pl-9" placeholder="Search name or message" />
        </div>
        <Select value={filters.status} onValueChange={(value) => setFilters({ status: value, page: '1' })}>
          <SelectTrigger className="w-full lg:w-[170px]"><SelectValue placeholder="All statuses" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            {STATUSES.map((s) => <SelectItem key={s} value={s} className="capitalize">{s}</SelectItem>)}
          </SelectContent>
        </Select>
        <label className="text-sm text-slate-600 flex items-center gap-2">From
          <Input type="date" value={filters.from} max={filters.to || undefined} onChange={(e) => setFilters({ from: e.target.value, page: '1' })} className="w-[160px]" />
        </label>
        <label className="text-sm text-slate-600 flex items-center gap-2">To
          <Input type="date" value={filters.to} min={filters.from || undefined} onChange={(e) => setFilters({ to: e.target.value, page: '1' })} className="w-[160px]" />
        </label>
        {hasActiveFilters && <Button variant="ghost" onClick={clearFilters} className="text-gray-500">Clear Filters</Button>}
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>
      ) : isError ? (
        <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(error, 'Failed to load SMS campaigns')}</CardContent></Card>
      ) : campaigns.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="py-12 text-center">
            <MessageSquare className="w-12 h-12 text-slate-300 mx-auto mb-4" />
            <h3 className="text-lg font-medium text-slate-900 mb-1">No SMS campaigns found</h3>
            <p className="text-slate-500 text-sm mb-4">{hasActiveFilters ? 'Try adjusting your filters.' : 'Send your first bulk SMS.'}</p>
            <Link to="/sms/new"><Button className="bg-[#0F172A] hover:bg-slate-800"><Plus className="w-4 h-4 mr-2" />New SMS</Button></Link>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="bg-white rounded-lg border border-slate-200 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow className="bg-slate-50">
                  <TableHead className="font-semibold">Campaign</TableHead>
                  <TableHead className="font-semibold">Status</TableHead>
                  <TableHead className="font-semibold text-right">Recipients</TableHead>
                  <TableHead className="font-semibold text-right">Sent</TableHead>
                  <TableHead className="font-semibold text-right">Failed</TableHead>
                  <TableHead className="font-semibold">Created</TableHead>
                  <TableHead className="font-semibold">Scheduled / sent</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {campaigns.map((c) => (
                  <TableRow key={c.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => navigate(`/sms/${c.id}`)} data-testid="sms-row">
                    <TableCell className="max-w-[320px]">
                      <p className="font-medium text-slate-900 truncate">{c.name}</p>
                      <p className="text-xs text-slate-500 truncate">{c.message}</p>
                    </TableCell>
                    <TableCell><CampaignStatusBadge status={c.status} /></TableCell>
                    <TableCell className="text-right tabular-nums">{c.recipient_count}</TableCell>
                    <TableCell className="text-right tabular-nums text-emerald-700">{(c.status_counts?.sent || 0) + (c.status_counts?.delivered || 0)}</TableCell>
                    <TableCell className="text-right tabular-nums text-red-700">{c.status_counts?.failed || 0}</TableCell>
                    <TableCell className="text-sm text-slate-600 whitespace-nowrap">{formatDateTime(c.created_at)}</TableCell>
                    <TableCell className="text-sm text-slate-600 whitespace-nowrap">
                      {c.sent_at ? formatDateTime(c.sent_at) : c.scheduled_at ? `Scheduled ${formatDateTime(c.scheduled_at)}` : '-'}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {totalPages > 1 && (
            <div className="flex items-center justify-between">
              <p className="text-sm text-slate-500">Showing {(page - 1) * PAGE_SIZE + 1} to {Math.min(page * PAGE_SIZE, total)} of {total} campaigns</p>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page - 1))} disabled={page <= 1}><ChevronLeft className="w-4 h-4" /></Button>
                <span className="text-sm text-slate-600 min-w-[100px] text-center">Page {page} of {totalPages}</span>
                <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page + 1))} disabled={page >= totalPages}><ChevronRight className="w-4 h-4" /></Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default SmsList;
