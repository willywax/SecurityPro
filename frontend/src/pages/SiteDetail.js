import PermissionGate from '@/components/PermissionGate';
import { usePermission } from '@/hooks/usePermission';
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import {
  ArrowLeft, Loader2, Save, Trash2, Edit, MapPin, Building2, Users, X,
  Plus, ArrowRightLeft, UserMinus, Check, ChevronsUpDown, AlertTriangle,
  Power, PowerOff, Clock,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { toast } from 'sonner';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command';
import clientService from '@/services/clientService';
import siteService from '@/services/siteService';
import regionService from '@/services/regionService';
import allocationService from '@/services/allocationService';
import dailyLogService from '@/services/dailyLogService';
import { formatApiError } from '@/utils/errors';
import { useAuth } from '@/context/AuthContext';
import { SiteGuardLeave, useSiteLeave, useOnLeavePickerRows, useAllocationLeave, DisabledGuardRow } from '@/components/leave/SiteLeave';
import { useTanzaniaToday } from '@/components/leave/useLeave';
import { useDebounce } from '@/hooks/useDebounce';
import { dateLabel } from '@/utils/leave';
import { localToday } from '@/utils/localDate';

const emptyForm = { client_id: '', region_id: '', site_name: '', region: '', district: '', ward: '', address: '', contact_person: '', contact_phone: '', status: 'active', notes: '' };
const phonePattern = /^(\+255|0)[67]\d{8}$/;
const formatDate = (v) => (v ? new Date(v).toLocaleDateString() : '-');

const blankAssign = () => ({ guard: null, start_date: localToday(), notes: '' });

const APPROVER_ROLES = new Set(['admin', 'director', 'manager']);

const SiteDetail = () => {
  const { isSiteManager } = usePermission();
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const isCreate = id === 'new' || !id;
  const [editing, setEditing] = useState(isCreate);
  const [formData, setFormData] = useState(emptyForm);
  const [errors, setErrors] = useState({});

  const isApprover = user && APPROVER_ROLES.has(user.role);

  // Assign modal
  const [showAssignModal, setShowAssignModal] = useState(false);
  const [assignForm, setAssignForm] = useState(blankAssign);
  const [guardSearch, setGuardSearch] = useState('');
  const guardTerm = useDebounce(guardSearch.trim());
  // Validation or server error of the open assign/transfer/remove dialog
  const [formError, setFormError] = useState('');
  const today = useTanzaniaToday();

  // Transfer modal
  const [transferTarget, setTransferTarget] = useState(null);
  const [transferForm, setTransferForm] = useState({ to_site: null, transfer_date: '', reason: '' });
  const [siteSearch, setSiteSearch] = useState('');
  const siteTerm = useDebounce(siteSearch.trim());

  // Remove confirm
  const [removeTarget, setRemoveTarget] = useState(null);
  const [lastDay, setLastDay] = useState('');
  const removeUpcoming = removeTarget?.start_date > today;

  // Deactivation modals
  const [showRequestModal, setShowRequestModal] = useState(false);
  const [requestReason, setRequestReason] = useState('');
  const [showApproveModal, setShowApproveModal] = useState(false);
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState('');

  // Client combobox
  const [clientComboOpen, setClientComboOpen] = useState(false);
  const [clientSearch, setClientSearch] = useState('');
  const [selectedClientLabel, setSelectedClientLabel] = useState('');

  const clientSearchQuery = useQuery({
    queryKey: ['clients', 'search', clientSearch],
    queryFn: () => clientService.getAll({ page: 1, page_size: 100, search: clientSearch.trim() || undefined }),
    enabled: clientComboOpen,
    staleTime: 30000,
  });
  const searchedClients = clientSearchQuery.data?.data || [];
  const regionsQuery = useQuery({ queryKey: ['regions', 'site-form'], enabled: !isSiteManager, queryFn: () => regionService.getAll({ status_filter: 'active' }) });
  const regions = Array.isArray(regionsQuery.data) ? regionsQuery.data : regionsQuery.data?.data || [];
  const regionPlaceholder = regionsQuery.isLoading ? 'Loading regions...' : regionsQuery.isError ? 'Failed to load regions' : regions.length === 0 ? 'No active regions available' : 'Select region';
  const siteQuery = useQuery({ queryKey: ['site', id], queryFn: () => siteService.getById(id), enabled: !isCreate });
  const guardsQuery = useQuery({ queryKey: ['site', id, 'guards'], queryFn: () => allocationService.getSiteGuards(id, { include_upcoming: isSiteManager ? undefined : true }), enabled: !isCreate });
  const dailyLogsQuery = useQuery({ queryKey: ['site', id, 'daily-logs'], queryFn: () => dailyLogService.getSiteLogs(id), enabled: !isCreate });
  const availableGuardsQuery = useQuery({
    queryKey: ['available-guards', guardTerm, assignForm.start_date],
    queryFn: () => allocationService.getAvailableGuards({ search: guardTerm || undefined, start_date: assignForm.start_date }),
    enabled: showAssignModal && !!assignForm.start_date,
    staleTime: 0,
    placeholderData: (previous) => previous,
  });
  const siteLeave = useSiteLeave((guardsQuery.data || []).map(g => g.employee_id), !isCreate && !isSiteManager);
  const onLeavePickerQuery = useOnLeavePickerRows({ search: guardTerm, enabled: showAssignModal && !isSiteManager });
  const allocationLeave = useAllocationLeave(!isCreate && !isSiteManager);
  const transferSitesQuery = useQuery({
    queryKey: ['sites', 'transfer-search', siteTerm],
    queryFn: () => siteService.getAll({ page: 1, page_size: 50, search: siteTerm || undefined, status_filter: 'active' }),
    enabled: !!transferTarget,
    staleTime: 0,
    placeholderData: (previous) => previous,
  });

  useEffect(() => {
    if (siteQuery.data) {
      setFormData(siteQuery.data);
      if (siteQuery.data.client_name) {
        setSelectedClientLabel(siteQuery.data.client_name);
      }
    }
  }, [siteQuery.data]);

  const updateField = (field, value) => {
    setFormData((current) => ({ ...current, [field]: value }));
    if (errors[field]) setErrors((current) => ({ ...current, [field]: null }));
  };

  const validateForm = () => {
    const nextErrors = {};
    if (!formData.client_id) nextErrors.client_id = 'Client is required';
    if (!formData.site_name?.trim()) nextErrors.site_name = 'Site name is required';
    if (!formData.status) nextErrors.status = 'Status is required';
    if (formData.contact_phone && !phonePattern.test(formData.contact_phone)) {
      nextErrors.contact_phone = 'Contact phone must be a valid Tanzanian number (+255XXXXXXXXX or 0XXXXXXXXX)';
    }
    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const normalizePayload = (data) => ({
    client_id: data.client_id,
    site_name: data.site_name?.trim(),
    region_id: data.region_id || null,
    region: data.region?.trim() || null,
    district: data.district?.trim() || null,
    ward: data.ward?.trim() || null,
    address: data.address?.trim() || null,
    contact_person: data.contact_person?.trim() || null,
    contact_phone: data.contact_phone?.trim() || null,
    status: data.status,
    notes: data.notes?.trim() || null,
  });

  const invalidateSite = () => {
    queryClient.invalidateQueries({ queryKey: ['site', id] });
    queryClient.invalidateQueries({ queryKey: ['sites'] });
    queryClient.invalidateQueries({ queryKey: ['notifications'] });
  };

  const saveMutation = useMutation({
    mutationFn: (payload) => (isCreate ? siteService.create(payload) : siteService.update(id, payload)),
    onSuccess: (site) => {
      queryClient.invalidateQueries({ queryKey: ['sites'] });
      queryClient.setQueryData(['site', site.id], site);
      toast.success(isCreate ? 'Site created' : 'Site updated');
      navigate(`/sites/${site.id}`);
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to save site')),
  });

  const deleteMutation = useMutation({
    mutationFn: () => siteService.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sites'] });
      toast.success('Site deleted');
      navigate('/sites');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to delete site')),
  });

  const closeAssign = () => { setShowAssignModal(false); setGuardSearch(''); setAssignForm(blankAssign()); setFormError(''); };
  const openTransfer = (alloc) => {
    const today = localToday();
    setTransferTarget(alloc);
    setTransferForm({ to_site: null, transfer_date: alloc.start_date > today ? alloc.start_date : today, reason: '' });
    setSiteSearch('');
    setFormError('');
  };
  const openRemove = (alloc) => { setRemoveTarget(alloc); setLastDay(''); setFormError(''); };

  // Drops cached copies nobody is showing: with refetchOnMount off, invalidating them alone would leave the
  // destination site, Allocations and employee pages stale when they are opened next.
  const refreshAllocations = (employeeId, toSiteId) => [
    ['site', id, 'guards'], ...(toSiteId ? [['site', toSiteId, 'guards']] : []), ['available-guards'], ['allocations'], ['employees'],
    ['employee', employeeId], ['duty-roster'], ['site-guards'],
  ].forEach((queryKey) => {
    queryClient.removeQueries({ queryKey, type: 'inactive' });
    queryClient.invalidateQueries({ queryKey });
  });

  const assignMutation = useMutation({
    mutationFn: (payload) => allocationService.allocateGuard(id, payload),
    onSuccess: (_, payload) => {
      refreshAllocations(payload.employee_id);
      closeAssign();
      toast.success('Guard assigned to site');
    },
    onError: (error) => setFormError(formatApiError(error, 'Failed to assign guard')),
  });

  const transferMutation = useMutation({
    mutationFn: ({ empId, payload }) => allocationService.transferGuard(empId, payload),
    onSuccess: (_, { empId, payload }) => {
      refreshAllocations(empId, payload.to_site_id);
      setTransferTarget(null);
      toast.success('Guard transferred');
    },
    onError: (error) => setFormError(formatApiError(error, 'Failed to transfer guard')),
  });

  const removeMutation = useMutation({
    mutationFn: ({ empId, endDate }) => allocationService.deallocateGuard(id, empId, endDate),
    onSuccess: (_, { empId }) => {
      refreshAllocations(empId);
      setRemoveTarget(null);
      toast.success('Guard removed from site');
    },
    onError: (error) => setFormError(formatApiError(error, 'Failed to remove guard')),
  });

  const submitAssign = () => {
    if (!assignForm.guard) { setFormError('Select a guard'); return; }
    if (!assignForm.start_date) { setFormError('Start date is required'); return; }
    setFormError('');
    assignMutation.mutate({ employee_id: assignForm.guard.id, start_date: assignForm.start_date, notes: assignForm.notes || null });
  };
  const submitTransfer = () => {
    const { to_site, transfer_date, reason } = transferForm;
    if (!to_site) { setFormError('Select a destination site'); return; }
    if (!transfer_date) { setFormError('Transfer date is required'); return; }
    if (transfer_date < transferTarget.start_date) { setFormError(`Transfer date cannot be before ${dateLabel(transferTarget.start_date, true)}`); return; }
    if (!reason.trim()) { setFormError('Reason is required'); return; }
    setFormError('');
    transferMutation.mutate({ empId: transferTarget.employee_id, payload: { to_site_id: to_site.id, transfer_date, reason: reason.trim() } });
  };
  const submitRemove = () => {
    if (lastDay && lastDay < removeTarget.start_date) { setFormError(`Last day cannot be before ${dateLabel(removeTarget.start_date, true)}`); return; }
    setFormError('');
    removeMutation.mutate({ empId: removeTarget.employee_id, endDate: lastDay });
  };

  // Deactivation mutations
  const requestDeactivationMutation = useMutation({
    mutationFn: () => siteService.requestDeactivation(id, requestReason),
    onSuccess: () => {
      invalidateSite();
      setShowRequestModal(false);
      setRequestReason('');
      toast.success('Deactivation request sent to approvers');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to request deactivation')),
  });

  const approveDeactivationMutation = useMutation({
    mutationFn: () => siteService.approveDeactivation(id),
    onSuccess: () => {
      invalidateSite();
      queryClient.invalidateQueries({ queryKey: ['site', id, 'guards'] });
      ['duty-roster', 'site-guards'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      setShowApproveModal(false);
      toast.success('Site deactivated and guards deallocated');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to approve deactivation')),
  });

  const rejectDeactivationMutation = useMutation({
    mutationFn: () => siteService.rejectDeactivation(id, rejectReason),
    onSuccess: () => {
      invalidateSite();
      setShowRejectModal(false);
      setRejectReason('');
      toast.success('Deactivation request rejected');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to reject deactivation')),
  });

  const reactivateMutation = useMutation({
    mutationFn: () => siteService.reactivate(id),
    onSuccess: () => {
      invalidateSite();
      toast.success('Site reactivated');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to reactivate site')),
  });

  if (siteQuery.isLoading) return <div className="flex items-center justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  if (siteQuery.isError) return <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(siteQuery.error, 'Failed to load site')}</CardContent></Card>;

  const site = siteQuery.data;
  // The server refuses inactive destinations and those awaiting deactivation.
  const transferSites = (transferSitesQuery.data?.data || []).filter(s => s.id !== id && s.deactivation_status !== 'pending_approval');
  const allocatedCount = (guardsQuery.data || []).filter(g => g.start_date <= today).length;
  const availableGuards = availableGuardsQuery.data || [];
  const inSiteRegion = (g) => !!site?.region_name && g.region_name === site.region_name && g.zone_name === site.zone_name;
  const guardGroups = [
    { label: `This site's region: ${site?.region_name || ''}`, guards: availableGuards.filter(inSiteRegion) },
    { label: 'Other regions', guards: availableGuards.filter(g => !inSiteRegion(g)) },
  ];
  const unavailableOnLeave = (onLeavePickerQuery.data || []).filter(e => allocationLeave(e.id, assignForm.start_date).blocked && !availableGuards.some(g => g.id === e.id));
  const isInactive = site?.status === 'inactive';
  const isPending = site?.deactivation_status === 'pending_approval';

  const infoForm = (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div className="space-y-2 md:col-span-2">
        <Label>Client</Label>
        <Popover open={clientComboOpen} onOpenChange={setClientComboOpen}>
          {/* Gate must wrap the trigger: asChild passes its click handler to the direct child. */}
          <PermissionGate module="sites" action="edit"><PopoverTrigger asChild>
            <Button
              type="button"
              variant="outline"
              className={cn('w-full justify-between font-normal', !formData.client_id && 'text-slate-500', errors.client_id ? 'border-red-500' : '')}
            >
              <span className="truncate">{formData.client_id ? selectedClientLabel || 'Selected' : 'Search clients...'}</span>
              <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
            </Button>
          </PopoverTrigger></PermissionGate>
          <PopoverContent className="w-[--radix-popover-trigger-width] p-0" align="start">
            <Command>
              <CommandInput
                placeholder="Search by name or code..."
                value={clientSearch}
                onValueChange={setClientSearch}
              />
              <CommandList>
                {clientSearchQuery.isLoading ? (
                  <CommandEmpty>Loading...</CommandEmpty>
                ) : searchedClients.length === 0 ? (
                  <CommandEmpty>No clients found</CommandEmpty>
                ) : (
                  <CommandGroup>
                    {searchedClients.map((c) => (
                      <CommandItem
                        key={c.id}
                        value={`${c.client_name} ${c.client_id || ''}`}
                        onSelect={() => {
                          updateField('client_id', c.id);
                          setSelectedClientLabel(`${c.client_name}${c.client_id ? ` (${c.client_id})` : ''}`);
                          setClientComboOpen(false);
                          setClientSearch('');
                        }}
                      >
                        <Check className={cn('mr-2 h-4 w-4 shrink-0', formData.client_id === c.id ? 'opacity-100' : 'opacity-0')} />
                        <div className="min-w-0">
                          <p className="text-sm font-medium truncate">{c.client_name}</p>
                          {c.client_id && <p className="text-xs text-slate-500">{c.client_id}</p>}
                        </div>
                      </CommandItem>
                    ))}
                  </CommandGroup>
                )}
              </CommandList>
            </Command>
          </PopoverContent>
        </Popover>
        {errors.client_id && <p className="text-sm text-red-500">{errors.client_id}</p>}
      </div>
      <div className="space-y-2 md:col-span-2"><Label>Site Name</Label><Input value={formData.site_name} onChange={(e) => updateField('site_name', e.target.value)} className={errors.site_name ? 'border-red-500' : ''} />{errors.site_name && <p className="text-sm text-red-500">{errors.site_name}</p>}</div>
      <div className="space-y-2"><Label>Status</Label><Select value={formData.status} onValueChange={(v) => updateField('status', v)}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent><SelectItem value="active">Active</SelectItem><SelectItem value="inactive">Inactive</SelectItem></SelectContent></Select></div>
      <div className="space-y-2"><Label>Region</Label><Select value={formData.region_id || ''} onValueChange={(v) => updateField('region_id', v)}><SelectTrigger disabled={regions.length === 0}><SelectValue placeholder={regionPlaceholder} /></SelectTrigger><SelectContent>{regions.map((r) => <SelectItem key={r.id} value={r.id}>{r.region_name} ({r.zone_name})</SelectItem>)}</SelectContent></Select></div>
      <div className="space-y-2"><Label>District</Label><Input value={formData.district || ''} onChange={(e) => updateField('district', e.target.value)} /></div>
      <div className="space-y-2"><Label>Ward</Label><Input value={formData.ward || ''} onChange={(e) => updateField('ward', e.target.value)} /></div>
      <div className="space-y-2"><Label>Contact Person</Label><Input value={formData.contact_person || ''} onChange={(e) => updateField('contact_person', e.target.value)} /></div>
      <div className="space-y-2"><Label>Contact Phone</Label><Input value={formData.contact_phone || ''} onChange={(e) => updateField('contact_phone', e.target.value)} className={errors.contact_phone ? 'border-red-500' : ''} />{errors.contact_phone && <p className="text-sm text-red-500">{errors.contact_phone}</p>}</div>
      <div className="space-y-2 md:col-span-2"><Label>Address</Label><Textarea value={formData.address || ''} onChange={(e) => updateField('address', e.target.value)} rows={2} /></div>
      <div className="space-y-2 md:col-span-2"><Label>Notes</Label><Textarea value={formData.notes || ''} onChange={(e) => updateField('notes', e.target.value)} rows={3} /></div>
    </div>
  );

  return (
    <div className="space-y-6" data-testid="site-detail-page">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Link to="/sites"><Button variant="ghost" size="icon"><ArrowLeft className="w-5 h-5" /></Button></Link>
          <div className="flex items-center gap-3">
            <div className="w-12 h-12 rounded-xl bg-emerald-100 flex items-center justify-center"><MapPin className="w-6 h-6 text-emerald-600" /></div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">{isCreate ? 'New Site' : site?.site_name}</h1>
              {!isCreate && site && (
                <div className="flex items-center gap-2 mt-0.5">
                  <span className="font-mono text-sm text-slate-500">{site.site_id}</span>
                  <Badge variant="outline" className={isInactive ? 'bg-red-50 text-red-700 border-red-200' : ''}>{site.status}</Badge>
                  {!isInactive && (
                    <Badge variant="outline" className="bg-blue-50 text-blue-700 border-blue-200">
                      <Users className="w-3 h-3 mr-1" />{allocatedCount} guard{allocatedCount !== 1 ? 's' : ''}
                    </Badge>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {!isCreate && !editing && !isInactive && !isPending && (
            <PermissionGate module="sites" action="edit"><Button
              variant="outline"
              className="text-amber-700 border-amber-300 hover:bg-amber-50"
              onClick={() => setShowRequestModal(true)}
            >
              <PowerOff className="w-4 h-4 mr-2" />Request Deactivation
            </Button></PermissionGate>
          )}
          {!isCreate && !editing && isInactive && isApprover && (
            <PermissionGate module="sites" action="edit"><Button
              variant="outline"
              className="text-emerald-700 border-emerald-300 hover:bg-emerald-50"
              disabled={reactivateMutation.isPending}
              onClick={() => reactivateMutation.mutate()}
            >
              {reactivateMutation.isPending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Power className="w-4 h-4 mr-2" />}
              Reactivate
            </Button></PermissionGate>
          )}
          {editing ? (
            <>
              <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => { setErrors({}); if (isCreate) navigate('/sites'); else { setFormData(site); setEditing(false); } }}>Cancel</Button></PermissionGate>
              <PermissionGate module="sites" action="edit"><Button onClick={() => { if (!validateForm()) return; saveMutation.mutate(normalizePayload(formData)); }} disabled={saveMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                {saveMutation.isPending ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Saving...</> : <><Save className="w-4 h-4 mr-2" />{isCreate ? 'Create Site' : 'Save Changes'}</>}
              </Button></PermissionGate>
            </>
          ) : (
            <>
              <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => setEditing(true)}><Edit className="w-4 h-4 mr-2" />Edit</Button></PermissionGate>
              <PermissionGate module="sites" action="edit"><Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50" onClick={() => deleteMutation.mutate()}><Trash2 className="w-4 h-4 mr-2" />Delete</Button></PermissionGate>
            </>
          )}
        </div>
      </div>

      {/* Status banners */}
      {!isCreate && isInactive && (
        <div className="flex items-center gap-3 p-4 bg-red-50 border border-red-200 rounded-lg">
          <PowerOff className="w-5 h-5 text-red-600 flex-shrink-0" />
          <div className="flex-1">
            <p className="text-sm font-semibold text-red-800">Site Inactive</p>
            {site?.deactivation_reason && (
              <p className="text-xs text-red-600 mt-0.5">Reason: {site.deactivation_reason}</p>
            )}
          </div>
        </div>
      )}

      {!isCreate && isPending && (
        <div className="flex items-center justify-between gap-3 p-4 bg-amber-50 border border-amber-200 rounded-lg">
          <div className="flex items-center gap-3">
            <Clock className="w-5 h-5 text-amber-600 flex-shrink-0" />
            <div>
              <p className="text-sm font-semibold text-amber-800">⏳ Deactivation Pending Approval</p>
              {site?.deactivation_reason && (
                <p className="text-xs text-amber-700 mt-0.5">Reason: {site.deactivation_reason}</p>
              )}
            </div>
          </div>
          {isApprover && (
            <div className="flex gap-2">
              <PermissionGate module="sites" action="edit"><Button
                size="sm"
                className="bg-red-600 hover:bg-red-700 text-white"
                onClick={() => setShowApproveModal(true)}
              >
                Approve
              </Button></PermissionGate>
              <PermissionGate module="sites" action="edit"><Button
                size="sm"
                variant="outline"
                onClick={() => setShowRejectModal(true)}
              >
                Reject
              </Button></PermissionGate>
            </div>
          )}
        </div>
      )}

      {!isCreate && !isCreate && site?.client_name && (
        <div className="flex items-center gap-2 p-3 bg-blue-50 rounded-lg border border-blue-100">
          <Building2 className="w-4 h-4 text-blue-600 flex-shrink-0" />
          <span className="text-sm text-blue-700">Client: <span className="font-medium">{site.client_name}</span></span>
          <Link to={`/clients/${site.client_id}`} className="ml-auto text-sm text-blue-600 hover:underline">View Client →</Link>
        </div>
      )}

      {isCreate ? (
        <Card>
          <CardHeader><CardTitle className="text-lg">Site Information</CardTitle></CardHeader>
          <CardContent>{infoForm}</CardContent>
        </Card>
      ) : (
        <Tabs defaultValue="info" className="w-full">
          <TabsList className="w-full justify-start border-b border-slate-200 bg-transparent p-0 h-auto">
            <TabsTrigger value="info" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3">
              <MapPin className="w-4 h-4 mr-2" />Info
            </TabsTrigger>
            <TabsTrigger value="guards" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3">
              <Users className="w-4 h-4 mr-2" />Guards
              {allocatedCount > 0 && <span className="ml-1.5 text-xs bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded-full">{allocatedCount}</span>}
            </TabsTrigger>
            <TabsTrigger value="daily-logs" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3">
              <Clock className="w-4 h-4 mr-2" />Daily Logs
            </TabsTrigger>
          </TabsList>

          <TabsContent value="info" className="mt-6">
            <Card>
              <CardHeader><CardTitle className="text-lg">Site Information</CardTitle></CardHeader>
              <CardContent>
                {editing ? (
                  <>
                    {infoForm}
                    <div className="flex gap-2 mt-4">
                      <PermissionGate module="sites" action="edit"><Button onClick={() => { if (!validateForm()) return; saveMutation.mutate(normalizePayload(formData)); }} disabled={saveMutation.isPending} className="bg-[#0F172A] hover:bg-slate-800">
                        {saveMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Save className="w-4 h-4 mr-2" />}Save
                      </Button></PermissionGate>
                      <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => { setErrors({}); setFormData(site); setEditing(false); }}>Cancel</Button></PermissionGate>
                    </div>
                  </>
                ) : (
                  <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-4">
                    <div><dt className="text-sm font-medium text-slate-500">Site Name</dt><dd className="mt-1 text-sm text-slate-900 font-medium">{site?.site_name}</dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">Status</dt><dd className="mt-1"><Badge variant="outline" className={isInactive ? 'bg-red-50 text-red-700 border-red-200' : ''}>{site?.status}</Badge></dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">Region</dt><dd className="mt-1 text-sm text-slate-900">{site?.region_name || site?.region || '-'}{site?.zone_name ? <span className="text-slate-400 text-xs ml-1">({site.zone_name})</span> : null}</dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">District</dt><dd className="mt-1 text-sm text-slate-900">{site?.district || '-'}</dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">Ward</dt><dd className="mt-1 text-sm text-slate-900">{site?.ward || '-'}</dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">Contact Person</dt><dd className="mt-1 text-sm text-slate-900">{site?.contact_person || '-'}</dd></div>
                    <div><dt className="text-sm font-medium text-slate-500">Contact Phone</dt><dd className="mt-1 text-sm text-slate-900">{site?.contact_phone || '-'}</dd></div>
                    <div className="sm:col-span-2"><dt className="text-sm font-medium text-slate-500">Address</dt><dd className="mt-1 text-sm text-slate-900">{site?.address || '-'}</dd></div>
                    <div className="sm:col-span-2 lg:col-span-3"><dt className="text-sm font-medium text-slate-500">Notes</dt><dd className="mt-1 text-sm text-slate-900">{site?.notes || '-'}</dd></div>
                  </dl>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="guards" className="mt-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold text-slate-900">Allocated Guards</h3>
              {!isInactive && (
                <PermissionGate module="sites" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" onClick={() => setShowAssignModal(true)}>
                  <Plus className="w-4 h-4 mr-2" />Assign Guard
                </Button></PermissionGate>
              )}
            </div>
            {guardsQuery.isLoading ? (
              <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
            ) : !guardsQuery.data?.length ? (
              <Card><CardContent className="py-12 text-center text-slate-500">No guards currently allocated to this site</CardContent></Card>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 border-b border-slate-200">
                    <tr>
                      <th className="text-left px-4 py-3 font-medium text-slate-600">Guard</th>
                      <th className="hidden text-left px-4 py-3 font-medium text-slate-600 sm:table-cell">Guard No</th>
                      <th className="hidden text-left px-4 py-3 font-medium text-slate-600 sm:table-cell">Phone</th>
                      <th className="hidden text-left px-4 py-3 font-medium text-slate-600 sm:table-cell">Start date</th>
                      {!isInactive && <th className="text-right px-4 py-3 font-medium text-slate-600">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {guardsQuery.data.map((alloc) => {
                      const leave = siteLeave.byEmployee.get(alloc.employee_id);
                      const leaveNote = leave ? '' : allocationLeave(alloc.employee_id, today).label;
                      const upcoming = alloc.start_date > today;
                      return (
                      <tr key={alloc.id} className={leave ? 'bg-slate-50/60' : 'hover:bg-slate-50'} data-on-leave={leave ? 'true' : undefined}>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            {alloc.photo_url ? (
                              <img src={alloc.photo_url} alt="" className="w-8 h-8 rounded-full object-cover border border-slate-200" />
                            ) : (
                              <div className="w-8 h-8 rounded-full bg-slate-200 flex items-center justify-center text-xs font-semibold text-slate-600">
                                {alloc.employee_name?.[0]}
                              </div>
                            )}
                            <div className={leave ? 'opacity-90' : ''}>
                              <Link to={`/employees/${alloc.employee_id}`} className={`font-medium hover:underline ${leave ? 'text-slate-500' : 'text-slate-900'}`}>{alloc.employee_name}</Link>
                              <p className="text-xs text-slate-500 sm:hidden">{[alloc.guard_no, alloc.phone].filter(Boolean).join(' · ')}<br />From {dateLabel(alloc.start_date, true)}</p>
                              {upcoming && <Badge variant="outline" className="border-blue-200 sm:ml-2 bg-blue-50 text-blue-800">Starts {dateLabel(alloc.start_date)}</Badge>}
                              {alloc.end_date && <Badge variant="outline" className="border-amber-200 sm:ml-2 bg-amber-50 text-amber-800">Last day {dateLabel(alloc.end_date)}</Badge>}
                              {leave && <SiteGuardLeave state={leave} siteId={id} />}
                              {leaveNote && <p className="mt-1 text-xs text-slate-500">{leaveNote}</p>}
                            </div>
                          </div>
                        </td>
                        <td className="hidden px-4 py-3 font-mono text-xs text-slate-600 sm:table-cell">{alloc.guard_no || '-'}</td>
                        <td className="hidden px-4 py-3 text-slate-600 sm:table-cell">{alloc.phone || '-'}</td>
                        <td className="hidden px-4 py-3 whitespace-nowrap text-slate-600 sm:table-cell">{dateLabel(alloc.start_date, true)}</td>
                        {!isInactive && (
                          <td className="px-4 py-3">
                            <div className="flex flex-col items-stretch justify-end gap-2 sm:flex-row sm:items-center">
                              {alloc.status === 'active' && <PermissionGate module="sites" action="edit"><Button variant="outline" size="sm" onClick={() => openTransfer(alloc)}>
                                <ArrowRightLeft className="w-3 h-3 mr-1" />Transfer
                              </Button></PermissionGate>}
                              {alloc.status === 'active' && <PermissionGate module="sites" action="edit"><Button variant="outline" size="sm" className="text-red-600 hover:text-red-700 hover:bg-red-50 border-red-200" onClick={() => openRemove(alloc)}>
                                <UserMinus className="w-3 h-3 mr-1" />{upcoming ? 'Cancel' : 'Remove'}
                              </Button></PermissionGate>}
                            </div>
                          </td>
                        )}
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </TabsContent>
          <TabsContent value="daily-logs" className="mt-6">
            <div className="flex justify-between items-center mb-4"><h3 className="font-semibold">Daily Logs</h3><Link to={`/events?site_id=${id}`}><Button size="sm" variant="outline">Create Event</Button></Link><Link to={`/daily-logs/new?site_id=${id}`}><Button size="sm">Submit Log</Button></Link></div>
            {dailyLogsQuery.isLoading ? <Loader2 className="animate-spin mx-auto my-10" /> : !dailyLogsQuery.data?.length ? <Card><CardContent className="py-10 text-center text-slate-500">No daily logs for this site.</CardContent></Card> : <div className="space-y-2">{dailyLogsQuery.data.map(log => {
              const incomplete = log.log_status !== 'complete';
              return <Card key={log.id} className={incomplete ? 'border-amber-300 bg-amber-50' : ''}><CardContent className="py-3 flex items-center justify-between"><Link to={`/daily-logs/${log.id}`} className="font-medium hover:underline">{formatDate(log.log_date)}</Link><span className={incomplete?'text-amber-700 text-sm':'text-emerald-700 text-sm'}>Morning {log.morning_submitted?'✓':'✗'} · Evening {log.evening_submitted?'✓':'✗'}</span>{incomplete?<Link to={`/daily-logs/new?site_id=${id}&date=${log.log_date}&shift=${log.morning_submitted?'evening':'morning'}`}><Button size="sm" variant="outline">Complete Log</Button></Link>:<Badge className="bg-emerald-100 text-emerald-700">Complete</Badge>}</CardContent></Card>;
            })}</div>}
          </TabsContent>
        </Tabs>
      )}

      {/* ─── Request Deactivation Modal ─── */}
      {showRequestModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-lg">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg text-amber-700">Request Site Deactivation</CardTitle>
                <button onClick={() => { setShowRequestModal(false); setRequestReason(''); }}>
                  <X className="w-5 h-5 text-slate-400 hover:text-slate-700" />
                </button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-start gap-3 p-3 bg-amber-50 border border-amber-200 rounded-lg">
                <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
                <div className="text-sm text-amber-800">
                  <p className="font-medium">This will require MD/Admin approval.</p>
                  {allocatedCount > 0 && (
                    <p className="mt-1">Upon approval, <strong>{allocatedCount} allocated guard{allocatedCount !== 1 ? 's' : ''}</strong> will be removed from this site.</p>
                  )}
                </div>
              </div>
              {allocatedCount > 0 && guardsQuery.data?.length > 0 && (
                <div className="border rounded-lg divide-y divide-slate-100 max-h-36 overflow-y-auto">
                  {guardsQuery.data.map(g => (
                    <div key={g.id} className="px-3 py-2 text-sm text-slate-700 flex items-center gap-2">
                      <Users className="w-3 h-3 text-slate-400" />
                      {g.employee_name}
                      {g.guard_no && <span className="text-xs text-slate-400 font-mono">({g.guard_no})</span>}
                    </div>
                  ))}
                </div>
              )}
              <div className="space-y-1">
                <Label>Reason <span className="text-red-500">*</span> <span className="text-xs text-slate-400">(min 20 characters)</span></Label>
                <Textarea
                  rows={3}
                  value={requestReason}
                  onChange={e => setRequestReason(e.target.value)}
                  placeholder="Explain why this site should be deactivated..."
                />
                <p className={`text-xs ${requestReason.length < 20 ? 'text-slate-400' : 'text-emerald-600'}`}>
                  {requestReason.length}/20 characters minimum
                </p>
              </div>
              <div className="flex gap-2 pt-1">
                <PermissionGate module="sites" action="edit"><Button
                  className="bg-amber-600 hover:bg-amber-700 text-white"
                  disabled={requestReason.length < 20 || requestDeactivationMutation.isPending}
                  onClick={() => requestDeactivationMutation.mutate()}
                >
                  {requestDeactivationMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <PowerOff className="w-4 h-4 mr-2" />}
                  Send Request
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => { setShowRequestModal(false); setRequestReason(''); }}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* ─── Approve Deactivation Modal ─── */}
      {showApproveModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg text-red-700">Approve Deactivation</CardTitle>
                <button onClick={() => setShowApproveModal(false)}>
                  <X className="w-5 h-5 text-slate-400 hover:text-slate-700" />
                </button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <dl className="text-sm space-y-2">
                <div className="flex gap-2">
                  <dt className="font-medium text-slate-500 w-24 flex-shrink-0">Site:</dt>
                  <dd className="text-slate-900">{site?.site_name}</dd>
                </div>
                <div className="flex gap-2">
                  <dt className="font-medium text-slate-500 w-24 flex-shrink-0">Reason:</dt>
                  <dd className="text-slate-900">{site?.deactivation_reason}</dd>
                </div>
                <div className="flex gap-2">
                  <dt className="font-medium text-slate-500 w-24 flex-shrink-0">Requested:</dt>
                  <dd className="text-slate-900">{formatDate(site?.deactivation_requested_at)}</dd>
                </div>
              </dl>
              {allocatedCount > 0 && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-800">
                  <p className="font-medium">⚠ This will immediately deallocate {allocatedCount} guard{allocatedCount !== 1 ? 's' : ''} from this site.</p>
                </div>
              )}
              <div className="flex gap-2 pt-1">
                <PermissionGate module="sites" action="edit"><Button
                  className="bg-red-600 hover:bg-red-700 text-white"
                  disabled={approveDeactivationMutation.isPending}
                  onClick={() => approveDeactivationMutation.mutate()}
                >
                  {approveDeactivationMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <PowerOff className="w-4 h-4 mr-2" />}
                  Approve Deactivation
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => setShowApproveModal(false)}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* ─── Reject Deactivation Modal ─── */}
      {showRejectModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg">Reject Deactivation</CardTitle>
                <button onClick={() => { setShowRejectModal(false); setRejectReason(''); }}>
                  <X className="w-5 h-5 text-slate-400 hover:text-slate-700" />
                </button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-slate-600">
                Reject the deactivation request for <strong>{site?.site_name}</strong>? The requester will be notified.
              </p>
              <div className="space-y-1">
                <Label>Rejection Reason <span className="text-red-500">*</span></Label>
                <Textarea
                  rows={3}
                  value={rejectReason}
                  onChange={e => setRejectReason(e.target.value)}
                  placeholder="Why is this request being rejected?"
                />
              </div>
              <div className="flex gap-2 pt-1">
                <PermissionGate module="sites" action="edit"><Button
                  variant="outline"
                  className="border-slate-300"
                  disabled={!rejectReason.trim() || rejectDeactivationMutation.isPending}
                  onClick={() => rejectDeactivationMutation.mutate()}
                >
                  {rejectDeactivationMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
                  Reject Request
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => { setShowRejectModal(false); setRejectReason(''); }}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Assign Guard Modal */}
      {showAssignModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="max-h-[calc(100vh-2rem)] w-full max-w-lg overflow-y-auto" role="dialog" aria-modal="true" aria-label="Assign guard">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg">Assign Guard to {site?.site_name}</CardTitle>
                <button type="button" aria-label="Close" onClick={closeAssign}>
                  <X className="w-5 h-5 text-slate-400 hover:text-slate-700" />
                </button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="assign-start">Start Date *</Label>
                  <Input id="assign-start" type="date" value={assignForm.start_date} onChange={e => { setAssignForm(f => ({ ...f, start_date: e.target.value })); setFormError(''); }} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="assign-notes">Notes</Label>
                  <Input id="assign-notes" value={assignForm.notes} onChange={e => setAssignForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional" />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="assign-search">Search Available Guards</Label>
                <Input id="assign-search" placeholder="Name, guard no..." value={guardSearch} onChange={e => setGuardSearch(e.target.value)} />
              </div>
              <div className="border rounded-lg overflow-hidden">
                {!assignForm.start_date ? (
                  <p className="text-sm text-slate-500 text-center py-6">Choose a start date to see available guards</p>
                ) : availableGuardsQuery.isPending ? (
                  <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>
                ) : availableGuardsQuery.isError ? (
                  <p role="alert" className="text-sm text-red-600 text-center py-6">{formatApiError(availableGuardsQuery.error, 'Failed to load available guards')}</p>
                ) : !availableGuards.length && !unavailableOnLeave.length ? (
                  <p className="text-sm text-slate-500 text-center py-6">No available guards found</p>
                ) : (
                  <div className={cn('max-h-52 overflow-y-auto', availableGuardsQuery.isPlaceholderData && 'opacity-60')}>
                    {guardGroups.map(group => group.guards.length > 0 && (
                      <div key={group.label} role="group" aria-label={group.label}>
                        {guardGroups[0].guards.length > 0 && <p className="sticky top-0 z-10 border-b border-slate-100 bg-slate-50 px-4 py-1.5 text-xs font-semibold text-slate-600">{group.label}</p>}
                        <div className="divide-y divide-slate-100">
                          {group.guards.map(g => {
                            const selected = assignForm.guard?.id === g.id;
                            const { label } = allocationLeave(g.id, assignForm.start_date);
                            return (
                              <button key={g.id} type="button" aria-pressed={selected} onClick={() => { setAssignForm(f => ({ ...f, guard: g })); setFormError(''); }}
                                className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${selected ? 'bg-blue-50 border-l-2 border-blue-500' : ''}`}>
                                <div className="flex items-center justify-between gap-3">
                                  <div className="min-w-0">
                                    <p className="font-medium text-slate-900 text-sm">{g.first_name} {g.last_name}</p>
                                    <p className="text-xs text-slate-500">{[g.guard_no, g.phone_1].filter(Boolean).join(' · ')}</p>
                                    <p className="text-xs text-slate-500">{[g.region_name, g.zone_name].filter(Boolean).join(' · ') || 'No region'}</p>
                                    {label && <p className="text-xs text-amber-700">{label}</p>}
                                  </div>
                                  {selected && <span className="text-xs text-blue-600 font-medium">Selected</span>}
                                </div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    ))}
                    {unavailableOnLeave.map(e => (
                      <DisabledGuardRow key={`leave-${e.id}`} name={e.full_name} detail={[e.guard_no, e.phone_1].filter(Boolean).join(' · ')} reason={allocationLeave(e.id, assignForm.start_date).label} />
                    ))}
                  </div>
                )}
              </div>
              {assignForm.guard && <p className="text-sm text-slate-700">Selected: <span className="font-medium">{assignForm.guard.first_name} {assignForm.guard.last_name}</span></p>}
              {formError && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</p>}
              <div className="flex gap-2 pt-1">
                <PermissionGate module="sites" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" disabled={assignMutation.isPending}
                  onClick={submitAssign}>
                  {assignMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Plus className="w-4 h-4 mr-2" />}Assign
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={closeAssign}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Transfer Modal */}
      {transferTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="max-h-[calc(100vh-2rem)] w-full max-w-md overflow-y-auto" role="dialog" aria-modal="true" aria-label="Transfer guard">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg">Transfer Guard</CardTitle>
                <button type="button" aria-label="Close" onClick={() => setTransferTarget(null)}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="rounded-lg bg-slate-50 border border-slate-200 px-4 py-3 text-sm">
                <p className="font-medium text-slate-900">{transferTarget.employee_name}</p>
                <p className="text-slate-500">From: {site?.site_name}</p>
              </div>
              <div className="space-y-1">
                <Label htmlFor="transfer-search">Search Destination Site</Label>
                <Input id="transfer-search" placeholder="Site name..." value={siteSearch} onChange={e => setSiteSearch(e.target.value)} />
              </div>
              <div className="border rounded-lg overflow-hidden">
                {transferSitesQuery.isPending ? (
                  <div className="flex justify-center py-4"><Loader2 className="w-4 h-4 animate-spin" /></div>
                ) : transferSitesQuery.isError ? (
                  <p role="alert" className="text-sm text-red-600 text-center py-4">{formatApiError(transferSitesQuery.error, 'Failed to load sites')}</p>
                ) : !transferSites.length ? (
                  <p className="text-sm text-slate-500 text-center py-4">No sites found</p>
                ) : (
                  <div className={cn('divide-y divide-slate-100 max-h-44 overflow-y-auto', transferSitesQuery.isPlaceholderData && 'opacity-60')}>
                    {transferSites.map(s => (
                      <button key={s.id} type="button" aria-pressed={transferForm.to_site?.id === s.id} onClick={() => { setTransferForm(f => ({ ...f, to_site: s })); setFormError(''); }}
                        className={`w-full text-left px-4 py-2.5 hover:bg-slate-50 text-sm ${transferForm.to_site?.id === s.id ? 'bg-blue-50 border-l-2 border-blue-500' : ''}`}>
                        <span className="font-medium text-slate-900">{s.site_name}</span>
                        {s.zone_name && <span className="text-slate-500 ml-2 text-xs">({s.zone_name})</span>}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {transferSitesQuery.data?.total > transferSitesQuery.data?.data.length && <p className="text-xs text-slate-500">Showing the first {transferSitesQuery.data.data.length} of {transferSitesQuery.data.total} sites. Search to find others.</p>}
              {transferForm.to_site && <p className="text-sm text-slate-700">To: <span className="font-medium">{transferForm.to_site.site_name}</span></p>}
              <div className="space-y-1">
                <Label htmlFor="transfer-date">Transfer Date * (first day at the new site)</Label>
                <Input id="transfer-date" type="date" min={transferTarget.start_date} value={transferForm.transfer_date} onChange={e => { setTransferForm(f => ({ ...f, transfer_date: e.target.value })); setFormError(''); }} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="transfer-reason">Reason *</Label>
                <Input id="transfer-reason" value={transferForm.reason} onChange={e => { setTransferForm(f => ({ ...f, reason: e.target.value })); setFormError(''); }} placeholder="Reason for transfer" />
              </div>
              {formError && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</p>}
              <div className="flex gap-2 pt-1">
                <PermissionGate module="sites" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" disabled={transferMutation.isPending}
                  onClick={submitTransfer}>
                  {transferMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <ArrowRightLeft className="w-4 h-4 mr-2" />}Transfer
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => setTransferTarget(null)}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Remove Confirm */}
      {removeTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="max-h-[calc(100vh-2rem)] w-full max-w-sm overflow-y-auto" role="dialog" aria-modal="true" aria-label="Remove guard">
            <CardHeader className="pb-3"><CardTitle className="text-base">{removeUpcoming ? 'Cancel Allocation' : 'Remove Guard from Site'}</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              {removeUpcoming ? (
                <p className="text-sm text-slate-600"><span className="font-medium">{removeTarget.employee_name}</span> has not started at <span className="font-medium">{site?.site_name}</span> yet (starts {dateLabel(removeTarget.start_date, true)}). The allocation will be cancelled.</p>
              ) : (
                <>
                  <p className="text-sm text-slate-600">Remove <span className="font-medium">{removeTarget.employee_name}</span> from <span className="font-medium">{site?.site_name}</span>?</p>
                  <div className="space-y-1">
                    <Label htmlFor="remove-last-day">Last day on site (optional)</Label>
                    <Input id="remove-last-day" type="date" min={removeTarget.start_date} value={lastDay} onChange={e => { setLastDay(e.target.value); setFormError(''); }} />
                    <p className="text-xs text-slate-500">{lastDay > today ? `They stay at this site until ${dateLabel(lastDay, true)}.` : 'Leave empty to remove them today.'}</p>
                  </div>
                </>
              )}
              {formError && <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</p>}
              <div className="flex gap-2">
                <PermissionGate module="sites" action="edit"><Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50 border-red-200" disabled={removeMutation.isPending} onClick={submitRemove}>
                  {removeMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <UserMinus className="w-4 h-4 mr-2" />}{removeUpcoming ? 'Cancel allocation' : 'Remove'}
                </Button></PermissionGate>
                <PermissionGate module="sites" action="edit"><Button variant="outline" onClick={() => setRemoveTarget(null)}>{removeUpcoming ? 'Keep' : 'Cancel'}</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
};

export default SiteDetail;
