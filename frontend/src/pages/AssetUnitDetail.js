import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import assetUnitService from '@/services/assetUnitService';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export function UnitCodeSearch() {
  const navigate = useNavigate();
  const [code, setCode] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const search = async e => {
    e.preventDefault(); setBusy(true); setMessage('');
    try { const unit = await assetUnitService.byCode(code); navigate(`/asset-units/${unit.id}`); }
    catch (e) { setMessage([403, 404].includes(e.response?.status) ? 'Not found' : 'Could not search. Please try again.'); }
    finally { setBusy(false); }
  };
  return <form onSubmit={search} className="space-y-2">
    <div className="flex gap-2"><Input aria-label="Unit code" placeholder="Search exact unit code" value={code} onChange={e => { setCode(e.target.value); setMessage(''); }} /><Button disabled={busy || !code.trim()}>Search code</Button></div>
    {message && <p role="status">{message}</p>}
  </form>;
}

export default function AssetUnitDetail() {
  const { id } = useParams();
  const query = useQuery({ queryKey: ['asset-units', 'detail', id], queryFn: () => assetUnitService.get(id), enabled: !!id, retry: false });
  const unit = query.data;
  const generation = link => <Link className="text-blue-700 underline" to={`/asset-units/${link.id}`}>Generation {link.generation} ({link.status.replaceAll('_', ' ')})</Link>;
  return <div className="space-y-6">
    <h1 className="text-2xl font-bold">Asset unit</h1>
    <UnitCodeSearch />
    <Link className="text-blue-700 underline" to="/asset-labels">Print labels</Link>
    {id && query.isLoading && <p>Loading…</p>}
    {query.isError && <p role="alert">{[403, 404].includes(query.error.response?.status) ? 'Not found' : 'Could not load unit. Please try again.'}</p>}
    {unit && !query.isError && <>
      <section className="rounded-lg border p-4 space-y-2">
        <h2 className="font-mono text-xl font-semibold">{unit.unit_code}</h2>
        <p>{unit.item_name} · Generation {unit.generation} · {unit.status.replaceAll('_', ' ')}</p>
        <p>Store: {unit.store_name || '—'} · Condition: {unit.condition} · Size: {unit.size || '—'}</p>
        <p>Holder: {unit.holder_name || '—'} {unit.holder_type && `(${unit.holder_type})`} · Issue date: {unit.issue_date || '—'}</p>
        <p>Manufacturer serial: {unit.manufacturer_serial || '—'}</p>
      </section>
      <section className="space-y-2"><h2 className="text-lg font-semibold">Replaced-from chain</h2>
        {unit.replaces_chain?.length ? <ol className="list-decimal pl-6">{unit.replaces_chain.map(link => <li key={link.id}>{generation(link)}</li>)}</ol> : <p>No earlier generations to show.</p>}
        {unit.replaced_by && <p>Replaced by: {generation(unit.replaced_by)}</p>}
      </section>
      <section className="space-y-3"><h2 className="text-lg font-semibold">Timeline</h2>
        {!unit.events?.length && <p>No events to show.</p>}
        <ol className="space-y-3">{unit.events?.map(event => <li key={event.id} className="border-l-2 pl-4">
          <p className="font-medium">{event.event_type.replaceAll('_', ' ')} · {event.event_date || new Date(event.created_at).toLocaleString()}</p>
          <p>{event.from_status?.replaceAll('_', ' ') || '—'} → {event.to_status?.replaceAll('_', ' ') || '—'}{event.condition && ` · ${event.condition}`}</p>
          <p className="text-sm">Holder: {event.holder_name || '—'} · Store: {event.store_name || '—'} · By: {event.actor_name || '—'}{event.cross_region && ' · Cross-region issue'}</p>
          {event.notes && <p className="whitespace-pre-wrap text-sm">{event.notes}</p>}
        </li>)}</ol>
      </section>
    </>}
  </div>;
}
