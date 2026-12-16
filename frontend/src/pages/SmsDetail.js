import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { useFilterState } from '@/hooks/useFilterState';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { ChevronLeft, ChevronRight, Download, Loader2, Play, XCircle } from 'lucide-react';
import { BackButton } from '@/components/common/BackButton';
import { LoadingButton } from '@/components/common/LoadingButton';
import smsService from '@/services/smsService';
import { formatApiError } from '@/utils/errors';
import { downloadCsv, isInProgress, toCsv } from '@/utils/sms';
import { CampaignStatusBadge, MessageStatusBadge, TestModeBanner, formatDateTime, useSmsSettings } from '@/components/sms/SmsBits';

const FILTER_DEFAULTS = { failed: '', page: '1' };
const PAGE_SIZE = 100;

const MESSAGE_CSV_COLUMNS = [
  { key: 'name', label: 'Name' },
  { key: 'recipient_type', label: 'Type' },
  { key: 'phone', label: 'Phone' },
  { key: 'status', label: 'Status' },
  { key: 'error', label: 'Error' },
  { key: 'segments', label: 'SMS parts' },
  { label: 'Sent at', value: (m) => m.sent_at || '' },
  { key: 'provider_message_id', label: 'Provider reference' },
  { key: 'rendered_text', label: 'Message' },
];

const Stat = ({ label, value, className = '' }) => (
  <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
    <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
    <p className={`text-xl font-semibold tabular-nums ${className}`}>{value}</p>
  </div>
);

