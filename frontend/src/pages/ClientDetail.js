import { useEffect, useState } from 'react';
import { useNavigate, useParams, Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Badge } from '../components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { ArrowLeft, Loader2, Save, Trash2, Edit, Building2, MapPin, Plus } from 'lucide-react';
import { toast } from 'sonner';
import clientService from '@/services/clientService';
import { formatApiError } from '@/utils/errors';

const emptyForm = { client_name: '', contact_person: '', phone_1: '', phone_2: '', email: '', billing_email: '', address: '', status: 'active', notes: '' };
const phonePattern = /^(\+255|0)[67]\d{8}$/;
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const STATUS_BADGE = {
  active: 'bg-emerald-100 text-emerald-700 border-emerald-200',
  inactive: 'bg-red-100 text-red-700 border-red-200',
  under_review: 'bg-amber-100 text-amber-700 border-amber-200',
};

const ClientDetail = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const isCreate = id === 'new' || !id;
  const [editing, setEditing] = useState(isCreate);
  const [formData, setFormData] = useState(emptyForm);
  const [errors, setErrors] = useState({});

  const clientQuery = useQuery({
    queryKey: ['client', id],
    queryFn: () => clientService.getById(id),
    enabled: !isCreate,
  });

  const sitesQuery = useQuery({
    queryKey: ['client-sites', id],
    queryFn: () => clientService.getSites(id),
    enabled: !isCreate,
  });

  useEffect(() => {
    if (clientQuery.data) {
      setFormData(clientQuery.data);
    }
  }, [clientQuery.data]);

  const updateField = (field, value) => {
    setFormData((current) => ({ ...current, [field]: value }));
    if (errors[field]) {
      setErrors((current) => ({ ...current, [field]: null }));
    }
  };

  const cleanPayload = (data) => {
    const cleaned = { ...data };
    ['email', 'billing_email', 'phone_1', 'phone_2', 'contact_person', 'address', 'notes'].forEach((f) => {
      if (cleaned[f] === '') cleaned[f] = null;
    });
    return cleaned;
  };

  const validateForm = () => {
    const nextErrors = {};
    if (!formData.client_name?.trim()) nextErrors.client_name = 'Client name is required';
    if (!formData.contact_person?.trim()) nextErrors.contact_person = 'Contact person is required';
    if (!formData.phone_1?.trim()) nextErrors.phone_1 = 'Phone 1 is required';
    if (!formData.address?.trim()) nextErrors.address = 'Address is required';
    if (!formData.status) nextErrors.status = 'Status is required';
    if (formData.phone_1 && !phonePattern.test(formData.phone_1)) nextErrors.phone_1 = 'Phone 1 must be a valid Tanzanian number (+255XXXXXXXXX or 0XXXXXXXXX)';
    if (formData.phone_2 && !phonePattern.test(formData.phone_2)) nextErrors.phone_2 = 'Phone 2 must be a valid Tanzanian number (+255XXXXXXXXX or 0XXXXXXXXX)';
    if (formData.email && !emailPattern.test(formData.email)) nextErrors.email = 'Email format is invalid';
    if (formData.billing_email && !emailPattern.test(formData.billing_email)) nextErrors.billing_email = 'Billing email format is invalid';
    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const saveMutation = useMutation({
    mutationFn: (payload) => {
      const clean = cleanPayload(payload);
      return isCreate ? clientService.create(clean) : clientService.update(id, clean);
    },
    onSuccess: (client) => {
      queryClient.invalidateQueries({ queryKey: ['clients'] });
      queryClient.setQueryData(['client', client.id], client);
      toast.success(isCreate ? 'Client created' : 'Client updated');
      navigate(`/clients/${client.id}`);
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to save client')),
  });

  const deleteMutation = useMutation({
    mutationFn: () => clientService.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['clients'] });
      toast.success('Client deleted');
      navigate('/clients');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to delete client')),
  });

  if (clientQuery.isLoading) return <div className="flex items-center justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  if (clientQuery.isError) return <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(clientQuery.error, 'Failed to load client')}</CardContent></Card>;

  const client = clientQuery.data;
  const sites = sitesQuery.data?.sites || [];
  const summary = sitesQuery.data?.summary;

  return (
    <div className="space-y-6" data-testid="client-detail-page">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Link to="/clients"><Button variant="ghost" size="icon"><ArrowLeft className="w-5 h-5" /></Button></Link>
          <div className="flex items-center gap-3">
            <div className="w-12 h-12 rounded-xl bg-blue-100 flex items-center justify-center"><Building2 className="w-6 h-6 text-blue-600" /></div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">{isCreate ? 'New Client' : client?.client_name}</h1>
              {!isCreate && client && <div className="flex items-center gap-2 mt-0.5"><span className="font-mono text-sm text-slate-500">{client.client_id}</span><Badge variant="outline">{client.status}</Badge></div>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {editing ? (
            <>
              <Button variant="outline" onClick={() => { setErrors({}); if (isCreate) navigate('/clients'); else { setFormData(client); setEditing(false); } }}>Cancel</Button>
              <Button onClick={() => { if (!validateForm()) return; saveMutation.mutate(formData); }} disabled={saveMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">{saveMutation.isPending ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Saving...</> : <><Save className="w-4 h-4 mr-2" />{isCreate ? 'Create Client' : 'Save Changes'}</>}</Button>
            </>
          ) : (
            <>
              <Button variant="outline" onClick={() => setEditing(true)}><Edit className="w-4 h-4 mr-2" />Edit</Button>
              <Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50" disabled={deleteMutation.isPending} onClick={() => deleteMutation.mutate()}>{deleteMutation.isPending ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Deleting...</> : <><Trash2 className="w-4 h-4 mr-2" />Delete</>}</Button>
            </>
          )}
        </div>
      </div>

      <Card>
        <CardHeader><CardTitle className="text-lg">Client Information</CardTitle></CardHeader>
        <CardContent>
          {editing ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2 md:col-span-2"><Label>Client Name *</Label><Input value={formData.client_name} onChange={(event) => updateField('client_name', event.target.value)} className={errors.client_name ? 'border-red-500' : ''} />{errors.client_name && <p className="text-sm text-red-500">{errors.client_name}</p>}</div>
              <div className="space-y-2"><Label>Contact Person *</Label><Input value={formData.contact_person || ''} onChange={(event) => updateField('contact_person', event.target.value)} className={errors.contact_person ? 'border-red-500' : ''} />{errors.contact_person && <p className="text-sm text-red-500">{errors.contact_person}</p>}</div>
              <div className="space-y-2"><Label>Status *</Label><Select value={formData.status} onValueChange={(value) => updateField('status', value)}><SelectTrigger className={errors.status ? 'border-red-500' : ''}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="active">Active</SelectItem><SelectItem value="inactive">Inactive</SelectItem><SelectItem value="prospect">Prospect</SelectItem></SelectContent></Select>{errors.status && <p className="text-sm text-red-500">{errors.status}</p>}</div>
              <div className="space-y-2"><Label>Phone 1 *</Label><Input value={formData.phone_1 || ''} onChange={(event) => updateField('phone_1', event.target.value)} className={errors.phone_1 ? 'border-red-500' : ''} />{errors.phone_1 && <p className="text-sm text-red-500">{errors.phone_1}</p>}</div>
              <div className="space-y-2"><Label>Phone 2</Label><Input value={formData.phone_2 || ''} onChange={(event) => updateField('phone_2', event.target.value)} className={errors.phone_2 ? 'border-red-500' : ''} />{errors.phone_2 && <p className="text-sm text-red-500">{errors.phone_2}</p>}</div>
              <div className="space-y-2"><Label>Email</Label><Input value={formData.email || ''} onChange={(event) => updateField('email', event.target.value)} className={errors.email ? 'border-red-500' : ''} />{errors.email && <p className="text-sm text-red-500">{errors.email}</p>}</div>
              <div className="space-y-2"><Label>Billing Email</Label><Input value={formData.billing_email || ''} onChange={(event) => updateField('billing_email', event.target.value)} className={errors.billing_email ? 'border-red-500' : ''} />{errors.billing_email && <p className="text-sm text-red-500">{errors.billing_email}</p>}</div>
              <div className="space-y-2 md:col-span-2"><Label>Address *</Label><Textarea value={formData.address || ''} onChange={(event) => updateField('address', event.target.value)} rows={2} className={errors.address ? 'border-red-500' : ''} />{errors.address && <p className="text-sm text-red-500">{errors.address}</p>}</div>
              <div className="space-y-2 md:col-span-2"><Label>Notes</Label><Textarea value={formData.notes || ''} onChange={(event) => updateField('notes', event.target.value)} rows={3} /></div>
            </div>
          ) : (
            <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-4">
              <div><dt className="text-sm font-medium text-slate-500">Client Name</dt><dd className="mt-1 text-sm text-slate-900 font-medium">{client?.client_name}</dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Contact Person</dt><dd className="mt-1 text-sm text-slate-900">{client?.contact_person || '-'}</dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Status</dt><dd className="mt-1"><Badge variant="outline">{client?.status}</Badge></dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Phone 1</dt><dd className="mt-1 text-sm text-slate-900">{client?.phone_1 || '-'}</dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Phone 2</dt><dd className="mt-1 text-sm text-slate-900">{client?.phone_2 || '-'}</dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Email</dt><dd className="mt-1 text-sm text-slate-900">{client?.email || '-'}</dd></div>
              <div><dt className="text-sm font-medium text-slate-500">Billing Email</dt><dd className="mt-1 text-sm text-slate-900">{client?.billing_email || '-'}</dd></div>
              <div className="sm:col-span-2"><dt className="text-sm font-medium text-slate-500">Address</dt><dd className="mt-1 text-sm text-slate-900">{client?.address || '-'}</dd></div>
              <div className="sm:col-span-2 lg:col-span-3"><dt className="text-sm font-medium text-slate-500">Notes</dt><dd className="mt-1 text-sm text-slate-900">{client?.notes || '-'}</dd></div>
            </dl>
          )}
        </CardContent>
      </Card>

      {/* Sites Section — only shown for existing clients */}
      {!isCreate && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
              <MapPin className="w-5 h-5 text-slate-500" />
              Sites
              {summary && <span className="text-sm font-normal text-slate-500">({summary.total_sites})</span>}
            </h2>
            <Link to={`/sites/new?client_id=${id}`}>
              <Button size="sm" variant="outline">
                <Plus className="w-4 h-4 mr-1" />Add Site
              </Button>
            </Link>
          </div>

          {/* Summary cards — only when sites exist */}
          {summary && summary.total_sites > 0 && (
            <div className="grid grid-cols-3 gap-4">
              {[
                { label: 'Total Sites', value: summary.total_sites, color: 'text-slate-900' },
                { label: 'Active', value: summary.active_sites, color: 'text-emerald-700' },
                { label: 'Inactive', value: summary.inactive_sites, color: 'text-red-700' },
              ].map(({ label, value, color }) => (
                <Card key={label}>
                  <CardContent className="p-4">
                    <p className="text-xs text-slate-500 uppercase tracking-wide">{label}</p>
                    <p className={`text-2xl font-bold mt-1 ${color}`}>{value}</p>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          {/* Sites table */}
          <Card>
            {sitesQuery.isLoading ? (
              <CardContent className="py-8">
                <div className="space-y-3">
                  {[1, 2, 3].map(i => (
                    <div key={i} className="h-10 bg-slate-100 rounded animate-pulse" />
                  ))}
                </div>
              </CardContent>
            ) : sites.length === 0 ? (
              <CardContent className="py-12 text-center space-y-3">
                <MapPin className="w-10 h-10 text-slate-300 mx-auto" />
                <p className="text-slate-500 font-medium">No sites for this client yet.</p>
                <Link to={`/sites/new?client_id=${id}`}>
                  <Button variant="outline" size="sm">
                    <Plus className="w-4 h-4 mr-1" />Add Site
                  </Button>
                </Link>
              </CardContent>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Site Name</TableHead>
                    <TableHead>Region</TableHead>
                    <TableHead>Zone</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Contact</TableHead>
                    <TableHead className="w-20">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sites.map((site) => (
                    <TableRow
                      key={site.id}
                      className="cursor-pointer hover:bg-slate-50"
                      onClick={() => navigate(`/sites/${site.id}`)}
                    >
                      <TableCell>
                        <Link
                          to={`/sites/${site.id}`}
                          className="text-blue-600 hover:underline font-medium"
                          onClick={e => e.stopPropagation()}
                        >
                          {site.site_name}
                        </Link>
                        <span className="ml-2 text-xs text-slate-400 font-mono">{site.site_id}</span>
                      </TableCell>
                      <TableCell className="text-slate-600">{site.region_name || '—'}</TableCell>
                      <TableCell className="text-slate-600">{site.zone_name || '—'}</TableCell>
                      <TableCell>
                        <Badge className={`capitalize ${STATUS_BADGE[site.status] || 'bg-slate-100 text-slate-600'}`}>
                          {site.status.replace('_', ' ')}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-slate-600 text-sm">
                        {site.contact_person ? (
                          <span>{site.contact_person}{site.contact_phone && <><br /><span className="text-slate-400">{site.contact_phone}</span></>}</span>
                        ) : '—'}
                      </TableCell>
                      <TableCell onClick={e => e.stopPropagation()}>
                        <Link to={`/sites/${site.id}`}>
                          <Button size="sm" variant="outline">View</Button>
                        </Link>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Card>
        </div>
      )}
    </div>
  );
};

export default ClientDetail;
