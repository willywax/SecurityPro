import { Navigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@/context/AuthContext';
import { SMS_ROLES } from '@/constants/userRoles';
import { FlaskConical, Wallet } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import smsService from '@/services/smsService';
import { CAMPAIGN_STATUS_STYLES, MESSAGE_STATUS_STYLES } from '@/utils/sms';

/** Route guard: only admin/director/hr/zone_manager (site managers are already redirected by ProtectedRoute). */
export function SmsGate({ children }) {
  const { user } = useAuth();
  if (!SMS_ROLES.has(user?.role)) return <Navigate to="/dashboard" replace />;
  return children;
}

export const useSmsSettings = () => useQuery({
  queryKey: ['sms', 'settings'],
  queryFn: smsService.settings,
});

/** Shown whenever the backend says SMS_DRY_RUN is on: nothing reaches the provider. */
export function TestModeBanner({ dryRun }) {
  const settings = useSmsSettings();
  if (settings.data?.enabled === false) return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-amber-900" role="status">
      <p className="font-semibold">SMS sending is disabled</p>
      <p className="text-sm">Queued campaigns are paused. An administrator or director can enable SMS in Settings.</p>
    </div>
  );
  if (!dryRun) return null;
  return (
    <div className="flex items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-amber-900" role="status" data-testid="sms-test-mode">
      <FlaskConical className="w-5 h-5 mt-0.5 shrink-0" />
      <div>
        <p className="font-semibold">TEST MODE: nothing will be sent</p>
        <p className="text-sm">Messages are recorded as sent, but no SMS reaches any phone until test mode is turned off in Settings.</p>
      </div>
    </div>
  );
}

export function CampaignStatusBadge({ status }) {
  return <Badge variant="outline" className={`capitalize ${CAMPAIGN_STATUS_STYLES[status] || ''}`}>{status}</Badge>;
}

export function MessageStatusBadge({ status }) {
  return <Badge variant="outline" className={`capitalize ${MESSAGE_STATUS_STYLES[status] || ''}`}>{status}</Badge>;
}

/** Provider credit for admin/director/hr. Render it only for those roles (the endpoint is 403 otherwise). */
export function BalanceChip() {
  const { data, isLoading, isError } = useQuery({ queryKey: ['sms', 'balance'], queryFn: smsService.balance, retry: false });
  let text = 'Loading balance…';
  if (isError) text = 'Balance unavailable';
  else if (!isLoading) text = data?.dry_run ? 'Balance: test mode' : `Balance: ${Number(data?.credit_balance ?? 0).toLocaleString()} credits`;
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 text-sm text-slate-600" data-testid="sms-balance">
      <Wallet className="w-4 h-4" />{text}
    </span>
  );
}

export const formatDateTime = (value) => (value
  ? new Date(value).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  : '-');