const SmsDetail = () => {
  const { id } = useParams();
  const queryClient = useQueryClient();
  const { filters, setFilters, setFilter } = useFilterState(FILTER_DEFAULTS);
  const failedOnly = filters.failed === '1';
  const page = Number(filters.page);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [exporting, setExporting] = useState(false);
  const settings = useSmsSettings();

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['sms', 'campaign', id, { page, failedOnly }],
    queryFn: () => smsService.get(id, { page, page_size: PAGE_SIZE, status: failedOnly ? 'failed' : undefined }),
    placeholderData: (prev) => prev,
    refetchInterval: (query) => (isInProgress(query.state.data?.campaign) ? 10000 : false),
  });

  const onDone = (campaign, message) => {
    queryClient.invalidateQueries({ queryKey: ['sms'] });
    toast.success(message);
    return campaign;
  };
  const cancelMutation = useMutation({
    mutationFn: () => smsService.cancel(id),
    onSuccess: (c) => { setConfirmCancel(false); onDone(c, 'Campaign cancelled'); },
    onError: (e) => { setConfirmCancel(false); toast.error(formatApiError(e, 'Could not cancel the campaign')); },
  });
  const processMutation = useMutation({
    mutationFn: () => smsService.process(id),
    onSuccess: (c) => onDone(c, c.status === 'sending' ? 'Sent another batch; still sending' : 'Sending finished'),
    onError: (e) => toast.error(formatApiError(e, 'Could not continue sending')),
  });

  const exportCsv = async () => {
    setExporting(true);
    try {
      const rows = await smsService.allMessages(id, failedOnly ? { status: 'failed' } : {});
      const stamp = new Date().toISOString().slice(0, 10);
      downloadCsv(`sms-${(data?.campaign?.name || id).replace(/[^\w-]+/g, '_')}${failedOnly ? '-failed' : ''}-${stamp}.csv`,
        toCsv(rows, MESSAGE_CSV_COLUMNS));
    } catch (e) {
      toast.error(formatApiError(e, 'Export failed'));
    } finally {
      setExporting(false);
    }
  };

  if (isLoading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  }
  if (isError) {
    return (
      <div className="space-y-4">
        <BackButton to="/sms" />
        <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(error, 'Failed to load the campaign')}</CardContent></Card>
      </div>
    );
  }

  const campaign = data.campaign;
  const messages = data.messages || [];
  const counts = campaign.status_counts || {};
  const totalPages = data.total_pages || 1;
  const scheduledLater = campaign.scheduled_at && new Date(campaign.scheduled_at) > new Date();
  const canCancel = ['queued', 'draft'].includes(campaign.status) && !(counts.sent || counts.failed);
  const canContinue = campaign.status === 'sending' || (campaign.status === 'queued' && !scheduledLater);

  return (
    <div className="space-y-6" data-testid="sms-detail-page">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
        <div className="flex items-start gap-3">
          <BackButton to="/sms" label="Back to SMS" />
          <div>
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">{campaign.name}</h1>
              <CampaignStatusBadge status={campaign.status} />
            </div>
            <p className="text-slate-500 text-sm mt-1">
              Created {formatDateTime(campaign.created_at)}
              {campaign.scheduled_at && ` · Scheduled ${formatDateTime(campaign.scheduled_at)}`}
              {campaign.sent_at && ` · Finished ${formatDateTime(campaign.sent_at)}`}
              {campaign.cancelled_at && ` · Cancelled ${formatDateTime(campaign.cancelled_at)}`}
            </p>
          </div>
        </div>
        <div className="flex gap-2 flex-wrap">
          {canContinue && (
            <LoadingButton variant="outline" loading={processMutation.isPending} onClick={() => processMutation.mutate()}>
              <Play className="w-4 h-4 mr-2" />Continue sending
            </LoadingButton>
          )}
          {canCancel && (
            <Button variant="outline" className="text-red-600 border-red-200 hover:bg-red-50" onClick={() => setConfirmCancel(true)}>
              <XCircle className="w-4 h-4 mr-2" />Cancel campaign
            </Button>
          )}
        </div>
      </div>

      <TestModeBanner dryRun={settings.data?.dry_run || messages.some((m) => m.provider_message_id?.startsWith('dryrun-'))} />

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Stat label="Recipients" value={campaign.recipient_count} />
        <Stat label="Sent" value={(counts.sent || 0) + (counts.delivered || 0)} className="text-emerald-700" />
        <Stat label="Failed" value={counts.failed || 0} className="text-red-700" />
        <Stat label="Pending" value={counts.pending || 0} />
        <Stat label="SMS parts" value={campaign.segments} />
      </div>
      {campaign.provider_invalid_count > 0 && (
        <p className="text-sm text-amber-700">The provider rejected {campaign.provider_invalid_count} number(s) inside accepted batches; it does not say which ones.</p>
      )}

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Message</CardTitle></CardHeader>
        <CardContent><p className="whitespace-pre-wrap text-slate-800">{campaign.message}</p></CardContent>
      </Card>

      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-2">
          <Switch id="failed-only" checked={failedOnly} onCheckedChange={(v) => setFilters({ failed: v ? '1' : '', page: '1' })} />
          <Label htmlFor="failed-only">Failed only</Label>
        </div>
        <LoadingButton variant="outline" loading={exporting} onClick={exportCsv} disabled={!data.total}>
          <Download className="w-4 h-4 mr-2" />Export CSV
        </LoadingButton>
      </div>

      <div className="bg-white rounded-lg border border-slate-200 overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="bg-slate-50">
              <TableHead className="font-semibold">Recipient</TableHead>
              <TableHead className="font-semibold">Phone</TableHead>
              <TableHead className="font-semibold">Status</TableHead>
              <TableHead className="font-semibold">Message sent</TableHead>
              <TableHead className="font-semibold">Sent at</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {messages.length === 0 ? (
              <TableRow><TableCell colSpan={5} className="py-8 text-center text-slate-500">{failedOnly ? 'No failed messages.' : 'No messages.'}</TableCell></TableRow>
            ) : messages.map((m) => (
              <TableRow key={m.id}>
                <TableCell>
                  <p className="font-medium text-slate-900">{m.name || 'Manual number'}</p>
                  <p className="text-xs text-slate-500 capitalize">{m.recipient_type}</p>
                </TableCell>
                <TableCell className="font-mono text-sm">{m.phone}</TableCell>
                <TableCell>
                  <MessageStatusBadge status={m.status} />
                  {m.error && <p className="text-xs text-red-600 mt-1 max-w-[260px]">{m.error}</p>}
                </TableCell>
                <TableCell className="max-w-[360px] text-sm text-slate-700 whitespace-pre-wrap">{m.rendered_text}</TableCell>
                <TableCell className="text-sm text-slate-600 whitespace-nowrap">{formatDateTime(m.sent_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {totalPages > 1 && (
        <div className="flex items-center justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page - 1))} disabled={page <= 1}><ChevronLeft className="w-4 h-4" /></Button>
          <span className="text-sm text-slate-600 min-w-[100px] text-center">Page {page} of {totalPages}</span>
          <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page + 1))} disabled={page >= totalPages}><ChevronRight className="w-4 h-4" /></Button>
        </div>
      )}

      <AlertDialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Cancel this campaign?</AlertDialogTitle>
            <AlertDialogDescription>
              None of its {campaign.recipient_count} message(s) will be sent. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={cancelMutation.isPending}>Keep it</AlertDialogCancel>
            <AlertDialogAction
              className="bg-red-600 hover:bg-red-700"
              disabled={cancelMutation.isPending}
              onClick={(e) => { e.preventDefault(); cancelMutation.mutate(); }}
            >
              {cancelMutation.isPending ? 'Cancelling…' : 'Cancel campaign'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
};

export default SmsDetail;
