import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Textarea } from '../components/ui/textarea';
import { Switch } from '../components/ui/switch';
import { Badge } from '../components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '../components/ui/table';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { EmptyState } from '../components/ui/empty-state';
import { LoadingButton } from '@/components/common/LoadingButton';
import { Loader2, Plus, Search, ShieldCheck, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import guardKitService from '@/services/guardKitService';
import inventoryService from '@/services/inventoryService';
import { useAuth } from '../context/AuthContext';

const MANAGE_ROLES = new Set(['admin', 'director', 'hr']);
const DELETE_ROLES = new Set(['admin', 'director']);

const GuardKitPage = () => {
  const { user } = useAuth();
  const canManage = MANAGE_ROLES.has(user?.role);
  const canDelete = DELETE_ROLES.has(user?.role);
  const queryClient = useQueryClient();

  const [showAddModal, setShowAddModal] = useState(false);
  const [search, setSearch] = useState('');
  const [selectedItemId, setSelectedItemId] = useState('');
  const [isRequired, setIsRequired] = useState(true);
  const [notes, setNotes] = useState('');
  const [deletingId, setDeletingId] = useState(null);

  const kitQuery = useQuery({ queryKey: ['guard-kit'], queryFn: () => guardKitService.list() });
  const inventoryQuery = useQuery({
    queryKey: ['inventory', 'guard-kit-picker'],
    queryFn: () => inventoryService.list({ status_filter: 'active' }),
    enabled: showAddModal,
  });

  const kitItems = kitQuery.data || [];
  const inventoryItems = inventoryQuery.data?.items || [];
  const kitItemIdSet = useMemo(() => new Set(kitItems.map(k => k.item_id)), [kitItems]);

  const pickerItems = useMemo(() => {
    const term = search.trim().toLowerCase();
    return inventoryItems
      .filter(i => !kitItemIdSet.has(i.id))
      .filter(i => !term || i.item_name.toLowerCase().includes(term) || i.asset_type_name?.toLowerCase().includes(term));
  }, [inventoryItems, kitItemIdSet, search]);

  const totalCount = kitItems.length;
  const requiredCount = kitItems.filter(k => k.is_required).length;
  const optionalCount = totalCount - requiredCount;

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['guard-kit'] });

  const createMutation = useMutation({
    mutationFn: (data) => guardKitService.create(data),
    onSuccess: () => {
      invalidate();
      toast.success('Kit item added');
      setShowAddModal(false);
      setSelectedItemId('');
      setIsRequired(true);
      setNotes('');
      setSearch('');
    },
    onError: (err) => toast.error(err?.response?.data?.detail || 'Failed to add kit item'),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_required }) => guardKitService.update(id, { is_required }),
    onSuccess: () => { invalidate(); toast.success('Kit item updated'); },
    onError: (err) => toast.error(err?.response?.data?.detail || 'Failed to update kit item'),
  });

  const deleteMutation = useMutation({
    mutationFn: (id) => guardKitService.delete(id),
    onSuccess: () => { invalidate(); toast.success('Kit item removed'); },
    onError: (err) => toast.error(err?.response?.data?.detail || 'Failed to remove kit item'),
    onSettled: () => setDeletingId(null),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Standard Guard Kit</h1>
          <p className="text-slate-500 text-sm mt-1">Define the standard set of assets every guard should have</p>
        </div>
        {canManage && (
          <Button className="bg-[#0F172A] hover:bg-slate-800" onClick={() => setShowAddModal(true)}>
            <Plus className="w-4 h-4 mr-2" /> Add Kit Item
          </Button>
        )}
      </div>

      <div className="grid grid-cols-3 gap-3 max-w-md">
        {[
          { label: 'Total Kit Items', value: totalCount, color: 'text-slate-900' },
          { label: 'Required', value: requiredCount, color: 'text-red-700' },
          { label: 'Optional', value: optionalCount, color: 'text-slate-600' },
        ].map(({ label, value, color }) => (
          <Card key={label}>
            <CardContent className="p-4">
              <p className="text-xs text-slate-500">{label}</p>
              <p className={`text-2xl font-bold mt-1 ${color}`}>{value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {kitQuery.isLoading ? (
        <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
      ) : kitQuery.isError ? (
        <Card><CardContent className="py-12 text-center text-red-600">Failed to load the guard kit</CardContent></Card>
      ) : kitItems.length === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          text="No kit items defined yet. Add the items every guard should be issued."
        />
      ) : (
        <div className="bg-white rounded-lg border border-slate-200 overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow className="bg-slate-50">
                <TableHead className="font-semibold">Item Name</TableHead>
                <TableHead className="font-semibold">Type</TableHead>
                <TableHead className="font-semibold text-right">Available Stock</TableHead>
                <TableHead className="font-semibold">Required</TableHead>
                {canDelete && <TableHead className="font-semibold text-right">Actions</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {kitItems.map(k => (
                <TableRow key={k.id}>
                  <TableCell className="font-medium text-slate-900">{k.item_name}</TableCell>
                  <TableCell className="text-slate-500">{k.asset_type_name || '—'}</TableCell>
                  <TableCell className="text-right">
                    <Badge className={k.available_count === 0 ? 'bg-red-100 text-red-700' : 'bg-slate-100 text-slate-700'}>
                      {k.available_count}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <Switch
                        checked={k.is_required}
                        disabled={!canManage || toggleMutation.isPending}
                        onCheckedChange={(checked) => toggleMutation.mutate({ id: k.id, is_required: checked })}
                      />
                      <Badge variant="outline" className={k.is_required ? 'bg-red-100 text-red-700 border-red-200' : 'bg-slate-100 text-slate-600 border-slate-200'}>
                        {k.is_required ? 'Required' : 'Optional'}
                      </Badge>
                    </div>
                  </TableCell>
                  {canDelete && (
                    <TableCell className="text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        className="text-red-600 hover:text-red-700 hover:bg-red-50"
                        disabled={deletingId === k.id}
                        onClick={() => {
                          if (!window.confirm(`Remove "${k.item_name}" from the guard kit?`)) return;
                          setDeletingId(k.id);
                          deleteMutation.mutate(k.id);
                        }}
                      >
                        {deletingId === k.id ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      <Dialog open={showAddModal} onOpenChange={setShowAddModal}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Add Kit Item</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400 pointer-events-none" />
              <Input
                placeholder="Search inventory items..."
                className="pl-8"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div className="border border-slate-200 rounded-lg overflow-hidden">
              <div className="max-h-52 overflow-y-auto divide-y divide-slate-50">
                {inventoryQuery.isLoading ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-4 h-4 animate-spin text-slate-400" />
                  </div>
                ) : pickerItems.length === 0 ? (
                  <p className="text-sm text-slate-400 text-center py-8">
                    {inventoryItems.length === 0 ? 'No inventory items available' : 'No matching items (or all items are already in the kit)'}
                  </p>
                ) : pickerItems.map(i => {
                  const isSelected = selectedItemId === i.id;
                  return (
                    <button
                      key={i.id}
                      type="button"
                      onClick={() => setSelectedItemId(i.id)}
                      className={`w-full flex items-center justify-between gap-3 px-3 py-2.5 text-left hover:bg-slate-50 transition-colors ${isSelected ? 'bg-blue-50 border-l-2 border-blue-500' : ''}`}
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-slate-900 truncate">{i.item_name}</p>
                        <p className="text-xs text-slate-500 truncate">{i.asset_type_name || '—'}</p>
                      </div>
                      <Badge className="shrink-0 bg-slate-100 text-slate-700 text-[10px]">
                        {i.available_count} in stock
                      </Badge>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex items-center justify-between border border-slate-200 rounded-lg px-3 py-2.5">
              <div>
                <p className="text-sm font-medium text-slate-900">Required item</p>
                <p className="text-xs text-slate-500">Guards without it are flagged as missing required kit</p>
              </div>
              <Switch checked={isRequired} onCheckedChange={setIsRequired} />
            </div>

            <div>
              <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional" rows={2} />
            </div>

            <div className="flex gap-2 pt-2">
              <LoadingButton
                className="bg-[#0F172A] hover:bg-slate-800"
                loading={createMutation.isPending}
                disabled={!selectedItemId}
                onClick={() => createMutation.mutate({ item_id: selectedItemId, is_required: isRequired, notes: notes || undefined })}
              >
                Add to Kit
              </LoadingButton>
              <Button variant="outline" onClick={() => setShowAddModal(false)}>Cancel</Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default GuardKitPage;
