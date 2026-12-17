import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/context/AuthContext';
import { useSmsSettings } from '@/components/sms/SmsBits';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import smsService from '@/services/smsService';
import { toast } from 'sonner';

function SmsSettingsForm({ initial }) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ enabled: initial.enabled, dry_run: initial.dry_run,
    sender_id: initial.sender_id || '', api_key: '', secret_key: '' });
  const setField = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  const save = useMutation({
    mutationFn: () => smsService.updateSettings(form),
    onSuccess: async () => {
      setForm((current) => ({ ...current, api_key: '', secret_key: '' }));
      await queryClient.invalidateQueries({ queryKey: ['sms'] });
      toast.success('SMS settings saved');
    },
  });
  return (
    <form onSubmit={(event) => { event.preventDefault(); save.mutate(); }} className="max-w-2xl rounded-xl border bg-white p-6 space-y-6">
      <div><h2 className="text-lg font-semibold">Beem SMS</h2>
        <p className="text-sm text-slate-500">Configure SMS for your organization. Beem requires both an API key and a secret key.</p></div>
      <fieldset disabled={save.isPending} className="space-y-5">
        <div className="flex items-center justify-between gap-4">
          <div><Label htmlFor="sms-enabled">Enable SMS sending</Label>
            <p className="text-sm text-slate-500">Turning this off pauses queued and scheduled campaigns. They resume when enabled.</p></div>
          <Switch id="sms-enabled" checked={form.enabled} onCheckedChange={(v) => setField('enabled', v)} />
        </div>
        <div className="space-y-2"><Label htmlFor="beem-api-key">API key</Label>
          <Input id="beem-api-key" type="password" autoComplete="new-password" maxLength={1000} value={form.api_key}
            placeholder={initial.api_key_set ? 'Saved — leave blank to keep' : 'Enter Beem API key'}
            onChange={(e) => setField('api_key', e.target.value)} /></div>
        <div className="space-y-2"><Label htmlFor="beem-secret-key">Secret key</Label>
          <Input id="beem-secret-key" type="password" autoComplete="new-password" maxLength={1000} value={form.secret_key}
            placeholder={initial.secret_key_set ? 'Saved — leave blank to keep' : 'Enter Beem secret key'}
            onChange={(e) => setField('secret_key', e.target.value)} />
          <p className="text-sm text-slate-500">Saved keys are encrypted and never displayed. Leave a key blank to keep its current value.</p></div>
        <div className="space-y-2"><Label htmlFor="beem-sender">Sender ID</Label>
          <Input id="beem-sender" maxLength={50} value={form.sender_id} placeholder="Your approved Beem sender ID"
            onChange={(e) => setField('sender_id', e.target.value)} /></div>
        <div className="flex items-center justify-between gap-4">
          <div><Label htmlFor="sms-test-mode">Test mode</Label>
            <p className="text-sm text-slate-500">Simulate sends without contacting Beem. Test messages are recorded as sent.</p></div>
          <Switch id="sms-test-mode" checked={form.dry_run} onCheckedChange={(v) => setField('dry_run', v)} />
        </div>
        {form.enabled && !form.dry_run && <p className="text-sm text-amber-700">Live sending is selected. Queued campaigns can send after saving, using your Beem credits.</p>}
        {save.isError && <p role="alert" className="text-sm text-red-600">{typeof save.error?.response?.data?.detail === 'string' ? save.error.response.data.detail : 'Could not save SMS settings. Please try again.'}</p>}
        <Button type="submit" disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save SMS settings'}</Button>
      </fieldset>
    </form>
  );
}

function SmsSettings() {
  const settings = useSmsSettings();
  if (settings.isLoading) return <p>Loading SMS settings…</p>;
  if (settings.isError) return <div role="alert">Could not load SMS settings. <Button variant="outline" onClick={() => settings.refetch()}>Retry</Button></div>;
  return <SmsSettingsForm initial={settings.data} />;
}

export default function SettingsPage() {
  const { user } = useAuth();
  return <div className="space-y-6 p-6"><h1 className="text-2xl font-bold">Settings</h1>
    {['admin', 'director'].includes(user?.role) ? <SmsSettings /> : <p>SMS settings are managed by an administrator or director.</p>}
  </div>;
}
