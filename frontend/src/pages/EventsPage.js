import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent } from '@/components/ui/card';
import { useFilterState } from '@/hooks/useFilterState';
import eventService from '@/services/eventService';
import siteService from '@/services/siteService';
import { formatApiError } from '@/utils/errors';

export default function EventsPage() {
  const [params] = useSearchParams();
  const queryClient = useQueryClient();
  const { filters, setFilter } = useFilterState({ site_id: '', page: '1' });
  const page = Number(filters.page);
  const siteFilter = filters.site_id;
  const setPage = (update) => setFilter('page', String(update(page)));
  const [form, setForm] = useState({ site_id: params.get('site_id') || '', title: '', description: '',
    event_date: new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Dar_es_Salaam' }).format(new Date()) });
  const sites = useQuery({ queryKey: ['sites', 'event-options'], queryFn: () => siteService.getOptions() });
  const events = useQuery({ queryKey: ['events', { page, site_id: siteFilter }],
    queryFn: () => eventService.getAll({ page, page_size: 25, site_id: siteFilter || undefined }) });
  const save = useMutation({
    mutationFn: () => eventService.create(form), retry: false,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['events'] });
      setForm(f => ({ ...f, title: '', description: '' }));
      toast.success('Event created');
    },
    onError: error => toast.error(formatApiError(error, 'Failed to create event')),
  });
  return <div className="space-y-6">
    <h1 className="text-2xl font-bold">Events</h1>
    <Card><CardContent className="pt-6">
      <form className="grid gap-4 md:grid-cols-2" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
        <label className="space-y-1">Site<select required className="block w-full border rounded p-2" value={form.site_id}
          onChange={e => setForm(f => ({ ...f, site_id: e.target.value }))}>
          <option value="">Select site</option>
          {(sites.data || []).map(site => <option key={site.id} value={site.id}>{site.site_name}</option>)}
        </select></label>
        <label>Date<Input required type="date" value={form.event_date} onChange={e => setForm(f => ({ ...f, event_date: e.target.value }))} /></label>
        <label className="md:col-span-2">Title<Input required maxLength={200} value={form.title} onChange={e => setForm(f => ({ ...f, title: e.target.value }))} /></label>
        <label className="md:col-span-2">Description<Textarea required maxLength={10000} value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))} /></label>
        <Button disabled={save.isPending || sites.isLoading || sites.isError}>{save.isPending ? 'Saving...' : 'Create Event'}</Button>
      </form>
      {sites.isError && <p role="alert">Could not load sites.</p>}
    </CardContent></Card>
    {events.isLoading ? <p>Loading events...</p> : events.isError ? <p role="alert">Could not load events.</p>
      : <div className="space-y-3">{(events.data?.data || []).map(event => <Card key={event.id}><CardContent className="pt-4">
        <h2 className="font-semibold">{event.title}</h2>
        <p className="text-sm text-slate-500">{sites.data?.find(s => s.id === event.site_id)?.site_name} · {event.event_date} · {event.status}</p>
        <p className="mt-2 whitespace-pre-wrap">{event.description}</p>
      </CardContent></Card>)}{!events.data?.total && <p>No events found.</p>}</div>}
    <div className="flex items-center gap-3">
      <Button variant="outline" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</Button>
      <span>Page {page} of {Math.max(1, events.data?.totalPages || 1)}</span>
      <Button variant="outline" disabled={page >= (events.data?.totalPages || 1)} onClick={() => setPage(p => p + 1)}>Next</Button>
    </div>
  </div>;
}
