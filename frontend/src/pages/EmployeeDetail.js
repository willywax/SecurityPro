import PermissionGate from '@/components/PermissionGate';
import { usePermission } from '@/hooks/usePermission';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Badge } from '../components/ui/badge';
import { Progress } from '../components/ui/progress';
import { EmptyState } from '../components/ui/empty-state';
import { LoadingButton } from '@/components/common/LoadingButton';
import UnitHandlingList, { buildUnitPayload, unitProblem } from '@/components/employees/UnitHandlingList';
import HeldUnitsTable from '@/components/employees/HeldUnitsTable';
import IssueUnitsPanel from '@/components/employees/IssueUnitsPanel';
import { localDate } from '@/utils/localDate';
import { UNIT_ISSUE_ROLES, UNIT_ABSCOND_ROLES } from '@/constants/userRoles';
import { AlertTriangle, ArrowLeft, ArrowRightLeft, CalendarDays, Camera, CheckCircle, CreditCard, Download, Eye, File, FileText, Heart, Loader2, MapPin, Package, Printer, Plus, Save, Search, ShieldCheck, Trash2, Upload, User, Users, X, XCircle } from 'lucide-react';
import { toast } from 'sonner';
import employeeService from '@/services/employeeService';
import { useAuth } from '../context/AuthContext';
import allocationService from '@/services/allocationService';
import storageService from '@/services/storageService';
import regionService from '@/services/regionService';
import { API_BASE_URL } from '@/lib/api';
import { formatTZS } from '@/utils/currency';
import { formatApiError } from '@/utils/errors';
import { formatFileSize } from '@/utils/fileSize';
import { LabeledInputField, LabeledSelectField, LabeledTextareaField } from '@/components/forms/labeled-fields';
import { ID_TYPE_OPTIONS, RELATIONSHIP_OPTIONS } from '@/constants/contactOptions';
import EmploymentTimeline from '@/components/employees/EmploymentTimeline';
import { EmployeeLeaveBanner, EmployeeLeaveTab, OffboardLeaveWarning } from '@/components/leave/EmployeeLeave';
import { LEAVE_ROLES } from '@/utils/leave';
import { invalidateLeave } from '@/components/leave/useLeave';
import ProfileCompletionWidget, { getTabCompletionPercent, TabStatusIcon } from '@/components/employees/ProfileCompletionWidget';

const statusColors = {
  active: 'bg-emerald-100 text-emerald-700 border-emerald-200',
  inactive: 'bg-slate-100 text-slate-700 border-slate-200',
  terminated: 'bg-red-100 text-red-700 border-red-200',
  on_leave: 'bg-amber-100 text-amber-700 border-amber-200',
  resigned: 'bg-slate-100 text-slate-600 border-slate-200',
  absconded: 'bg-orange-100 text-orange-700 border-orange-200',
  rehired: 'bg-blue-100 text-blue-700 border-blue-200',
};

const statusLabels = {
  active: 'Active',
  inactive: 'Inactive',
  terminated: 'Terminated',
  on_leave: 'On Leave',
  resigned: 'Resigned',
  absconded: 'Absconded',
  rehired: 'Rehired',
};

const DEPARTURE_REASON_OPTIONS = [
  { value: 'resigned', label: 'Resigned' },
  { value: 'terminated', label: 'Terminated' },
  { value: 'contract_expired', label: 'Contract Expired' },
  { value: 'absconded', label: 'Absconded' },
  { value: 'other', label: 'Other' },
];

const formatDate = (value) => (value ? new Date(value).toLocaleDateString() : '-');
const TANZANIA_PHONE_REGEX = /^(\+255|0)[67]\d{8}$/;
const NO_REGION_VALUE = 'no_region';
const DEFAULT_REFEREE_FORM = { full_name: '', referee_relationship: '', phone_number: '', alternate_phone: '', id_type: '', id_number: '', occupation: '', address: '', notes: '' };
const DEFAULT_KIN_FORM = { full_name: '', kin_relationship: '', phone_1: '', phone_2: '', id_type: '', id_number: '', occupation: '', address: '', notes: '' };
const RELATIONSHIP_LABELS = Object.fromEntries(RELATIONSHIP_OPTIONS.map((option) => [option.value, option.label]));
const ID_TYPE_LABELS = Object.fromEntries(ID_TYPE_OPTIONS.map((option) => [option.value, option.label]));
const resolveMediaUrl = (url) => {
  if (!url) return null;
  return url.startsWith('http') ? url : `${API_BASE_URL}${url}`;
};

const Section = ({ loading, items, emptyText, render }) => {
  if (loading) {
    return <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin" /></div>;
  }
  if (!items?.length) {
    return <Card><CardContent className="py-12 text-center text-slate-500">{emptyText}</CardContent></Card>;
  }
  return <div className="space-y-3">{items.map(render)}</div>;
};

const validateRefereeForm = (form) => {
  const errors = {};
  if (!form.full_name.trim()) errors.full_name = 'Full name is required';
  if (!form.referee_relationship) errors.referee_relationship = 'Relationship is required';
  if (!form.phone_number.trim()) errors.phone_number = 'Phone number is required';
  else if (!TANZANIA_PHONE_REGEX.test(form.phone_number.trim())) errors.phone_number = 'Use a valid Tanzanian phone number';
  if (form.alternate_phone && !TANZANIA_PHONE_REGEX.test(form.alternate_phone.trim())) errors.alternate_phone = 'Use a valid Tanzanian phone number';
  if (!form.id_type) errors.id_type = 'ID type is required';
  if (!form.id_number.trim()) errors.id_number = 'ID number is required';
  if (!form.occupation.trim()) errors.occupation = 'Occupation is required';
  if (!form.address.trim()) errors.address = 'Address is required';
  return errors;
};

const validateKinForm = (form) => {
  const errors = {};
  if (!form.full_name.trim()) errors.full_name = 'Full name is required';
  if (!form.kin_relationship) errors.kin_relationship = 'Relationship is required';
  if (!form.phone_1.trim()) errors.phone_1 = 'Phone number is required';
  else if (!TANZANIA_PHONE_REGEX.test(form.phone_1.trim())) errors.phone_1 = 'Use a valid Tanzanian phone number';
  if (form.phone_2 && !TANZANIA_PHONE_REGEX.test(form.phone_2.trim())) errors.phone_2 = 'Use a valid Tanzanian phone number';
  if (!form.id_type) errors.id_type = 'ID type is required';
  if (!form.id_number.trim()) errors.id_number = 'ID number is required';
  if (!form.occupation.trim()) errors.occupation = 'Occupation is required';
  if (!form.address.trim()) errors.address = 'Address is required';
  return errors;
};

const EXTEND_ALLOWED_ROLES = new Set(['admin', 'hr', 'zone_manager']);

const EmployeeDetail = () => {
  const { isSiteManager } = usePermission();
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user: authUser } = useAuth();
  const canExtend = authUser && EXTEND_ALLOWED_ROLES.has(authUser.role);
  const canReadLeave = LEAVE_ROLES.has(authUser?.role);
  const fileInputRef = useRef(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(null);
  const [bankForm, setBankForm] = useState({ bank_name: '', bank_branch: '', account_name: '', account_number: '' });
  const [refereeForm, setRefereeForm] = useState(DEFAULT_REFEREE_FORM);
  const [refereeErrors, setRefereeErrors] = useState({});
  const [kinForm, setKinForm] = useState(DEFAULT_KIN_FORM);
  const [kinErrors, setKinErrors] = useState({});
  const DEFAULT_CONTRACT_FORM = { start_date: '', duration_months: '3', salary_amount: '', job_title_on_contract: '', workstation_site: '', probation_months: '', signed_date: '', employee_signed: false, employer_signed: false, notes: '' };
  const [showContractForm, setShowContractForm] = useState(false);
  const [renewingContractId, setRenewingContractId] = useState(null);
  const [contractForm, setContractForm] = useState(DEFAULT_CONTRACT_FORM);
  const [contractFormSaving, setContractFormSaving] = useState(false);
  const [editingContractId, setEditingContractId] = useState(null);
  const [contractEditForm, setContractEditForm] = useState({ salary_amount: '', notes: '' });
  const [contractEditSaving, setContractEditSaving] = useState(false);
  const [terminateTarget, setTerminateTarget] = useState(null);
  const [terminateForm, setTerminateForm] = useState({ termination_type: 'terminated', termination_reason: '', termination_date: '' });
  const [terminateSaving, setTerminateSaving] = useState(false);
  const [extendTarget, setExtendTarget] = useState(null);
  const [extendForm, setExtendForm] = useState({ extension_months: '3', update_salary: false, new_salary: '', notes: '' });
  const [extendSaving, setExtendSaving] = useState(false);
  const [historyForm, setHistoryForm] = useState({ employer_name: '', job_title: '', start_date: '', end_date: '', reason_for_leaving: '', notes: '' });
  const [documentForm, setDocumentForm] = useState({ document_type: '', document_name: '', notes: '', file: null });
  // GCS document state
  const [docTypeFilter, setDocTypeFilter] = useState('all');
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [uploadForm, setUploadForm] = useState({ file: null, document_type: '', title: '', notes: '' });
  const [uploadErrors, setUploadErrors] = useState({});
  const [uploadProgress, setUploadProgress] = useState(false);
  // GCS photo state
  const [photoUrl, setPhotoUrl] = useState(null);
  const [photoLoading, setPhotoLoading] = useState(false);
  const [showPhotoModal, setShowPhotoModal] = useState(false);
  // Offboard / rehire modals
  const [showOffboardModal, setShowOffboardModal] = useState(false);
  const [offboardStep, setOffboardStep] = useState(1);
  const [offboardForm, setOffboardForm] = useState({ departure_reason: '', last_working_date: '', departure_notes: '', end_active_contract: true });
  const [offboardAssetState, setOffboardAssetState] = useState({});
  const [showRehireModal, setShowRehireModal] = useState(false);
  const [rehireForm, setRehireForm] = useState({ rehire_date: '', notes: '' });
  const [showReturnModal, setShowReturnModal] = useState(false);
  // keyed by issuance_id: { action: 'skip'|'returning'|'absconded', qty: string, condition: 'good', notes: '' }
  const [returnState, setReturnState] = useState({});
  // individually tracked units (keyed by unit_id): { action: 'skip'|'returning'|'absconded', condition, notes }
  const [unitState, setUnitState] = useState({});
  const [unitDate, setUnitDate] = useState(localDate());
  const [unitStoreId, setUnitStoreId] = useState('');
  const [offboardUnitState, setOffboardUnitState] = useState({});
  const [offboardUnitDate, setOffboardUnitDate] = useState(localDate());
  const [offboardUnitStore, setOffboardUnitStore] = useState('');
  const [issueForm, setIssueForm] = useState({ item_id: '', quantity: '1', issue_condition: 'good', issue_date: new Date().toISOString().split('T')[0], expected_return_date: '', notes: '' });
  const [issueErrors, setIssueErrors] = useState({});
  const [issueSearch, setIssueSearch] = useState('');
  const [issueFilterTab, setIssueFilterTab] = useState('all'); // all|kit|other
  const [refereeSaving, setRefereeSaving] = useState(false);
  const [kinSaving, setKinSaving] = useState(false);
  const [historySaving, setHistorySaving] = useState(false);
  const [bankSaving, setBankSaving] = useState(false);
  const [deletingDocId, setDeletingDocId] = useState(null);
  const [activeTab, setActiveTab] = useState('profile');

  const employeeQuery = useQuery({ queryKey: ['employee', id], queryFn: () => employeeService.getById(id) });
  const regionsQuery = useQuery({ queryKey: ['regions', 'employee-form'], enabled: !isSiteManager, queryFn: () => regionService.getAll({ status_filter: 'active' }) });
  const regions = Array.isArray(regionsQuery.data) ? regionsQuery.data : regionsQuery.data?.data || [];
  const regionPlaceholder = regionsQuery.isLoading
    ? 'Loading regions...'
    : regionsQuery.isError
      ? 'Failed to load regions'
      : regions.length === 0
        ? 'No active regions available'
        : 'Select region';
  const bankQuery = useQuery({ queryKey: ['employee', id, 'bank-accounts'], queryFn: () => employeeService.getBankAccounts(id), enabled: !!id });
  const refereesQuery = useQuery({ queryKey: ['employee', id, 'referees'], queryFn: () => employeeService.getReferees(id), enabled: !!id });
  const kinQuery = useQuery({ queryKey: ['employee', id, 'next-of-kin'], queryFn: () => employeeService.getNextOfKin(id), enabled: !!id });
  const issuedAssetsQuery = useQuery({ queryKey: ['employee', id, 'issued-assets'], queryFn: () => employeeService.getIssuedAssets(id), enabled: !!id });
  const assetsQuery = useQuery({ queryKey: ['employee', id, 'assets'], queryFn: () => employeeService.getAssets(id), enabled: !!id });
  const assetsOverviewQuery = useQuery({ queryKey: ['employee', id, 'assets-overview'], queryFn: () => employeeService.getAssetsOverview(id), enabled: !!id });
  // Individually tracked units this guard holds (status issued). The backend is the authority on roles; this only hides controls.
  const heldUnits = assetsOverviewQuery.data?.active_units || [];
  const canIssueUnits = UNIT_ISSUE_ROLES.has(authUser?.role);
  const canAbscondUnits = UNIT_ABSCOND_ROLES.has(authUser?.role);
  const contractsQuery = useQuery({ queryKey: ['employee', id, 'contracts'], queryFn: () => employeeService.getContracts(id), enabled: !!id });
  const historyQuery = useQuery({ queryKey: ['employee', id, 'employment-history'], queryFn: () => employeeService.getEmploymentHistory(id), enabled: !!id });
  const documentsQuery = useQuery({
    queryKey: ['employee', id, 'documents'],
    queryFn: () => storageService.getEmployeeDocuments(id),
    enabled: !!id,
  });
  const periodsQuery = useQuery({
    queryKey: ['employee', id, 'employment-periods'],
    queryFn: () => employeeService.getEmploymentPeriods(id),
    enabled: !!id,
  });
  const statusHistoryQuery = useQuery({
    queryKey: ['employee', id, 'status-history'],
    queryFn: () => employeeService.getStatusHistory(id),
    enabled: !!id,
  });
  const allocationHistoryQuery = useQuery({
    queryKey: ['employee', id, 'allocation-history'],
    queryFn: () => allocationService.getEmployeeAllocationHistory(id),
    enabled: !!id && !isSiteManager,
  });
  const transferHistoryQuery = useQuery({
    queryKey: ['employee', id, 'transfer-history'],
    queryFn: () => allocationService.getEmployeeTransfers(id),
    enabled: !!id && !isSiteManager,
  });
  const completionQuery = useQuery({
    queryKey: ['employee', id, 'completion'],
    queryFn: () => employeeService.getCompletion(id),
    enabled: !!id,
  });

  useEffect(() => {
    if (employeeQuery.data) {
      if (!editing) {
        setForm(employeeQuery.data);
      }
      if (employeeQuery.data.photo_url) {
        setPhotoUrl(employeeQuery.data.photo_url);
        return;
      }
      // Load GCS photo URL if employee has a photo_path
      if (employeeQuery.data.photo_path && !photoUrl) {
        setPhotoLoading(true);
        storageService.getEmployeePhoto(id)
          .then(r => setPhotoUrl(r.photo_url))
          .catch(() => {})
          .finally(() => setPhotoLoading(false));
      }
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [employeeQuery.data]);

  const refresh = (section) => {
    queryClient.invalidateQueries({ queryKey: ['employee', id] });
    queryClient.invalidateQueries({ queryKey: ['employees'] });
    if (section) queryClient.invalidateQueries({ queryKey: ['employee', id, section] });
  };

  const updateMutation = useMutation({
    mutationFn: (payload) => employeeService.update(id, payload),
    onSuccess: (data) => {
      queryClient.setQueryData(['employee', id], data);
      refresh();
      setEditing(false);
      toast.success('Employee updated');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to update employee')),
  });

  const deleteMutation = useMutation({
    mutationFn: () => employeeService.delete(id),
    onSuccess: () => {
      refresh();
      toast.success('Employee deleted');
      navigate('/employees');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to delete employee')),
  });

  const uploadPhoto = useMutation({
    mutationFn: (file) => storageService.uploadEmployeePhoto(id, file),
    onSuccess: (data) => {
      setPhotoUrl(data.photo_url);
      refresh();
      toast.success('Photo uploaded');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to upload photo')),
  });

  const offboardMutation = useMutation({
    mutationFn: (payload) => employeeService.offboard(id, payload),
    onSuccess: (data) => {
      queryClient.setQueryData(['employee', id], data.employee);
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'employment-periods'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets-overview'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['asset-unit'] });
      // Offboarding cancels future leave and releases relief cover on the server.
      invalidateLeave(queryClient);
      refresh();
      setShowOffboardModal(false);
      setOffboardStep(1);
      setOffboardForm({ departure_reason: '', last_working_date: '', departure_notes: '', end_active_contract: true });
      setOffboardAssetState({});
      setOffboardUnitState({});
      setOffboardUnitStore('');
      toast.success('Employee offboarded');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to offboard employee')),
  });

  const rehireMutation = useMutation({
    mutationFn: (payload) => employeeService.rehire(id, payload),
    onSuccess: (data) => {
      queryClient.setQueryData(['employee', id], data);
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'employment-periods'] });
      refresh();
      setShowRehireModal(false);
      setRehireForm({ rehire_date: '', notes: '' });
      toast.success('Employee rehired');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to rehire employee')),
  });

  const bulkReturnMutation = useMutation({
    mutationFn: (payload) => employeeService.bulkReturnAssets(id, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets-overview'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'issued-assets'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      queryClient.invalidateQueries({ queryKey: ['asset-unit'] });
      setShowReturnModal(false);
      setReturnState({});
      setUnitState({});
      setUnitStoreId('');
      toast.success('Asset return processed');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to process return')),
  });

  const issueAssetMutation = useMutation({
    mutationFn: (payload) => employeeService.issueAsset(id, payload),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'assets-overview'] });
      queryClient.invalidateQueries({ queryKey: ['employee', id, 'issued-assets'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      ['asset-units', 'issuances', 'dashboard', 'store', 'stores'].forEach(key => queryClient.invalidateQueries({ queryKey: [key] }));
      queryClient.invalidateQueries({ queryKey: ['employees'] });
      setIssueForm({ item_id: '', quantity: '1', issue_condition: 'good', issue_date: new Date().toISOString().split('T')[0], expected_return_date: '', notes: '' });
      setIssueErrors({});
      setIssueSearch('');
      toast.success(`${data.item_name || 'Item'} issued to ${employee?.first_name || 'employee'}`);
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to issue asset')),
  });

  const deletePhoto = useMutation({
    mutationFn: () => storageService.deleteEmployeePhoto(id),
    onSuccess: () => {
      setPhotoUrl(null);
      setShowPhotoModal(false);
      refresh();
      toast.success('Photo removed');
    },
    onError: (error) => toast.error(formatApiError(error, 'Failed to remove photo')),
  });

  const handleRefreshPhoto = async () => {
    if (!employee?.photo_path) return;
    try {
      setPhotoLoading(true);
      const r = await storageService.getEmployeePhoto(id);
      if (r.photo_url) setPhotoUrl(r.photo_url);
    } catch (_) {
    } finally {
      setPhotoLoading(false);
    }
  };

  const employee = employeeQuery.data;
  if (employeeQuery.isLoading || !form) return <div className="flex items-center justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-slate-400" /></div>;
  if (employeeQuery.isError) return <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(employeeQuery.error, 'Failed to load employee')}</CardContent></Card>;

  const avatarSrc = resolveMediaUrl(photoUrl || employee.profile_photo);
  const removeItem = async (promise, section, message) => {
    try {
      await promise;
      refresh(section);
      toast.success(message);
    } catch (error) {
      toast.error(error?.response?.data?.detail || 'Action failed');
    }
  };

  const updateRefereeField = (field, value) => {
    setRefereeForm((current) => ({ ...current, [field]: value }));
    if (refereeErrors[field]) {
      setRefereeErrors((current) => ({ ...current, [field]: null }));
    }
  };

  const updateKinField = (field, value) => {
    setKinForm((current) => ({ ...current, [field]: value }));
    if (kinErrors[field]) {
      setKinErrors((current) => ({ ...current, [field]: null }));
    }
  };

  const submitReferee = async () => {
    const errors = validateRefereeForm(refereeForm);
    setRefereeErrors(errors);
    if (Object.keys(errors).length > 0) {
      toast.error('Please fix the referee form errors');
      return;
    }
    if (refereeSaving) return;
    setRefereeSaving(true);
    try {
      await employeeService.addReferee(id, refereeForm);
      setRefereeForm(DEFAULT_REFEREE_FORM);
      setRefereeErrors({});
      refresh('referees');
      toast.success('Referee added');
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to add referee'));
    } finally {
      setRefereeSaving(false);
    }
  };

  const submitNextOfKin = async () => {
    const errors = validateKinForm(kinForm);
    setKinErrors(errors);
    if (Object.keys(errors).length > 0) {
      toast.error('Please fix the next of kin form errors');
      return;
    }
    if (kinSaving) return;
    setKinSaving(true);
    try {
      await employeeService.addNextOfKin(id, kinForm);
      setKinForm(DEFAULT_KIN_FORM);
      setKinErrors({});
      refresh('next-of-kin');
      toast.success('Next of kin added');
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to add next of kin'));
    } finally {
      setKinSaving(false);
    }
  };

  const computeExtendedEndDate = (endDate, extensionMonths) => {
    if (!endDate || !extensionMonths || isNaN(parseInt(extensionMonths, 10))) return '';
    const d = new Date(endDate);
    d.setMonth(d.getMonth() + parseInt(extensionMonths, 10));
    return d.toISOString().split('T')[0];
  };

  // Compute end_date from start_date + duration_months
  const computeContractEndDate = (startDate, durationMonths) => {
    if (!startDate || !durationMonths) return '';
    const d = new Date(startDate);
    d.setMonth(d.getMonth() + parseInt(durationMonths, 10));
    return d.toISOString().split('T')[0];
  };

  const submitContractForm = async () => {
    if (!contractForm.start_date || !contractForm.duration_months || !contractForm.salary_amount) {
      toast.error('Start date, duration, and salary are required');
      return;
    }
    setContractFormSaving(true);
    try {
      if (renewingContractId) {
        await employeeService.renewContract(renewingContractId, contractForm);
        toast.success('Contract renewed successfully');
      } else {
        const result = await employeeService.createContract(id, contractForm);
        if (result?.warning) toast.info(result.warning);
        else toast.success('Contract created successfully');
      }
      setShowContractForm(false);
      setRenewingContractId(null);
      setContractForm(DEFAULT_CONTRACT_FORM);
      refresh('contracts');
      queryClient.invalidateQueries({ queryKey: ['employee', id] });
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to save contract'));
    } finally {
      setContractFormSaving(false);
    }
  };

  const submitContractEdit = async () => {
    setContractEditSaving(true);
    try {
      await employeeService.patchContract(editingContractId, {
        salary_amount: contractEditForm.salary_amount ? parseFloat(contractEditForm.salary_amount) : undefined,
        notes: contractEditForm.notes || null,
      });
      setEditingContractId(null);
      refresh('contracts');
      toast.success('Contract updated');
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to update contract'));
    } finally {
      setContractEditSaving(false);
    }
  };

  const submitTerminate = async () => {
    if (!terminateForm.termination_reason || terminateForm.termination_reason.trim().length < 20) {
      toast.error('Termination reason must be at least 20 characters');
      return;
    }
    setTerminateSaving(true);
    try {
      await employeeService.terminateContract(terminateTarget.id, {
        termination_type: terminateForm.termination_type,
        termination_reason: terminateForm.termination_reason,
        termination_date: terminateForm.termination_date || undefined,
      });
      setTerminateTarget(null);
      setTerminateForm({ termination_type: 'terminated', termination_reason: '', termination_date: '' });
      refresh('contracts');
      queryClient.invalidateQueries({ queryKey: ['employee', id] });
      toast.success('Contract terminated');
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to terminate contract'));
    } finally {
      setTerminateSaving(false);
    }
  };

  const submitExtend = async () => {
    const months = parseInt(extendForm.extension_months, 10);
    if (!months || months < 1 || months > 24) {
      toast.error('Extension duration must be between 1 and 24 months');
      return;
    }
    if (extendForm.update_salary && (!extendForm.new_salary || parseFloat(extendForm.new_salary) <= 0)) {
      toast.error('Please enter a valid new salary amount');
      return;
    }
    setExtendSaving(true);
    try {
      const result = await employeeService.extendContract(extendTarget.id, extendForm);
      setExtendTarget(null);
      setExtendForm({ extension_months: '3', update_salary: false, new_salary: '', notes: '' });
      refresh('contracts');
      queryClient.invalidateQueries({ queryKey: ['employee', id] });
      toast.success(`Contract extended. ${result.new_contract.contract_number} active until ${result.new_contract.end_date}`);
    } catch (error) {
      toast.error(formatApiError(error, 'Failed to extend contract'));
    } finally {
      setExtendSaving(false);
    }
  };

  const openExtend = (contract) => {
    setExtendTarget(contract);
    setExtendForm({ extension_months: '3', update_salary: false, new_salary: String(contract.salary_amount || ''), notes: '' });
  };

  const openRenew = (contract) => {
    setRenewingContractId(contract.id);
    setContractForm({
      start_date: new Date().toISOString().split('T')[0],
      duration_months: String(contract.duration_months || '3'),
      salary_amount: String(contract.salary_amount || ''),
      job_title_on_contract: contract.job_title_on_contract || '',
      workstation_site: contract.workstation_site || '',
      probation_months: String(contract.probation_months || ''),
      signed_date: '',
      employee_signed: false,
      employer_signed: false,
      notes: '',
    });
    setShowContractForm(true);
  };

  const contractStatusColors = {
    active: 'bg-emerald-100 text-emerald-700 border-emerald-200',
    expired: 'bg-slate-100 text-slate-600 border-slate-200',
    terminated: 'bg-red-100 text-red-700 border-red-200',
    mutual_termination: 'bg-orange-100 text-orange-700 border-orange-200',
    draft: 'bg-amber-100 text-amber-700 border-amber-200',
  };

  const contracts = contractsQuery.data || [];
  const activeContract = contracts.find(c => c.status === 'active');
  const historyContracts = contracts.filter(c => c.status !== 'active');

  return (
    <div className="space-y-6" data-testid="employee-detail-page">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Link to="/employees"><Button variant="ghost" size="icon"><ArrowLeft className="w-5 h-5" /></Button></Link>
          <div className="flex items-center gap-4">
            <div className="relative group">
              {avatarSrc ? (
                <button type="button" onClick={() => setShowPhotoModal(true)} className="block rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900 focus:ring-offset-2">
                  <img
                    src={avatarSrc}
                    alt={employee.full_name}
                    className="w-28 h-28 rounded-lg object-cover border border-slate-200 bg-slate-50"
                    onError={handleRefreshPhoto}
                  />
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => { if (!isSiteManager) fileInputRef.current?.click(); }}
                  className="w-28 h-28 rounded-lg flex items-center justify-center text-white text-3xl font-semibold select-none focus:outline-none focus:ring-2 focus:ring-slate-900 focus:ring-offset-2"
                  style={{ backgroundColor: `hsl(${[...employee.full_name].reduce((a, c) => a + c.charCodeAt(0), 0) % 360}, 55%, 42%)` }}
                >
                  {employee.first_name?.[0]}{employee.last_name?.[0]}
                </button>
              )}
              {(uploadPhoto.isPending || photoLoading) && (
                <div className="absolute inset-0 rounded-lg bg-black/60 flex items-center justify-center">
                  <Loader2 className="w-5 h-5 text-white animate-spin" />
                </div>
              )}
              {!isSiteManager && !uploadPhoto.isPending && !photoLoading && (
                <button type="button" onClick={() => { if (!isSiteManager) fileInputRef.current?.click(); }} className="absolute bottom-2 right-2 h-9 w-9 rounded-md bg-black/70 opacity-0 group-hover:opacity-100 flex items-center justify-center transition-opacity focus:opacity-100 focus:outline-none focus:ring-2 focus:ring-white">
                  <Camera className="w-4 h-4 text-white" />
                </button>
              )}
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) uploadPhoto.mutate(file);
                  event.target.value = '';
                }}
              />
            </div>
            <div>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900">{employee.full_name}</h1>
                <Badge variant="outline" className={`text-sm px-3 py-1 ${statusColors[employee.employment_status] || ''}`}>{statusLabels[employee.employment_status] || employee.employment_status}</Badge>
              </div>
              <p className="text-slate-500 text-sm">{employee.employee_id} {employee.guard_no && `· Guard #${employee.guard_no}`}</p>
              <p className="text-slate-500 text-sm">Employment Period {employee.total_employment_periods || 1} of {employee.total_employment_periods || 1}</p>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {editing ? (
            <>
              <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setForm(employee); setEditing(false); }}>Cancel</Button></PermissionGate>
              <PermissionGate module="hr" action="edit"><Button onClick={() => updateMutation.mutate(form)} className="bg-[#0F172A] hover:bg-slate-800">{updateMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <><Save className="w-4 h-4 mr-2" />Save</>}</Button></PermissionGate>
            </>
          ) : (
            <>
              {['active', 'rehired'].includes(employee.employment_status) && (
                <PermissionGate module="hr" action="edit"><Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50 border-red-200" onClick={() => setShowOffboardModal(true)}>
                  <XCircle className="w-4 h-4 mr-2" />Offboard
                </Button></PermissionGate>
              )}
              {['resigned', 'terminated', 'absconded', 'inactive'].includes(employee.employment_status) && (
                <PermissionGate module="hr" action="edit"><Button variant="outline" className="text-emerald-600 hover:text-emerald-700 hover:bg-emerald-50 border-emerald-200" onClick={() => setShowRehireModal(true)}>
                  <CheckCircle className="w-4 h-4 mr-2" />Rehire
                </Button></PermissionGate>
              )}
              <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setForm(employee); setEditing(true); }}>Edit</Button></PermissionGate>
              <PermissionGate module="hr" action="edit"><Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50" onClick={() => deleteMutation.mutate()}><Trash2 className="w-4 h-4 mr-2" />Delete</Button></PermissionGate>
            </>
          )}
        </div>
      </div>

      <EmployeeLeaveBanner employee={employee} />

      <ProfileCompletionWidget
        data={completionQuery.data}
        loading={completionQuery.isLoading}
        onSectionClick={(tab) => setActiveTab(tab)}
      />

      <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
        <TabsList className="w-full justify-start border-b border-slate-200 bg-transparent p-0 h-auto flex-wrap">
          <TabsTrigger value="profile" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><User className="w-4 h-4 mr-2" />Profile<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'profile')} /></TabsTrigger>
          <TabsTrigger value="history" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><FileText className="w-4 h-4 mr-2" />History</TabsTrigger>
          <TabsTrigger value="bank" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><CreditCard className="w-4 h-4 mr-2" />Bank<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'bank')} /></TabsTrigger>
          <TabsTrigger value="referees" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><Users className="w-4 h-4 mr-2" />Referees<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'referees')} /></TabsTrigger>
          <TabsTrigger value="nextofkin" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><Heart className="w-4 h-4 mr-2" />Next of Kin<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'nextofkin')} /></TabsTrigger>
          <TabsTrigger value="contracts" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><FileText className="w-4 h-4 mr-2" />Contracts<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'contracts')} /></TabsTrigger>
          <TabsTrigger value="assets" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><Package className="w-4 h-4 mr-2" />Assets<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'assets')} /></TabsTrigger>
          <TabsTrigger value="documents" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><File className="w-4 h-4 mr-2" />Documents<TabStatusIcon percent={getTabCompletionPercent(completionQuery.data?.sections, 'documents')} /></TabsTrigger>
          {!isSiteManager && <TabsTrigger value="allocation" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><MapPin className="w-4 h-4 mr-2" />Allocation</TabsTrigger>}
          {canReadLeave && employee.employee_type === 'guard' && <TabsTrigger value="leave" className="data-[state=active]:border-b-2 data-[state=active]:border-[#0F172A] data-[state=active]:bg-transparent rounded-none px-4 py-3"><CalendarDays className="w-4 h-4 mr-2" />Leave</TabsTrigger>}
        </TabsList>

        <TabsContent value="profile" className="mt-6">
          <Card>
            <CardHeader><CardTitle className="text-lg">Employee Profile</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              <div className="space-y-2 md:col-span-2 lg:col-span-3">
                <Label>Employee Type *</Label>
                <RadioGroup value={form.employee_type || 'guard'} disabled={!editing} onValueChange={(value) => setForm((current) => ({ ...current, employee_type: value }))} className="flex gap-6" data-testid="radio-employee-type">
                  <div className="flex items-center gap-2"><RadioGroupItem value="guard" id="edit_employee_type_guard" /><Label htmlFor="edit_employee_type_guard" className="font-normal">Security Guard</Label></div>
                  <div className="flex items-center gap-2"><RadioGroupItem value="staff" id="edit_employee_type_staff" /><Label htmlFor="edit_employee_type_staff" className="font-normal">Admin Staff</Label></div>
                </RadioGroup>
              </div>
              <div className="space-y-2"><Label>First Name</Label><Input value={form.first_name || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, first_name: event.target.value }))} /></div>
              <div className="space-y-2"><Label>Middle Name</Label><Input value={form.middle_name || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, middle_name: event.target.value }))} /></div>
              <div className="space-y-2"><Label>Last Name</Label><Input value={form.last_name || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, last_name: event.target.value }))} /></div>
              <div className="space-y-2"><Label>Phone</Label><Input value={form.phone_1 || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, phone_1: event.target.value }))} /></div>
              <div className="space-y-2"><Label>Email</Label><Input value={form.email || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, email: event.target.value }))} /></div>
              <div className="space-y-2"><Label>Status</Label><Input value={form.employment_status || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, employment_status: event.target.value }))} /></div>
              <div className="space-y-2">
                <Label>Region</Label>
                {editing ? (
                  <Select value={form.region_id || NO_REGION_VALUE} onValueChange={(value) => setForm((current) => ({ ...current, region_id: value === NO_REGION_VALUE ? null : value }))}>
                    <SelectTrigger disabled={regionsQuery.isLoading || regionsQuery.isError || regions.length === 0}><SelectValue placeholder={regionPlaceholder} /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NO_REGION_VALUE}>No region</SelectItem>
                      {regions.map((r) => <SelectItem key={r.id} value={r.id}>{r.region_name} ({r.zone_name})</SelectItem>)}
                    </SelectContent>
                  </Select>
                ) : (
                  <p className="text-sm text-slate-900 py-2">
                    {employee.region_name || '-'}
                    {employee.zone_name && <span className="text-slate-400 text-xs ml-1">({employee.zone_name})</span>}
                  </p>
                )}
              </div>
              <div className="space-y-2 md:col-span-2 lg:col-span-3"><Label>Address</Label><Textarea value={form.physical_address || ''} disabled={!editing} onChange={(event) => setForm((current) => ({ ...current, physical_address: event.target.value }))} rows={2} /></div>
              <div><p className="text-sm font-medium text-slate-500">Date Joined</p><p className="mt-1 text-sm text-slate-900">{formatDate(employee.hire_date)}</p></div>
              <div><p className="text-sm font-medium text-slate-500">Date Left</p><p className="mt-1 text-sm text-slate-900">{formatDate(employee.termination_date)}</p></div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="history" className="mt-6 space-y-6">
          {/* Employment timeline: periods with status changes inside */}
          <div>
            <h3 className="text-base font-semibold text-slate-900 mb-3">Employment History</h3>
            <EmploymentTimeline
              periods={periodsQuery.data || []}
              history={statusHistoryQuery.data || []}
              loading={periodsQuery.isLoading || statusHistoryQuery.isLoading}
            />
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-900 mb-3">Previous Employer History</h3>
          {editing && <Card className="mb-4">
            <CardHeader><CardTitle className="text-lg">Add History</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Input placeholder="Employer" value={historyForm.employer_name} onChange={(event) => setHistoryForm((current) => ({ ...current, employer_name: event.target.value }))} />
              <Input placeholder="Job title" value={historyForm.job_title} onChange={(event) => setHistoryForm((current) => ({ ...current, job_title: event.target.value }))} />
              <Input type="date" value={historyForm.start_date} onChange={(event) => setHistoryForm((current) => ({ ...current, start_date: event.target.value }))} />
              <Input type="date" value={historyForm.end_date} onChange={(event) => setHistoryForm((current) => ({ ...current, end_date: event.target.value }))} />
              <Textarea className="md:col-span-2" placeholder="Notes" value={historyForm.notes} onChange={(event) => setHistoryForm((current) => ({ ...current, notes: event.target.value }))} />
              <div className="md:col-span-2 flex justify-end"><PermissionGate module="hr" action="edit"><Button disabled={historySaving} onClick={async () => { if (historySaving) return; setHistorySaving(true); try { await employeeService.addEmploymentHistory(id, historyForm); setHistoryForm({ employer_name: '', job_title: '', start_date: '', end_date: '', reason_for_leaving: '', notes: '' }); refresh('employment-history'); toast.success('History added'); } catch (error) { toast.error(formatApiError(error, 'Failed to add history')); } finally { setHistorySaving(false); } }}>{historySaving ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Adding...</> : <><Plus className="w-4 h-4 mr-2" />Add</>}</Button></PermissionGate></div>
            </CardContent>
          </Card>}
          <Section loading={historyQuery.isLoading} items={historyQuery.data} emptyText="No employment history" render={(item) => (
            <Card key={item.id}><CardContent className="p-4 flex items-start justify-between"><div><p className="font-medium text-slate-900">{item.position}</p><p className="text-slate-500">{item.employer}</p></div>{editing && <PermissionGate module="hr" action="edit"><Button variant="outline" size="sm" onClick={() => removeItem(employeeService.deleteEmploymentHistory(id, item.id), 'employment-history', 'History deleted')}><Trash2 className="w-4 h-4" /></Button></PermissionGate>}</CardContent></Card>
          )} />
          </div>
        </TabsContent>

        <TabsContent value="bank" className="mt-6">
          {editing && <Card className="mb-4">
            <CardHeader><CardTitle className="text-lg">Add Bank Account</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Input placeholder="Bank name" value={bankForm.bank_name} onChange={(event) => setBankForm((current) => ({ ...current, bank_name: event.target.value }))} />
              <Input placeholder="Branch" value={bankForm.bank_branch} onChange={(event) => setBankForm((current) => ({ ...current, bank_branch: event.target.value }))} />
              <Input placeholder="Account name" value={bankForm.account_name} onChange={(event) => setBankForm((current) => ({ ...current, account_name: event.target.value }))} />
              <Input placeholder="Account number" value={bankForm.account_number} onChange={(event) => setBankForm((current) => ({ ...current, account_number: event.target.value }))} />
              <div className="md:col-span-2 flex justify-end"><PermissionGate module="hr" action="edit"><Button disabled={bankSaving} onClick={async () => { if (bankSaving) return; setBankSaving(true); try { await employeeService.addBankAccount(id, bankForm); setBankForm({ bank_name: '', bank_branch: '', account_name: '', account_number: '' }); refresh('bank-accounts'); toast.success('Bank account added'); } catch (error) { toast.error(formatApiError(error, 'Failed to add bank account')); } finally { setBankSaving(false); } }}>{bankSaving ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Adding...</> : <><Plus className="w-4 h-4 mr-2" />Add</>}</Button></PermissionGate></div>
            </CardContent>
          </Card>}
          <Section loading={bankQuery.isLoading} items={bankQuery.data} emptyText="No bank accounts" render={(item) => (
            <Card key={item.id}><CardContent className="p-4 flex items-start justify-between"><div><p className="font-medium text-slate-900">{item.bank_name}</p><p className="text-slate-500">{item.account_name} · {item.account_number}</p></div>{editing && <PermissionGate module="hr" action="edit"><Button variant="outline" size="sm" onClick={() => removeItem(employeeService.deleteBankAccount(id, item.id), 'bank-accounts', 'Bank account deleted')}><Trash2 className="w-4 h-4" /></Button></PermissionGate>}</CardContent></Card>
          )} />
        </TabsContent>

        <TabsContent value="referees" className="mt-6">
          {editing && <Card className="mb-4">
            <CardHeader><CardTitle className="text-lg">Add Referee</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <LabeledInputField id="referee-full-name" label="Full Name" value={refereeForm.full_name} onChange={(value) => updateRefereeField('full_name', value)} placeholder="Enter full name" error={refereeErrors.full_name} required />
              <LabeledSelectField id="referee-relationship" label="Relationship" value={refereeForm.referee_relationship} onChange={(value) => updateRefereeField('referee_relationship', value)} placeholder="Select relationship" options={RELATIONSHIP_OPTIONS} error={refereeErrors.referee_relationship} required />
              <LabeledInputField id="referee-phone" label="Phone Number" value={refereeForm.phone_number} onChange={(value) => updateRefereeField('phone_number', value)} placeholder="07XXXXXXXX or +255XXXXXXXXX" error={refereeErrors.phone_number} required />
              <LabeledInputField id="referee-alt-phone" label="Alternate Phone" value={refereeForm.alternate_phone} onChange={(value) => updateRefereeField('alternate_phone', value)} placeholder="Optional alternate phone" error={refereeErrors.alternate_phone} />
              <LabeledSelectField id="referee-id-type" label="ID Type" value={refereeForm.id_type} onChange={(value) => updateRefereeField('id_type', value)} placeholder="Select ID type" options={ID_TYPE_OPTIONS} error={refereeErrors.id_type} required />
              <LabeledInputField id="referee-id-number" label="ID Number" value={refereeForm.id_number} onChange={(value) => updateRefereeField('id_number', value)} placeholder="Enter ID number" error={refereeErrors.id_number} required />
              <LabeledInputField id="referee-occupation" label="Occupation" value={refereeForm.occupation} onChange={(value) => updateRefereeField('occupation', value)} placeholder="Enter occupation" error={refereeErrors.occupation} required />
              <LabeledTextareaField id="referee-address" label="Address" value={refereeForm.address} onChange={(value) => updateRefereeField('address', value)} placeholder="Enter address" error={refereeErrors.address} required className="md:col-span-2" rows={2} />
              <LabeledTextareaField id="referee-notes" label="Notes" value={refereeForm.notes} onChange={(value) => updateRefereeField('notes', value)} placeholder="Optional notes" className="md:col-span-2" rows={3} />
              <div className="md:col-span-2 flex justify-end"><PermissionGate module="hr" action="edit"><Button onClick={submitReferee} disabled={refereeSaving}>{refereeSaving ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Adding...</> : <><Plus className="w-4 h-4 mr-2" />Add</>}</Button></PermissionGate></div>
            </CardContent>
          </Card>}
          <Section loading={refereesQuery.isLoading} items={refereesQuery.data} emptyText="No referees" render={(item) => (
            <Card key={item.id}><CardContent className="p-4 flex items-start justify-between gap-4"><div><p className="font-medium text-slate-900">{item.full_name}</p><p className="text-slate-500">{RELATIONSHIP_LABELS[item.referee_relationship] || item.referee_relationship} · {item.phone_number}</p><p className="text-sm text-slate-500">{ID_TYPE_LABELS[item.id_type] || item.id_type} · {item.id_number}</p><p className="text-sm text-slate-500">{item.occupation} · {item.address}</p></div>{editing && <PermissionGate module="hr" action="edit"><Button variant="outline" size="sm" onClick={() => removeItem(employeeService.deleteReferee(id, item.id), 'referees', 'Referee deleted')}><Trash2 className="w-4 h-4" /></Button></PermissionGate>}</CardContent></Card>
          )} />
        </TabsContent>

        <TabsContent value="nextofkin" className="mt-6">
          {editing && <Card className="mb-4">
            <CardHeader><CardTitle className="text-lg">Add Next of Kin</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <LabeledInputField id="kin-full-name" label="Full Name" value={kinForm.full_name} onChange={(value) => updateKinField('full_name', value)} placeholder="Enter full name" error={kinErrors.full_name} required />
              <LabeledSelectField id="kin-relationship" label="Relationship" value={kinForm.kin_relationship} onChange={(value) => updateKinField('kin_relationship', value)} placeholder="Select relationship" options={RELATIONSHIP_OPTIONS} error={kinErrors.kin_relationship} required />
              <LabeledInputField id="kin-phone-1" label="Phone Number" value={kinForm.phone_1} onChange={(value) => updateKinField('phone_1', value)} placeholder="07XXXXXXXX or +255XXXXXXXXX" error={kinErrors.phone_1} required />
              <LabeledInputField id="kin-phone-2" label="Alternate Phone" value={kinForm.phone_2} onChange={(value) => updateKinField('phone_2', value)} placeholder="Optional alternate phone" error={kinErrors.phone_2} />
              <LabeledSelectField id="kin-id-type" label="ID Type" value={kinForm.id_type} onChange={(value) => updateKinField('id_type', value)} placeholder="Select ID type" options={ID_TYPE_OPTIONS} error={kinErrors.id_type} required />
              <LabeledInputField id="kin-id-number" label="ID Number" value={kinForm.id_number} onChange={(value) => updateKinField('id_number', value)} placeholder="Enter ID number" error={kinErrors.id_number} required />
              <LabeledInputField id="kin-occupation" label="Occupation" value={kinForm.occupation} onChange={(value) => updateKinField('occupation', value)} placeholder="Enter occupation" error={kinErrors.occupation} required />
              <LabeledTextareaField id="kin-address" label="Address" value={kinForm.address} onChange={(value) => updateKinField('address', value)} placeholder="Enter address" error={kinErrors.address} required className="md:col-span-2" rows={2} />
              <LabeledTextareaField id="kin-notes" label="Notes" value={kinForm.notes} onChange={(value) => updateKinField('notes', value)} placeholder="Optional notes" className="md:col-span-2" rows={3} />
              <div className="md:col-span-2 flex justify-end"><PermissionGate module="hr" action="edit"><Button onClick={submitNextOfKin} disabled={kinSaving}>{kinSaving ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Adding...</> : <><Plus className="w-4 h-4 mr-2" />Add</>}</Button></PermissionGate></div>
            </CardContent>
          </Card>}
          <Section loading={kinQuery.isLoading} items={kinQuery.data} emptyText="No next of kin" render={(item) => (
            <Card key={item.id}><CardContent className="p-4 flex items-start justify-between gap-4"><div><p className="font-medium text-slate-900">{item.full_name}</p><p className="text-slate-500">{RELATIONSHIP_LABELS[item.kin_relationship] || item.kin_relationship} · {item.phone_1}</p><p className="text-sm text-slate-500">{ID_TYPE_LABELS[item.id_type] || item.id_type} · {item.id_number}</p><p className="text-sm text-slate-500">{item.occupation || '-'} · {item.address}</p></div>{editing && <PermissionGate module="hr" action="edit"><Button variant="outline" size="sm" onClick={() => removeItem(employeeService.deleteNextOfKin(id, item.id), 'next-of-kin', 'Next of kin deleted')}><Trash2 className="w-4 h-4" /></Button></PermissionGate>}</CardContent></Card>
          )} />
        </TabsContent>

        <TabsContent value="contracts" className="mt-6 space-y-4">
          {employee.employment_status === 'rehired' && !contractsQuery.data?.some(c => c.status === 'active') && (
            <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50 p-4">
              <AlertTriangle className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
              <p className="text-sm text-blue-800">This employee has been rehired. Please create a new contract to set their active employment terms.</p>
            </div>
          )}
          {/* Terminate Modal */}
          {terminateTarget && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <Card className="w-full max-w-md">
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-lg text-red-600">Terminate Contract</CardTitle>
                    <button onClick={() => setTerminateTarget(null)} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
                  </div>
                  <p className="text-sm text-slate-500">Contract {terminateTarget.contract_number}</p>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700 flex gap-2">
                    <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                    This will set the employee status to Terminated.
                  </div>
                  <div className="space-y-2">
                    <Label>Termination Type</Label>
                    <div className="flex gap-3">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input type="radio" name="term_type" value="terminated" checked={terminateForm.termination_type === 'terminated'} onChange={e => setTerminateForm(f => ({ ...f, termination_type: e.target.value }))} />
                        <span className="text-sm">Employer Termination</span>
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input type="radio" name="term_type" value="mutual_termination" checked={terminateForm.termination_type === 'mutual_termination'} onChange={e => setTerminateForm(f => ({ ...f, termination_type: e.target.value }))} />
                        <span className="text-sm">Mutual Termination</span>
                      </label>
                    </div>
                  </div>
                  <div className="space-y-2">
                    <Label>Reason <span className="text-red-500">*</span> <span className="text-slate-400 text-xs">({terminateForm.termination_reason.length}/20 min)</span></Label>
                    <Textarea value={terminateForm.termination_reason} onChange={e => setTerminateForm(f => ({ ...f, termination_reason: e.target.value }))} placeholder="Describe the reason for termination (minimum 20 characters)" rows={3} className={terminateForm.termination_reason.length > 0 && terminateForm.termination_reason.length < 20 ? 'border-red-400' : ''} />
                  </div>
                  <div className="space-y-2">
                    <Label>Termination Date</Label>
                    <Input type="date" value={terminateForm.termination_date || new Date().toISOString().split('T')[0]} onChange={e => setTerminateForm(f => ({ ...f, termination_date: e.target.value }))} />
                  </div>
                  <div className="flex gap-3 justify-end pt-2">
                    <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => setTerminateTarget(null)}>Cancel</Button></PermissionGate>
                    <PermissionGate module="hr" action="edit"><Button className="bg-red-600 hover:bg-red-700 text-white" onClick={submitTerminate} disabled={terminateSaving}>
                      {terminateSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <><XCircle className="w-4 h-4 mr-2" />Terminate Contract</>}
                    </Button></PermissionGate>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* Extend Contract Modal */}
          {extendTarget && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <Card className="w-full max-w-lg">
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-lg text-blue-700">Extend Contract — {employee?.first_name} {employee?.last_name}</CardTitle>
                    <button onClick={() => setExtendTarget(null)} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Current contract summary */}
                  <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-sm space-y-1">
                    <div className="flex justify-between"><span className="text-slate-500">Contract No:</span><span className="font-medium">{extendTarget.contract_number}</span></div>
                    <div className="flex justify-between"><span className="text-slate-500">Current end date:</span><span className="font-medium">{extendTarget.end_date ? new Date(extendTarget.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'}</span></div>
                    <div className="flex justify-between"><span className="text-slate-500">Current salary:</span><span className="font-medium">{formatTZS(extendTarget.salary_amount)}</span></div>
                  </div>

                  {/* Extension months */}
                  <div className="space-y-1">
                    <Label>Extend by how many months? <span className="text-red-500">*</span></Label>
                    <Input
                      type="number"
                      min="1"
                      max="24"
                      value={extendForm.extension_months}
                      onChange={e => setExtendForm(f => ({ ...f, extension_months: e.target.value }))}
                      placeholder="e.g. 3"
                    />
                    {extendTarget.end_date && extendForm.extension_months && (
                      <p className="text-xs text-slate-500">
                        New contract will run from{' '}
                        <span className="font-medium">{new Date(extendTarget.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}</span>
                        {' '}to{' '}
                        <span className="font-medium text-blue-700">
                          {(() => { const d = computeExtendedEndDate(extendTarget.end_date, extendForm.extension_months); return d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'; })()}
                        </span>
                      </p>
                    )}
                  </div>

                  {/* Salary toggle */}
                  <div className="space-y-2">
                    <Label>Salary</Label>
                    <div className="flex flex-col gap-2">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input type="radio" name="salary_choice" checked={!extendForm.update_salary} onChange={() => setExtendForm(f => ({ ...f, update_salary: false }))} />
                        <span className="text-sm">Keep current salary ({formatTZS(extendTarget.salary_amount)})</span>
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input type="radio" name="salary_choice" checked={extendForm.update_salary} onChange={() => setExtendForm(f => ({ ...f, update_salary: true }))} />
                        <span className="text-sm">Update salary</span>
                      </label>
                    </div>
                    {extendForm.update_salary && (
                      <div className="space-y-1 pl-5">
                        <Label className="text-xs text-slate-500">New Salary (TZS) <span className="text-red-500">*</span></Label>
                        <Input
                          type="number"
                          min="0"
                          value={extendForm.new_salary}
                          onChange={e => setExtendForm(f => ({ ...f, new_salary: e.target.value }))}
                          placeholder="0.00"
                        />
                        {extendForm.new_salary && extendTarget.salary_amount && (
                          <p className="text-xs text-slate-500">
                            Change: {formatTZS(extendTarget.salary_amount)} → <span className="font-medium text-blue-700">{formatTZS(parseFloat(extendForm.new_salary) || 0)}</span>
                          </p>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Notes */}
                  <div className="space-y-1">
                    <Label>Notes (optional)</Label>
                    <Textarea value={extendForm.notes} onChange={e => setExtendForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional notes for the extension" rows={2} />
                  </div>

                  {/* Live preview */}
                  {extendForm.extension_months && extendTarget.end_date && (
                    <div className="p-3 bg-blue-50 border border-blue-200 rounded-lg text-sm space-y-1">
                      <p className="font-medium text-blue-800 text-xs uppercase tracking-wide mb-2">New Contract Preview</p>
                      <div className="flex justify-between"><span className="text-slate-500">Start:</span><span>{new Date(extendTarget.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">End:</span><span className="font-medium text-blue-700">{(() => { const d = computeExtendedEndDate(extendTarget.end_date, extendForm.extension_months); return d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'; })()}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Duration:</span><span>{extendForm.extension_months} months</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Salary:</span><span>{extendForm.update_salary && extendForm.new_salary ? formatTZS(parseFloat(extendForm.new_salary)) : formatTZS(extendTarget.salary_amount)}</span></div>
                    </div>
                  )}

                  <div className="flex gap-3 justify-end pt-2">
                    <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => setExtendTarget(null)}>Cancel</Button></PermissionGate>
                    <PermissionGate module="hr" action="edit"><Button className="bg-blue-600 hover:bg-blue-700 text-white" onClick={submitExtend} disabled={extendSaving}>
                      {extendSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Extend Contract'}
                    </Button></PermissionGate>
                  </div>

                  <p className="text-xs text-slate-400 text-center">
                    The current contract will be closed and a new contract created starting {extendTarget.end_date ? new Date(extendTarget.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—'}.
                  </p>
                </CardContent>
              </Card>
            </div>
          )}

          {/* Active Contract */}
          {contractsQuery.isLoading ? (
            <div className="flex justify-center py-8"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
          ) : activeContract ? (
            <Card className="border-emerald-200 bg-emerald-50/30">
              <CardContent className="p-5">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <CheckCircle className="w-5 h-5 text-emerald-600 flex-shrink-0" />
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-slate-900">{activeContract.contract_number}</span>
                        <Badge className={contractStatusColors[activeContract.status]}>Active</Badge>
                        {activeContract.is_extension && (
                          <Badge className="bg-blue-100 text-blue-700 border-blue-200 text-xs">Extension</Badge>
                        )}
                        <span className="text-sm text-slate-500">{activeContract.duration_months} months</span>
                      </div>
                      <p className="text-sm text-slate-600 mt-1">
                        {formatDate(activeContract.start_date)} → <span className="font-medium text-slate-800">Contract ends: {activeContract.end_date ? new Date(activeContract.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-'}</span>
                      </p>
                      {activeContract.is_extension && activeContract.extended_from_id && (() => {
                        const parent = contracts.find(c => c.id === activeContract.extended_from_id);
                        return parent ? <p className="text-xs text-blue-600 mt-0.5">Extended from {parent.contract_number}</p> : null;
                      })()}
                    </div>
                  </div>
                  <div className="flex gap-2 flex-shrink-0">
                    {editingContractId === activeContract.id ? (
                      <>
                        <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" onClick={() => setEditingContractId(null)}>Cancel</Button></PermissionGate>
                        <PermissionGate module="hr" action="edit"><Button size="sm" className="bg-[#0F172A] hover:bg-slate-800" onClick={submitContractEdit} disabled={contractEditSaving}>
                          {contractEditSaving ? <Loader2 className="w-3 h-3 animate-spin" /> : <><Save className="w-3 h-3 mr-1" />Save</>}
                        </Button></PermissionGate>
                      </>
                    ) : (
                      <>
                        <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" onClick={() => { setEditingContractId(activeContract.id); setContractEditForm({ salary_amount: String(activeContract.salary_amount || ''), notes: activeContract.notes || '' }); }}>Edit</Button></PermissionGate>
                        {canExtend && (
                          <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" className="text-blue-600 hover:text-blue-700 hover:bg-blue-50" onClick={() => openExtend(activeContract)}>Extend</Button></PermissionGate>
                        )}
                        <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50" onClick={() => setTerminateTarget(activeContract)}>Terminate</Button></PermissionGate>
                      </>
                    )}
                  </div>
                </div>

                {editingContractId === activeContract.id ? (
                  <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4 pt-4 border-t border-emerald-200">
                    <div className="space-y-1">
                      <Label className="text-xs text-slate-500">Salary Amount (TZS)</Label>
                      <Input type="number" value={contractEditForm.salary_amount} onChange={e => setContractEditForm(f => ({ ...f, salary_amount: e.target.value }))} placeholder="0.00" />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs text-slate-500">Notes</Label>
                      <Input value={contractEditForm.notes} onChange={e => setContractEditForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional notes" />
                    </div>
                  </div>
                ) : (
                  <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-emerald-200">
                    <div><p className="text-xs text-slate-500">Salary</p><p className="text-sm font-semibold text-slate-900">{formatTZS(activeContract.salary_amount)}</p></div>
                    {activeContract.job_title_on_contract && <div><p className="text-xs text-slate-500">Job Title</p><p className="text-sm text-slate-900">{activeContract.job_title_on_contract}</p></div>}
                    {activeContract.workstation_site && <div><p className="text-xs text-slate-500">Workstation</p><p className="text-sm text-slate-900">{activeContract.workstation_site}</p></div>}
                    {activeContract.probation_months && <div><p className="text-xs text-slate-500">Probation</p><p className="text-sm text-slate-900">{activeContract.probation_months} months</p></div>}
                    {activeContract.signed_date && <div><p className="text-xs text-slate-500">Signed</p><p className="text-sm text-slate-900">{formatDate(activeContract.signed_date)}</p></div>}
                    <div><p className="text-xs text-slate-500">Signatures</p><p className="text-sm text-slate-900">{activeContract.employee_signed ? '✓ Employee' : '–'} · {activeContract.employer_signed ? '✓ Employer' : '–'}</p></div>
                    {activeContract.notes && <div className="col-span-2"><p className="text-xs text-slate-500">Notes</p><p className="text-sm text-slate-900">{activeContract.notes}</p></div>}
                  </div>
                )}
              </CardContent>
            </Card>
          ) : (
            <Card className="border-amber-200 bg-amber-50/30">
              <CardContent className="p-4 flex items-center gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-500 flex-shrink-0" />
                <p className="text-sm text-amber-700">No active contract. Payroll cannot be approved without an active contract.</p>
              </CardContent>
            </Card>
          )}

          {/* New / Renew Contract Form */}
          {!showContractForm ? (
            <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setShowContractForm(true); setRenewingContractId(null); setContractForm(DEFAULT_CONTRACT_FORM); }} className="w-full">
              <Plus className="w-4 h-4 mr-2" />New Contract
            </Button></PermissionGate>
          ) : (
            <Card>
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">{renewingContractId ? 'Renew Contract' : 'New Contract'}</CardTitle>
                  <button onClick={() => { setShowContractForm(false); setRenewingContractId(null); setContractForm(DEFAULT_CONTRACT_FORM); }} className="text-slate-400 hover:text-slate-600"><X className="w-4 h-4" /></button>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {activeContract && !renewingContractId && (
                  <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-sm text-amber-700 flex gap-2">
                    <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                    Employee has an active contract ending {activeContract.end_date ? new Date(activeContract.end_date).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-'}. Saving this contract will automatically expire it.
                  </div>
                )}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-1">
                    <Label>Start Date <span className="text-red-500">*</span></Label>
                    <Input type="date" value={contractForm.start_date} onChange={e => setContractForm(f => ({ ...f, start_date: e.target.value }))} />
                  </div>
                  <div className="space-y-1">
                    <Label>Duration <span className="text-red-500">*</span></Label>
                    <Select value={contractForm.duration_months} onValueChange={v => setContractForm(f => ({ ...f, duration_months: v }))}>
                      <SelectTrigger><SelectValue placeholder="Select duration" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="3">3 Months</SelectItem>
                        <SelectItem value="6">6 Months</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-slate-500">End Date (auto-calculated)</Label>
                    <div className="flex h-9 items-center px-3 rounded-md border border-slate-200 bg-slate-50 text-sm text-slate-600">
                      {contractForm.start_date && contractForm.duration_months
                        ? (() => { const d = computeContractEndDate(contractForm.start_date, contractForm.duration_months); return d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '-'; })()
                        : 'Select start date and duration'}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label>Salary Amount (TZS) <span className="text-red-500">*</span></Label>
                    <Input type="number" min="0" value={contractForm.salary_amount} onChange={e => setContractForm(f => ({ ...f, salary_amount: e.target.value }))} placeholder="0.00" />
                  </div>
                  <div className="space-y-1">
                    <Label>Job Title on Contract</Label>
                    <Input value={contractForm.job_title_on_contract} onChange={e => setContractForm(f => ({ ...f, job_title_on_contract: e.target.value }))} placeholder="e.g. Security Guard" />
                  </div>
                  <div className="space-y-1">
                    <Label>Workstation / Site</Label>
                    <Input value={contractForm.workstation_site} onChange={e => setContractForm(f => ({ ...f, workstation_site: e.target.value }))} placeholder="e.g. CBD Branch" />
                  </div>
                  <div className="space-y-1">
                    <Label>Probation Months</Label>
                    <Input type="number" min="0" value={contractForm.probation_months} onChange={e => setContractForm(f => ({ ...f, probation_months: e.target.value }))} placeholder="e.g. 1" />
                  </div>
                  <div className="space-y-1">
                    <Label>Signed Date</Label>
                    <Input type="date" value={contractForm.signed_date} onChange={e => setContractForm(f => ({ ...f, signed_date: e.target.value }))} />
                  </div>
                  <div className="flex items-center gap-6 md:col-span-2">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={contractForm.employee_signed} onChange={e => setContractForm(f => ({ ...f, employee_signed: e.target.checked }))} className="w-4 h-4" />
                      <span className="text-sm">Employee Signed</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input type="checkbox" checked={contractForm.employer_signed} onChange={e => setContractForm(f => ({ ...f, employer_signed: e.target.checked }))} className="w-4 h-4" />
                      <span className="text-sm">Employer Signed</span>
                    </label>
                  </div>
                  <div className="space-y-1 md:col-span-2">
                    <Label>Notes</Label>
                    <Textarea value={contractForm.notes} onChange={e => setContractForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional notes" rows={2} />
                  </div>
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setShowContractForm(false); setRenewingContractId(null); setContractForm(DEFAULT_CONTRACT_FORM); }}>Cancel</Button></PermissionGate>
                  <PermissionGate module="hr" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" onClick={submitContractForm} disabled={contractFormSaving}>
                    {contractFormSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <><Save className="w-4 h-4 mr-2" />{renewingContractId ? 'Renew Contract' : 'Save Contract'}</>}
                  </Button></PermissionGate>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Contract History */}
          {historyContracts.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-sm font-medium text-slate-500 uppercase tracking-wide px-1">Contract History</h3>
              {historyContracts.map(contract => (
                <Card key={contract.id} className="border-slate-200">
                  <CardContent className="p-4">
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-medium text-slate-900">{contract.contract_number}</span>
                          <Badge variant="outline" className={contractStatusColors[contract.status] || 'bg-slate-100 text-slate-600'}>
                            {contract.status === 'mutual_termination' ? 'Mutual Termination' : contract.status.charAt(0).toUpperCase() + contract.status.slice(1)}
                          </Badge>
                          {contract.is_extension && (
                            <span className="text-xs text-blue-600 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">Extension</span>
                          )}
                          {contract.auto_expired && !contract.superseded_by && <span className="text-xs text-slate-400 bg-slate-100 px-2 py-0.5 rounded">Auto-expired</span>}
                        </div>
                        <p className="text-sm text-slate-500 mt-1">{contract.duration_months} months · {formatDate(contract.start_date)} – {formatDate(contract.end_date)}</p>
                        <p className="text-sm text-slate-600">{formatTZS(contract.salary_amount)}{contract.job_title_on_contract ? ` · ${contract.job_title_on_contract}` : ''}</p>
                        {contract.is_extension && contract.extended_from_id && (() => {
                          const parent = contracts.find(c => c.id === contract.extended_from_id);
                          return parent ? <p className="text-xs text-blue-600 mt-0.5">Extended from {parent.contract_number}</p> : null;
                        })()}
                        {contract.superseded_by && (() => {
                          const child = contracts.find(c => c.id === contract.superseded_by);
                          return child ? <p className="text-xs text-slate-500 mt-0.5">Extended to {child.contract_number}</p> : null;
                        })()}
                        {contract.termination_reason && !contract.superseded_by && (
                          <p className="text-xs text-slate-500 mt-1 italic">Reason: {contract.termination_reason}</p>
                        )}
                        {contract.termination_date && (
                          <p className="text-xs text-slate-500">Terminated: {formatDate(contract.termination_date)}</p>
                        )}
                      </div>
                      {['expired', 'terminated', 'mutual_termination'].includes(contract.status) && !showContractForm && (
                        <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" className="flex-shrink-0" onClick={() => openRenew(contract)}>Renew</Button></PermissionGate>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          {!contractsQuery.isLoading && contracts.length === 0 && (
            <Card><CardContent className="py-12 text-center text-slate-500">No contracts yet. Click "New Contract" to add one.</CardContent></Card>
          )}
        </TabsContent>

        <TabsContent value="assets" className="mt-6">
          {(() => {
            const overview = assetsOverviewQuery.data;
            const kit = overview?.kit_summary;
            const activeIssuances = overview?.active_issuances || [];
            const availableInventory = overview?.available_inventory || [];

            const kitPercent = kit && kit.total_kit_items > 0
              ? Math.round((kit.issued_kit_items / kit.total_kit_items) * 100)
              : 0;
            const kitColor = !kit || kit.total_kit_items === 0
              ? 'slate'
              : kitPercent === 100 ? 'emerald' : kitPercent >= 75 ? 'amber' : 'red';
            const KIT_BAR_CLASS = { emerald: 'bg-emerald-500', amber: 'bg-amber-500', red: 'bg-red-500', slate: 'bg-slate-300' };
            const KIT_BADGE_CLASS = {
              emerald: 'bg-emerald-100 text-emerald-700 border-emerald-200',
              amber: 'bg-amber-100 text-amber-700 border-amber-200',
              red: 'bg-red-100 text-red-700 border-red-200',
              slate: 'bg-slate-100 text-slate-600 border-slate-200',
            };
            const optionalIssued = kit ? kit.issued_kit_items - kit.issued_required : 0;
            const optionalTotal = kit ? kit.total_kit_items - kit.required_items : 0;

            const openReturnModalFor = (issuanceId, outstandingQty) => {
              setReturnState({ [issuanceId]: { action: 'returning', qty: String(outstandingQty), condition: 'good', notes: '' } });
              setUnitState({});
              setUnitDate(localDate());
              setShowReturnModal(true);
            };
            const openReturnModalForUnit = (unitId) => {
              setReturnState({});
              setUnitState({ [unitId]: { action: 'returning', condition: 'good', notes: '' } });
              setUnitDate(localDate());
              setShowReturnModal(true);
            };

            const selectItemForIssue = (itemId) => {
              setIssueForm(f => ({ ...f, item_id: itemId, quantity: '1' }));
              setIssueErrors({});
            };

            const selectedInventoryItem = availableInventory.find(i => i.item_id === issueForm.item_id);

            const filteredInventory = availableInventory.filter(i => {
              if (issueFilterTab === 'kit' && !i.is_kit_item) return false;
              if (issueFilterTab === 'other' && i.is_kit_item) return false;
              const term = issueSearch.trim().toLowerCase();
              if (!term) return true;
              return i.item_name.toLowerCase().includes(term) || i.asset_type_name?.toLowerCase().includes(term);
            });

            const submitIssue = () => {
              const errs = {};
              if (!issueForm.item_id) errs.item_id = 'Select an item';
              const qty = Number(issueForm.quantity);
              if (!qty || qty <= 0) errs.quantity = 'Must be > 0';
              if (selectedInventoryItem && qty > selectedInventoryItem.available_count) errs.quantity = `Only ${selectedInventoryItem.available_count} available`;
              if (!issueForm.issue_date) errs.issue_date = 'Required';
              if (Object.keys(errs).length) { setIssueErrors(errs); return; }
              issueAssetMutation.mutate({
                item_id: issueForm.item_id,
                quantity: qty,
                issue_condition: issueForm.issue_condition,
                issue_date: issueForm.issue_date,
                expected_return_date: issueForm.expected_return_date || undefined,
                notes: issueForm.notes || undefined,
              });
            };

            return (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
                {/* LEFT COLUMN */}
                <div className="space-y-4">
                  <h3 className="text-base font-semibold text-slate-900">Assets Issued to {employee?.first_name} {employee?.last_name}</h3>

                  {/* Kit Status Card */}
                  <Card>
                    <CardContent className="p-5">
                      {assetsOverviewQuery.isLoading ? (
                        <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>
                      ) : !kit || kit.total_kit_items === 0 ? (
                        <div className="text-center py-3">
                          <ShieldCheck className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                          <p className="text-sm text-slate-500">No standard guard kit has been defined yet.</p>
                          <Link to="/inventory/guard-kit" className="text-xs text-blue-600 hover:underline">Set up the guard kit →</Link>
                        </div>
                      ) : (
                        <>
                          <div className="flex items-end justify-between">
                            <div>
                              <p className="text-3xl font-bold text-slate-900">{kit.kit_score}</p>
                              <p className="text-sm text-slate-500">Kit Items Issued</p>
                            </div>
                            <Badge variant="outline" className={KIT_BADGE_CLASS[kitColor]}>
                              {kit.kit_complete ? 'Complete' : `${kitPercent}%`}
                            </Badge>
                          </div>
                          <Progress value={kitPercent} className={`h-2 mt-3 [&>div]:${KIT_BAR_CLASS[kitColor]}`} />
                          <div className="flex items-center gap-2 mt-3">
                            <Badge variant="outline" className="bg-red-50 text-red-700 border-red-200 font-normal">
                              Required: {kit.required_score}
                            </Badge>
                            <Badge variant="outline" className="bg-slate-50 text-slate-600 border-slate-200 font-normal">
                              Optional: {optionalIssued}/{optionalTotal}
                            </Badge>
                          </div>
                        </>
                      )}
                    </CardContent>
                  </Card>

                  {/* Missing Kit Items */}
                  {kit && !kit.kit_complete && (kit.missing_required.length > 0 || kit.missing_optional.length > 0) && (
                    <Card>
                      <CardContent className="p-4 space-y-3">
                        <h4 className="text-sm font-semibold text-slate-900">Missing Items</h4>
                        {kit.missing_required.length > 0 && (
                          <div className="space-y-1.5">
                            {kit.missing_required.map(m => (
                              <div key={m.item_id} className="flex items-center justify-between gap-2 text-sm">
                                <span className="flex items-center gap-1.5 text-slate-700">
                                  <Badge className="bg-red-100 text-red-700 text-[10px]">Required</Badge>
                                  {m.item_name}
                                </span>
                                <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" onClick={() => selectItemForIssue(m.item_id)}>Issue Now</Button></PermissionGate>
                              </div>
                            ))}
                          </div>
                        )}
                        {kit.missing_optional.length > 0 && (
                          <div className="space-y-1.5">
                            {kit.missing_optional.map(m => (
                              <div key={m.item_id} className="flex items-center justify-between gap-2 text-sm">
                                <span className="flex items-center gap-1.5 text-slate-700">
                                  <Badge className="bg-slate-100 text-slate-600 text-[10px]">Optional</Badge>
                                  {m.item_name}
                                </span>
                                <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" onClick={() => selectItemForIssue(m.item_id)}>Issue Now</Button></PermissionGate>
                              </div>
                            ))}
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  )}

                  {/* Current Assets table */}
                  <div>
                    <h4 className="text-sm font-semibold text-slate-900 mb-2">Current Assets</h4>
                    {assetsOverviewQuery.isLoading ? (
                      <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin" /></div>
                    ) : assetsOverviewQuery.isError ? (
                      <Card><CardContent className="py-12 text-center text-red-600">{formatApiError(assetsOverviewQuery.error, 'Failed to load assets')}</CardContent></Card>
                    ) : !activeIssuances.length ? (
                      heldUnits.length ? null : <EmptyState text="No inventory assets are currently issued to this employee." />
                    ) : (
                      <div className="overflow-x-auto rounded-lg border border-slate-200">
                        <table className="w-full text-sm">
                          <thead className="bg-slate-50 border-b border-slate-200">
                            <tr>
                              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Item</th>
                              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Kit?</th>
                              <th className="text-right px-3 py-2.5 font-medium text-slate-600">Qty</th>
                              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Issued</th>
                              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Condition</th>
                              <th className="text-left px-3 py-2.5 font-medium text-slate-600">Status</th>
                              <th className="text-right px-3 py-2.5 font-medium text-slate-600">Actions</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {activeIssuances.map(a => (
                              <tr key={a.issuance_id} className="hover:bg-slate-50">
                                <td className="px-3 py-2.5">
                                  <p className="font-medium text-slate-900">{a.item_name || '—'}</p>
                                  <p className="text-xs text-slate-500">{a.asset_type_name || '—'}</p>
                                </td>
                                <td className="px-3 py-2.5">
                                  {a.is_required_kit ? (
                                    <Badge className="bg-red-100 text-red-700 text-[10px]">Required</Badge>
                                  ) : a.is_kit_item ? (
                                    <Badge className="bg-amber-100 text-amber-700 text-[10px]">Optional</Badge>
                                  ) : null}
                                </td>
                                <td className="px-3 py-2.5 text-right text-slate-700">{a.quantity_outstanding}</td>
                                <td className="px-3 py-2.5 text-slate-600">{formatDate(a.issue_date)}</td>
                                <td className="px-3 py-2.5 text-slate-600 capitalize">{a.issue_condition}</td>
                                <td className="px-3 py-2.5">
                                  <div className="flex items-center gap-1.5 flex-wrap">
                                    <Badge variant="outline" className={a.quantity_returned > 0 ? 'bg-amber-100 text-amber-700 border-amber-200' : 'bg-emerald-100 text-emerald-700 border-emerald-200'}>
                                      {a.quantity_returned > 0 ? 'Partial' : 'Active'}
                                    </Badge>
                                    {a.is_overdue && <Badge variant="outline" className="bg-red-100 text-red-700 border-red-200">Overdue</Badge>}
                                  </div>
                                </td>
                                <td className="px-3 py-2.5 text-right">
                                  <PermissionGate module="hr" action="edit"><Button size="sm" variant="outline" onClick={() => openReturnModalFor(a.issuance_id, a.quantity_outstanding)}>Return</Button></PermissionGate>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  {/* Individually tracked units (issued by unit code) */}
                  <HeldUnitsTable units={heldUnits} canReturn={canIssueUnits} onReturn={openReturnModalForUnit} />
                </div>

<PermissionGate module="assets" action="create">                {/* RIGHT COLUMN */}
                <Card>
                  <CardContent className="p-5 space-y-3">
                    <h3 className="text-base font-semibold text-slate-900">Issue Asset to {employee?.first_name} {employee?.last_name}</h3>

                    <div className="flex gap-1">
                      {[{ key: 'all', label: 'All' }, { key: 'kit', label: 'Kit Items' }, { key: 'other', label: 'Other' }].map(t => (
                        <button
                          key={t.key}
                          onClick={() => setIssueFilterTab(t.key)}
                          className={`text-xs px-3 py-1.5 rounded-full font-medium transition-colors ${issueFilterTab === t.key ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`}
                        >
                          {t.label}
                        </button>
                      ))}
                    </div>

                    <div className="relative">
                      <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400 pointer-events-none" />
                      <Input
                        placeholder="Search items..."
                        className="pl-8 h-9 text-sm"
                        value={issueSearch}
                        onChange={e => setIssueSearch(e.target.value)}
                      />
                    </div>

                    <div className={`border rounded-lg overflow-hidden ${issueErrors.item_id ? 'border-red-400' : 'border-slate-200'}`}>
                      <div className="max-h-52 overflow-y-auto divide-y divide-slate-50">
                        {assetsOverviewQuery.isLoading ? (
                          <div className="flex items-center justify-center py-8"><Loader2 className="w-4 h-4 animate-spin text-slate-400" /></div>
                        ) : filteredInventory.length === 0 ? (
                          <p className="text-sm text-slate-400 text-center py-8">No items found</p>
                        ) : filteredInventory.map(i => {
                          const isSelected = issueForm.item_id === i.item_id;
                          const outOfStock = i.available_count <= 0;
                          return (
                            <button
                              key={i.item_id}
                              type="button"
                              disabled={outOfStock}
                              onClick={() => selectItemForIssue(i.item_id)}
                              className={`w-full flex items-center justify-between gap-2 px-3 py-2.5 text-left transition-colors ${
                                outOfStock ? 'opacity-50 cursor-not-allowed' : 'hover:bg-slate-50'
                              } ${isSelected ? 'bg-blue-50 border-l-2 border-blue-500' : ''}`}
                            >
                              <div className="min-w-0">
                                <p className="text-sm font-medium text-slate-900 truncate">{i.item_name}</p>
                                <p className="text-xs text-slate-500 truncate">
                                  {i.asset_type_name} · {outOfStock ? 'Out of stock' : i.tracking_mode === 'individual' ? `${i.available_count} unit${i.available_count === 1 ? '' : 's'} in store · by unit code` : `Available: ${i.available_count}`}
                                </p>
                              </div>
                              <div className="flex items-center gap-1 shrink-0">
                                {i.is_required_kit && <Badge className="bg-red-100 text-red-700 text-[10px]">KIT · Required</Badge>}
                                {i.is_kit_item && !i.is_required_kit && <Badge className="bg-amber-100 text-amber-700 text-[10px]">KIT · Optional</Badge>}
                                {i.already_issued_to_employee && <Badge className="bg-slate-100 text-slate-500 text-[10px]">Already Issued</Badge>}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                    {issueErrors.item_id && <p className="text-xs text-red-600">{issueErrors.item_id}</p>}

                    {selectedInventoryItem?.tracking_mode === 'individual' ? (
                      <IssueUnitsPanel key={selectedInventoryItem.item_id} employee={employee} item={selectedInventoryItem} />
                    ) : (
                      <>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-sm font-medium text-slate-700 block mb-1">Quantity *</label>
                        <Input
                          type="number" min="1" max={selectedInventoryItem?.available_count || undefined}
                          value={issueForm.quantity}
                          onChange={e => setIssueForm(f => ({ ...f, quantity: e.target.value }))}
                          className={issueErrors.quantity ? 'border-red-500' : ''}
                        />
                        {selectedInventoryItem && <p className="text-xs text-slate-400 mt-1">Available in store: {selectedInventoryItem.available_count}</p>}
                        {issueErrors.quantity && <p className="text-xs text-red-600 mt-1">{issueErrors.quantity}</p>}
                      </div>
                      <div>
                        <label className="text-sm font-medium text-slate-700 block mb-1">Condition</label>
                        <Select value={issueForm.issue_condition} onValueChange={v => setIssueForm(f => ({ ...f, issue_condition: v }))}>
                          <SelectTrigger><SelectValue /></SelectTrigger>
                          <SelectContent>
                            <SelectItem value="good">Good</SelectItem>
                            <SelectItem value="fair">Fair</SelectItem>
                            <SelectItem value="poor">Poor</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-sm font-medium text-slate-700 block mb-1">Issue Date *</label>
                        <Input type="date" value={issueForm.issue_date} onChange={e => setIssueForm(f => ({ ...f, issue_date: e.target.value }))} />
                      </div>
                      <div>
                        <label className="text-sm font-medium text-slate-700 block mb-1">Expected Return</label>
                        <Input type="date" value={issueForm.expected_return_date} onChange={e => setIssueForm(f => ({ ...f, expected_return_date: e.target.value }))} />
                      </div>
                    </div>

                    <div>
                      <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
                      <Input value={issueForm.notes} onChange={e => setIssueForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional" />
                    </div>

                    <LoadingButton
                      className="w-full bg-blue-600 hover:bg-blue-700"
                      loading={issueAssetMutation.isPending}
                      disabled={!issueForm.item_id || !Number(issueForm.quantity)}
                      onClick={submitIssue}
                    >
                      Issue to {employee?.first_name}
                    </LoadingButton>
                      </>
                    )}
                  </CardContent>
                </Card></PermissionGate>
              </div>
            );
          })()}
        </TabsContent>

        <TabsContent value="documents" className="mt-6">
          {/* Documents header */}
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <h3 className="text-lg font-semibold text-slate-900">Documents</h3>
              {documentsQuery.data?.length > 0 && (
                <span className="text-xs bg-slate-100 text-slate-600 rounded-full px-2 py-0.5 font-medium">{documentsQuery.data.length}</span>
              )}
            </div>
            <PermissionGate module="hr" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" onClick={() => { setUploadForm({ file: null, document_type: '', title: '', notes: '' }); setUploadErrors({}); setShowUploadModal(true); }}>
              <Upload className="w-4 h-4 mr-2" /> Upload Document
            </Button></PermissionGate>
          </div>

          {/* Document type filter tabs */}
          <div className="flex flex-wrap gap-1 mb-4 border-b pb-3">
            {[
              { key: 'all', label: 'All' },
              { key: 'national_id', label: 'National ID' },
              { key: 'referee_id', label: 'Referee ID' },
              { key: 'next_of_kin_id', label: 'Next of Kin' },
              { key: 'contract', label: 'Contract' },
              { key: 'certificate', label: 'Certificate' },
              { key: 'disciplinary_letter', label: 'Disciplinary' },
              { key: 'other', label: 'Other' },
            ].map(({ key, label }) => (
              <button
                key={key}
                onClick={() => setDocTypeFilter(key)}
                className={`text-xs px-3 py-1.5 rounded-full font-medium transition-colors ${docTypeFilter === key ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Document list */}
          {documentsQuery.isLoading ? (
            <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin text-slate-400" /></div>
          ) : documentsQuery.isError ? (
            <Card><CardContent className="py-12 text-center text-red-600">Failed to load documents</CardContent></Card>
          ) : (() => {
            const docs = (documentsQuery.data || []).filter(d => docTypeFilter === 'all' || d.document_type === docTypeFilter);
            if (docs.length === 0) return (
              <Card><CardContent className="py-12 text-center">
                <File className="w-10 h-10 text-slate-300 mx-auto mb-3" />
                <p className="text-slate-500 mb-4">No documents uploaded yet</p>
                <PermissionGate module="hr" action="edit"><Button className="bg-[#0F172A] hover:bg-slate-800" onClick={() => { setUploadForm({ file: null, document_type: '', title: '', notes: '' }); setUploadErrors({}); setShowUploadModal(true); }}>
                  <Upload className="w-4 h-4 mr-2" /> Upload Document
                </Button></PermissionGate>
              </CardContent></Card>
            );
            const DOC_TYPE_LABELS = {
              national_id: 'National ID', referee_id: 'Referee ID', next_of_kin_id: 'Next of Kin ID',
              contract: 'Contract', certificate: 'Certificate', disciplinary_letter: 'Disciplinary Letter', other: 'Other',
            };
            const DOC_TYPE_COLORS = {
              national_id: 'bg-blue-100 text-blue-700', referee_id: 'bg-purple-100 text-purple-700',
              next_of_kin_id: 'bg-teal-100 text-teal-700', contract: 'bg-emerald-100 text-emerald-700',
              certificate: 'bg-amber-100 text-amber-700', disciplinary_letter: 'bg-red-100 text-red-700',
              other: 'bg-slate-100 text-slate-600',
            };
            return (
              <div className="space-y-3">
                {docs.map(doc => (
                  <Card key={doc.id}>
                    <CardContent className="p-4">
                      <div className="flex flex-col sm:flex-row sm:items-start gap-3">
                        {/* File icon */}
                        <div className="p-2 bg-slate-50 rounded-lg shrink-0 self-start">
                          {doc.mime_type === 'application/pdf'
                            ? <FileText className="w-6 h-6 text-red-500" />
                            : <File className="w-6 h-6 text-blue-500" />}
                        </div>
                        {/* Info */}
                        <div className="flex-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-2 mb-1">
                            <span className="font-medium text-slate-900">{doc.title || doc.original_filename || '—'}</span>
                            <Badge className={`text-xs ${DOC_TYPE_COLORS[doc.document_type] || 'bg-slate-100 text-slate-600'}`}>
                              {DOC_TYPE_LABELS[doc.document_type] || doc.document_type}
                            </Badge>
                          </div>
                          <p className="text-xs text-slate-500 truncate">{doc.original_filename}</p>
                          <p className="text-xs text-slate-400 mt-1">
                            {formatFileSize(doc.file_size_bytes)}
                            {doc.uploaded_by_name && ` · Uploaded by ${doc.uploaded_by_name}`}
                            {doc.uploaded_at && ` · ${new Date(doc.uploaded_at).toLocaleDateString()}`}
                          </p>
                          {doc.notes && <p className="text-xs text-slate-500 italic mt-1">{doc.notes}</p>}
                        </div>
                        {/* Actions */}
                        <div className="flex gap-1 shrink-0">
                          {doc.view_url && (
                            <>
                              <Button size="sm" variant="outline" title="View" onClick={() => window.open(doc.view_url, '_blank')}>
                                <Eye className="w-3 h-3" />
                              </Button>
                              <Button size="sm" variant="outline" title="Download" onClick={() => window.open(doc.download_url, '_blank')}>
                                <Download className="w-3 h-3" />
                              </Button>
                              <Button size="sm" variant="outline" title="Print" onClick={() => { const w = window.open(doc.view_url, '_blank'); w?.addEventListener('load', () => w.print()); }}>
                                <Printer className="w-3 h-3" />
                              </Button>
                            </>
                          )}
                          <PermissionGate module="hr" action="edit"><Button
                            size="sm" variant="ghost"
                            className="text-red-600 hover:text-red-700 hover:bg-red-50" title="Delete"
                            disabled={deletingDocId === doc.id}
                            onClick={async () => {
                              if (!window.confirm(`Delete "${doc.title || doc.original_filename}"?`)) return;
                              if (deletingDocId) return;
                              setDeletingDocId(doc.id);
                              try {
                                await storageService.deleteDocument(id, doc.id);
                                refresh('documents');
                                toast.success('Document deleted');
                              } catch (err) {
                                toast.error(formatApiError(err, 'Failed to delete document'));
                              } finally {
                                setDeletingDocId(null);
                              }
                            }}
                          >
                            {deletingDocId === doc.id ? <Loader2 className="w-3 h-3 animate-spin" /> : <Trash2 className="w-3 h-3" />}
                          </Button></PermissionGate>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            );
          })()}
        </TabsContent>

        <TabsContent value="allocation" className="mt-6 space-y-6">
          {/* Current allocation card */}
          {employee.availability_status === 'allocated' && employee.current_site_id ? (
            (() => {
              const activeAlloc = allocationHistoryQuery.data?.find(a => a.status === 'active');
              return (
                <Card className="border-blue-200">
                  <CardHeader className="pb-3">
                    <div className="flex items-center justify-between">
                      <CardTitle className="text-base flex items-center gap-2"><MapPin className="w-4 h-4 text-blue-600" />Current Site Allocation</CardTitle>
                      <Badge variant="outline" className="bg-blue-50 text-blue-700 border-blue-200">Allocated</Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {allocationHistoryQuery.isLoading ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : activeAlloc ? (
                      <div className="grid grid-cols-2 gap-3 text-sm">
                        <div><p className="text-slate-500 text-xs">Site</p><Link to={`/sites/${activeAlloc.site_id}`} className="font-medium text-slate-900 hover:underline">{activeAlloc.site_name || '-'}</Link></div>
                        <div><p className="text-slate-500 text-xs">Zone</p><p className="font-medium text-slate-900">{activeAlloc.zone_name || '-'}</p></div>
                        <div><p className="text-slate-500 text-xs">Allocated Since</p><p className="font-medium text-slate-900">{formatDate(activeAlloc.start_date)}</p></div>
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              );
            })()
          ) : (
            <Card>
              <CardContent className="py-8 flex items-center gap-3">
                <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-sm px-3 py-1">Available</Badge>
                <span className="text-slate-500 text-sm">Not currently allocated to any site</span>
              </CardContent>
            </Card>
          )}

          {/* Allocation History */}
          <div>
            <h3 className="text-base font-semibold text-slate-900 mb-3">Allocation History</h3>
            {allocationHistoryQuery.isLoading ? (
              <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>
            ) : !allocationHistoryQuery.data?.length ? (
              <Card><CardContent className="py-6 text-center text-slate-500 text-sm">No allocation history</CardContent></Card>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 border-b border-slate-200">
                    <tr>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">Site</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">Zone</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">From</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">To</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {allocationHistoryQuery.data.map(a => (
                      <tr key={a.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5"><Link to={`/sites/${a.site_id}`} className="text-slate-900 hover:underline font-medium">{a.site_name || '-'}</Link></td>
                        <td className="px-4 py-2.5 text-slate-600">{a.zone_name || '-'}</td>
                        <td className="px-4 py-2.5 text-slate-600">{formatDate(a.start_date)}</td>
                        <td className="px-4 py-2.5 text-slate-600">{a.end_date ? formatDate(a.end_date) : <span className="text-emerald-600">Present</span>}</td>
                        <td className="px-4 py-2.5">
                          <Badge variant="outline" className={a.status === 'active' ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-50 text-slate-500 border-slate-200'}>{a.status === 'active' ? 'Active' : 'Ended'}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Transfer History */}
          <div>
            <h3 className="text-base font-semibold text-slate-900 mb-3">Transfer History</h3>
            {transferHistoryQuery.isLoading ? (
              <div className="flex justify-center py-6"><Loader2 className="w-5 h-5 animate-spin text-slate-400" /></div>
            ) : !transferHistoryQuery.data?.length ? (
              <Card><CardContent className="py-6 text-center text-slate-500 text-sm">No transfer history</CardContent></Card>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 border-b border-slate-200">
                    <tr>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">From Site</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">To Site</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">Date</th>
                      <th className="text-left px-4 py-2.5 font-medium text-slate-600">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {transferHistoryQuery.data.map(t => (
                      <tr key={t.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 text-slate-900">{t.from_site_name || '-'}</td>
                        <td className="px-4 py-2.5 text-slate-900">{t.to_site_name || '-'}</td>
                        <td className="px-4 py-2.5 text-slate-600">{formatDate(t.transfer_date)}</td>
                        <td className="px-4 py-2.5 text-slate-600 max-w-xs truncate">{t.reason || '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </TabsContent>

        {canReadLeave && employee.employee_type === 'guard' && <TabsContent value="leave" className="mt-6">
          <EmployeeLeaveTab employee={employee} />
        </TabsContent>}
      </Tabs>

      {/* Offboard Modal — 3-step wizard */}
      {showOffboardModal && (() => {
        const closeModal = () => {
          setShowOffboardModal(false);
          setOffboardStep(1);
          setOffboardForm({ departure_reason: '', last_working_date: '', departure_notes: '', end_active_contract: true });
          setOffboardAssetState({});
          setOffboardUnitState({});
          setOffboardUnitStore('');
        };
        const outstandingAssets = (assetsQuery.data || []).filter(
          a => a.quantity_outstanding > 0 && a.return_status !== 'absconded'
        );
        const isAbscondedDeparture = offboardForm.departure_reason === 'absconded';
        // Skip asset step when absconded (backend auto-handles) or no outstanding assets
        // Held units (individually tracked) take part in the asset step too; an absconded departure marks them all absconded.
        const showAssetStep = (outstandingAssets.length > 0 || heldUnits.length > 0) && !isAbscondedDeparture;
        const unitReturning = heldUnits.filter(u => offboardUnitState[u.unit_id]?.action === 'returning').length;
        const unitAbsconding = heldUnits.filter(u => offboardUnitState[u.unit_id]?.action === 'absconded').length;
        const steps = showAssetStep ? [1, 2, 3] : [1, 3];

        const handleStep1Next = () => {
          if (!offboardForm.departure_reason) { toast.error('Departure reason is required'); return; }
          if (!offboardForm.last_working_date) { toast.error('Last working date is required'); return; }
          // Initialise per-asset state with 'skip'
          const init = {};
          outstandingAssets.forEach(a => {
            init[a.issuance_id] = { action: 'skip', qty: String(a.quantity_outstanding), condition: 'good', notes: '' };
          });
          setOffboardAssetState(init);
          setOffboardUnitState({});
          setOffboardUnitDate(offboardForm.last_working_date > localDate() ? localDate() : offboardForm.last_working_date);
          if (isAbscondedDeparture && heldUnits.length > 0 && !canAbscondUnits) {
            toast.error('Only admin, director or HR can offboard a guard who holds individually tracked units as absconded');
            return;
          }
          setOffboardStep(showAssetStep ? 2 : 3);
        };

        const handleStep2Next = () => {
          const bad = outstandingAssets.find(
            a => offboardAssetState[a.issuance_id]?.action === 'absconded' &&
                 !offboardAssetState[a.issuance_id]?.notes?.trim()
          );
          if (bad) { toast.error('Notes are required for absconded items'); return; }
          const unitIssue = unitProblem(heldUnits, offboardUnitState, offboardUnitDate);
          if (unitIssue) { toast.error(unitIssue); return; }
          setOffboardStep(3);
        };

        const handleSubmit = () => {
          const asset_returns = showAssetStep
            ? outstandingAssets
                .filter(a => offboardAssetState[a.issuance_id]?.action === 'returning')
                .map(a => ({
                  issuance_id: a.issuance_id,
                  quantity_returned: parseInt(offboardAssetState[a.issuance_id]?.qty, 10) || a.quantity_outstanding,
                  return_condition: offboardAssetState[a.issuance_id]?.condition || 'good',
                  notes: offboardAssetState[a.issuance_id]?.notes || null,
                }))
            : [];
          const asset_absconded = showAssetStep
            ? outstandingAssets
                .filter(a => offboardAssetState[a.issuance_id]?.action === 'absconded')
                .map(a => ({
                  issuance_id: a.issuance_id,
                  quantity_absconded: a.quantity_outstanding,
                  notes: offboardAssetState[a.issuance_id]?.notes || null,
                }))
            : [];
          const unitPayload = showAssetStep && canAbscondUnits ? buildUnitPayload(heldUnits, offboardUnitState, offboardUnitDate, offboardUnitStore) : {};
          offboardMutation.mutate({ ...offboardForm, asset_returns, asset_absconded, ...unitPayload });
        };

        // Step 3 summary helpers
        const returningItems  = showAssetStep ? outstandingAssets.filter(a => offboardAssetState[a.issuance_id]?.action === 'returning')  : [];
        const abscondingItems = showAssetStep ? outstandingAssets.filter(a => offboardAssetState[a.issuance_id]?.action === 'absconded') : [];
        const notYetItems     = showAssetStep ? outstandingAssets.filter(a => !offboardAssetState[a.issuance_id] || offboardAssetState[a.issuance_id]?.action === 'skip') : [];
        const abscondedValue  = (isAbscondedDeparture ? outstandingAssets : abscondingItems)
          .reduce((s, a) => s + a.quantity_outstanding * (a.unit_cost || 0), 0);

        return (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
            <Card className="w-full max-w-lg max-h-[90vh] flex flex-col">
              {/* Header with step indicator */}
              <CardHeader className="pb-3 shrink-0">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-lg text-red-600">Offboard Employee</CardTitle>
                    <div className="flex items-center gap-1.5 mt-1.5">
                      {steps.map((s, idx) => (
                        <div key={s} className="flex items-center gap-1.5">
                          <span className={`w-5 h-5 rounded-full text-xs flex items-center justify-center font-semibold ${offboardStep === s ? 'bg-red-600 text-white' : offboardStep > s ? 'bg-emerald-500 text-white' : 'bg-slate-200 text-slate-500'}`}>
                            {offboardStep > s ? '✓' : idx + 1}
                          </span>
                          {idx < steps.length - 1 && <span className="w-4 h-px bg-slate-200" />}
                        </div>
                      ))}
                      <span className="text-xs text-slate-500 ml-1">
                        {offboardStep === 1 ? 'Departure Details' : offboardStep === 2 ? 'Asset Handling' : 'Confirm'}
                      </span>
                    </div>
                  </div>
                  <button onClick={closeModal}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
                </div>
              </CardHeader>

              <CardContent className="flex-1 overflow-y-auto space-y-4">

                {/* ── STEP 1: Departure Details ── */}
                {offboardStep === 1 && (
                  <>
                    <div className="space-y-1">
                      <Label>Departure Reason *</Label>
                      <select
                        value={offboardForm.departure_reason}
                        onChange={e => setOffboardForm(f => ({ ...f, departure_reason: e.target.value }))}
                        className="w-full border rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 border-slate-200"
                      >
                        <option value="">Select reason...</option>
                        {DEPARTURE_REASON_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                      </select>
                    </div>

                    {isAbscondedDeparture && outstandingAssets.length > 0 && (
                      <div className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                        <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                        All {outstandingAssets.length} outstanding asset{outstandingAssets.length !== 1 ? 's' : ''} will be auto-marked as absconded and written off from inventory.
                      </div>
                    )}

                    {isAbscondedDeparture && heldUnits.length > 0 && (
                      <div className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                        <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                        {heldUnits.length} individually tracked unit{heldUnits.length !== 1 ? 's' : ''} will be marked absconded. {employee.first_name} stays on record as the holder until the unit is recovered or written off.
                        {!canAbscondUnits && ' Only admin, director or HR can do this.'}
                      </div>
                    )}

                    <div className="space-y-1">
                      <Label>Last Working Date *</Label>
                      <Input type="date" value={offboardForm.last_working_date} onChange={e => setOffboardForm(f => ({ ...f, last_working_date: e.target.value }))} />
                    </div>
                    <OffboardLeaveWarning employeeId={employee.id} lastWorkingDate={offboardForm.last_working_date} />
                    <div className="space-y-1">
                      <Label>Notes</Label>
                      <Input value={offboardForm.departure_notes} onChange={e => setOffboardForm(f => ({ ...f, departure_notes: e.target.value }))} placeholder="Optional notes" />
                    </div>
                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input type="checkbox" checked={offboardForm.end_active_contract} onChange={e => setOffboardForm(f => ({ ...f, end_active_contract: e.target.checked }))} className="w-4 h-4 accent-slate-900" />
                      Terminate active contract
                    </label>
                    <div className="flex gap-2 pt-2">
                      <PermissionGate module="hr" action="edit"><Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleStep1Next}>
                        Next →
                      </Button></PermissionGate>
                      <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={closeModal}>Cancel</Button></PermissionGate>
                    </div>
                  </>
                )}

                {/* ── STEP 2: Asset Handling ── */}
                {offboardStep === 2 && (
                  <>
                    {outstandingAssets.length > 0 && (
                      <p className="text-sm text-slate-600">{outstandingAssets.length} outstanding asset{outstandingAssets.length !== 1 ? 's' : ''} — choose how to handle each:</p>
                    )}
                    {outstandingAssets.map(a => {
                      const st = offboardAssetState[a.issuance_id] || { action: 'skip', qty: String(a.quantity_outstanding), condition: 'good', notes: '' };
                      const upd = patch => setOffboardAssetState(prev => ({ ...prev, [a.issuance_id]: { ...st, ...patch } }));
                      return (
                        <div key={a.issuance_id} className="border border-slate-200 rounded-lg p-3 space-y-2">
                          <div>
                            <p className="font-medium text-slate-900 text-sm">{a.item_name}</p>
                            <p className="text-xs text-slate-500">{a.asset_type_name} · {a.quantity_outstanding} outstanding</p>
                          </div>
                          <div className="flex gap-4">
                            {[{ v: 'returning', l: 'Return' }, { v: 'absconded', l: 'Abscond' }, { v: 'skip', l: 'Not yet' }].map(({ v, l }) => (
                              <label key={v} className="flex items-center gap-1.5 cursor-pointer">
                                <input type="radio" name={`ob-${a.issuance_id}`} value={v} checked={st.action === v} onChange={() => upd({ action: v })} className="accent-slate-900" />
                                <span className={`text-xs ${v === 'absconded' ? 'text-red-600 font-medium' : 'text-slate-700'}`}>{l}</span>
                              </label>
                            ))}
                          </div>
                          {st.action === 'returning' && (
                            <div className="grid grid-cols-2 gap-2">
                              <div>
                                <label className="text-xs text-slate-500">Qty</label>
                                <Input type="number" min="1" max={a.quantity_outstanding} value={st.qty} onChange={e => upd({ qty: e.target.value })} className="h-8 text-sm" />
                              </div>
                              <div>
                                <label className="text-xs text-slate-500">Condition</label>
                                <select value={st.condition} onChange={e => upd({ condition: e.target.value })} className="w-full border rounded-md px-2 py-1.5 text-sm bg-white border-slate-200">
                                  {['good', 'fair', 'poor', 'damaged'].map(c => <option key={c} value={c}>{c.charAt(0).toUpperCase() + c.slice(1)}</option>)}
                                </select>
                              </div>
                              <div className="col-span-2">
                                <Input placeholder="Notes (optional)" value={st.notes} onChange={e => upd({ notes: e.target.value })} className="h-8 text-sm" />
                              </div>
                            </div>
                          )}
                          {st.action === 'absconded' && (
                            <div>
                              <div className="flex items-center gap-1.5 mb-1.5 text-xs text-red-600">
                                <AlertTriangle className="w-3 h-3" />Will write off from inventory
                              </div>
                              <Input placeholder="Notes (required)" value={st.notes} onChange={e => upd({ notes: e.target.value })} className={`h-8 text-sm ${!st.notes?.trim() ? 'border-red-300' : ''}`} />
                            </div>
                          )}
                        </div>
                      );
                    })}
                    {canAbscondUnits ? (
                      <UnitHandlingList
                        units={heldUnits}
                        state={offboardUnitState}
                        setState={setOffboardUnitState}
                        canAbscond={canAbscondUnits}
                        employeeRegionId={employee?.region_id}
                        date={offboardUnitDate}
                        setDate={setOffboardUnitDate}
                        storeId={offboardUnitStore}
                        setStoreId={setOffboardUnitStore}
                      />
                    ) : heldUnits.length > 0 && (
                      <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800">
                        {heldUnits.length} individually tracked unit{heldUnits.length !== 1 ? 's' : ''} ({heldUnits.map(u => u.unit_code).join(', ')}) will stay with this guard. Return them from the Assets tab first, or ask admin, director or HR to offboard.
                      </div>
                    )}
                    <div className="flex gap-2 pt-2">
                      <PermissionGate module="hr" action="edit"><Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleStep2Next}>Next →</Button></PermissionGate>
                      <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => setOffboardStep(1)}>← Back</Button></PermissionGate>
                    </div>
                  </>
                )}

                {/* ── STEP 3: Confirm ── */}
                {offboardStep === 3 && (
                  <>
                    <div className="space-y-3 text-sm">
                      {/* Employee summary */}
                      <div className="p-3 bg-slate-50 rounded-lg space-y-1">
                        <p className="font-semibold text-slate-900">{employee.first_name} {employee.last_name}</p>
                        <p className="text-slate-500">{employee.employee_id}{employee.guard_no ? ` · Guard #${employee.guard_no}` : ''}</p>
                        <p className="text-slate-600">Reason: <span className="font-medium">{DEPARTURE_REASON_OPTIONS.find(o => o.value === offboardForm.departure_reason)?.label || offboardForm.departure_reason}</span></p>
                        <p className="text-slate-600">Last day: <span className="font-medium">{formatDate(offboardForm.last_working_date)}</span></p>
                      </div>
                      <OffboardLeaveWarning employeeId={employee.id} lastWorkingDate={offboardForm.last_working_date} />

                      {/* What will happen */}
                      <div className="space-y-2">
                        {offboardForm.end_active_contract && (
                          <div className="flex items-center gap-2 text-slate-700">
                            <CheckCircle className="w-4 h-4 text-emerald-500 shrink-0" />
                            Contract: terminated
                          </div>
                        )}
                        {employee.current_site_id && (
                          <div className="flex items-center gap-2 text-slate-700">
                            <CheckCircle className="w-4 h-4 text-emerald-500 shrink-0" />
                            Site: removed from {employee.current_site_name || 'current site'}
                          </div>
                        )}

                        {outstandingAssets.length > 0 && (
                          <div className="border-t border-slate-200 pt-2 space-y-1.5">
                            {isAbscondedDeparture ? (
                              <div className="flex items-center gap-2 text-red-700">
                                <AlertTriangle className="w-4 h-4 shrink-0" />
                                Assets absconded: {outstandingAssets.length}
                                {abscondedValue > 0 && <span className="text-xs text-red-500">({formatTZS(abscondedValue)})</span>}
                              </div>
                            ) : (
                              <>
                                {returningItems.length > 0 && (
                                  <div className="flex items-center gap-2 text-emerald-700">
                                    <CheckCircle className="w-4 h-4 shrink-0" />
                                    Assets returning: {returningItems.length}
                                  </div>
                                )}
                                {abscondingItems.length > 0 && (
                                  <div className="flex items-center gap-2 text-red-700">
                                    <AlertTriangle className="w-4 h-4 shrink-0" />
                                    Assets absconded: {abscondingItems.length}
                                    {abscondedValue > 0 && <span className="text-xs text-red-500">({formatTZS(abscondedValue)})</span>}
                                  </div>
                                )}
                                {notYetItems.length > 0 && (
                                  <div className="flex items-center gap-2 text-amber-700">
                                    <AlertTriangle className="w-4 h-4 shrink-0" />
                                    Assets outstanding: {notYetItems.length} (not yet returned)
                                  </div>
                                )}
                              </>
                            )}
                          </div>
                        )}
                        {heldUnits.length > 0 && (
                          <div className="border-t border-slate-200 pt-2 space-y-1.5">
                            {isAbscondedDeparture ? (
                              <div className="flex items-center gap-2 text-red-700">
                                <AlertTriangle className="w-4 h-4 shrink-0" />
                                Units absconded: {heldUnits.length}
                              </div>
                            ) : (
                              <>
                                {unitReturning > 0 && <div className="flex items-center gap-2 text-emerald-700"><CheckCircle className="w-4 h-4 shrink-0" />Units returning: {unitReturning}</div>}
                                {unitAbsconding > 0 && <div className="flex items-center gap-2 text-red-700"><AlertTriangle className="w-4 h-4 shrink-0" />Units absconded: {unitAbsconding}</div>}
                                {heldUnits.length - unitReturning - unitAbsconding > 0 && (
                                  <div className="flex items-center gap-2 text-amber-700"><AlertTriangle className="w-4 h-4 shrink-0" />Units outstanding: {heldUnits.length - unitReturning - unitAbsconding} (not yet returned)</div>
                                )}
                              </>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex gap-2 pt-2">
                      <PermissionGate module="hr" action="edit"><Button
                        className="bg-red-600 hover:bg-red-700 text-white"
                        disabled={offboardMutation.isPending}
                        onClick={handleSubmit}
                      >
                        {offboardMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <XCircle className="w-4 h-4 mr-2" />}
                        Confirm Offboarding
                      </Button></PermissionGate>
                      <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => setOffboardStep(showAssetStep ? 2 : 1)}>← Back</Button></PermissionGate>
                    </div>
                  </>
                )}

              </CardContent>
            </Card>
          </div>
        );
      })()}

      {/* Rehire Modal */}
      {showRehireModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-lg text-emerald-600">Rehire Employee</CardTitle>
                <button onClick={() => { setShowRehireModal(false); setRehireForm({ rehire_date: '', notes: '' }); }}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {employee.total_employment_periods > 0 && (
                <div className="rounded-lg bg-blue-50 border border-blue-100 px-4 py-3 text-sm text-blue-800">
                  This employee has had <strong>{employee.total_employment_periods}</strong> previous employment period{employee.total_employment_periods !== 1 ? 's' : ''}.
                </div>
              )}
              <div className="space-y-1">
                <Label>Rehire Date *</Label>
                <Input type="date" value={rehireForm.rehire_date} onChange={e => setRehireForm(f => ({ ...f, rehire_date: e.target.value }))} />
              </div>
              <div className="space-y-1">
                <Label>Notes</Label>
                <Input value={rehireForm.notes} onChange={e => setRehireForm(f => ({ ...f, notes: e.target.value }))} placeholder="Optional notes" />
              </div>
              <div className="flex gap-2 pt-2">
                <PermissionGate module="hr" action="edit"><Button
                  className="bg-emerald-600 hover:bg-emerald-700 text-white"
                  disabled={rehireMutation.isPending}
                  onClick={() => {
                    if (!rehireForm.rehire_date) { toast.error('Rehire date is required'); return; }
                    rehireMutation.mutate(rehireForm);
                  }}
                >
                  {rehireMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <CheckCircle className="w-4 h-4 mr-2" />}
                  Rehire
                </Button></PermissionGate>
                <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setShowRehireModal(false); setRehireForm({ rehire_date: '', notes: '' }); }}>Cancel</Button></PermissionGate>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {showPhotoModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 px-4 py-6" onClick={() => setShowPhotoModal(false)}>
          <div className="w-full max-w-3xl rounded-lg bg-white shadow-xl" onClick={(event) => event.stopPropagation()}>
            <div className="flex items-center justify-between border-b px-4 py-3">
              <h3 className="font-semibold text-slate-900">Profile Photo</h3>
              <button type="button" onClick={() => setShowPhotoModal(false)} className="rounded-md p-1 text-slate-400 hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-900">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4">
              {avatarSrc ? (
                <div className="mx-auto aspect-square w-full max-w-xl overflow-hidden rounded-lg bg-slate-100">
                  <img src={avatarSrc} alt={employee.full_name} className="h-full w-full object-contain" onError={handleRefreshPhoto} />
                </div>
              ) : (
                <div
                  className="mx-auto flex aspect-square w-full max-w-xl items-center justify-center rounded-lg text-6xl font-semibold text-white"
                  style={{ backgroundColor: `hsl(${[...employee.full_name].reduce((a, c) => a + c.charCodeAt(0), 0) % 360}, 55%, 42%)` }}
                >
                  {employee.first_name?.[0]}{employee.last_name?.[0]}
                </div>
              )}
            </div>
            <div className="flex flex-col-reverse gap-2 border-t px-4 py-3 sm:flex-row sm:justify-end">
              <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { if (!isSiteManager) fileInputRef.current?.click(); }} disabled={uploadPhoto.isPending || deletePhoto.isPending}>
                {uploadPhoto.isPending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />}
                {avatarSrc ? 'Upload Another' : 'Upload Photo'}
              </Button></PermissionGate>
              {avatarSrc && (
                <PermissionGate module="hr" action="edit"><Button variant="outline" className="text-red-600 hover:text-red-700 hover:bg-red-50" onClick={() => deletePhoto.mutate()} disabled={uploadPhoto.isPending || deletePhoto.isPending}>
                  {deletePhoto.isPending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Trash2 className="w-4 h-4 mr-2" />}
                  Remove
                </Button></PermissionGate>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Bulk Return Modal */}
      {showReturnModal && (() => {
        const assets = (assetsQuery.data || []).filter(a => a.quantity_outstanding > 0 && a.return_status !== 'absconded');
        const returning = assets.filter(a => returnState[a.issuance_id]?.action === 'returning');
        const absconding = assets.filter(a => returnState[a.issuance_id]?.action === 'absconded');
        const outstanding = assets.filter(a => !returnState[a.issuance_id] || returnState[a.issuance_id].action === 'skip');
        const unitReturning = heldUnits.filter(u => unitState[u.unit_id]?.action === 'returning').length;
        const unitAbsconding = heldUnits.filter(u => unitState[u.unit_id]?.action === 'absconded').length;
        const unitOutstanding = heldUnits.length - unitReturning - unitAbsconding;
        const abscondedValue = absconding.reduce((s, a) => {
          const qty = parseInt(a.quantity_outstanding, 10) || 0;
          return s + qty * (a.unit_cost || 0);
        }, 0);

        const handleSubmit = () => {
          const returns = returning.map(a => ({
            issuance_id: a.issuance_id,
            quantity_returned: parseInt(returnState[a.issuance_id]?.qty, 10) || a.quantity_outstanding,
            return_condition: returnState[a.issuance_id]?.condition || 'good',
            notes: returnState[a.issuance_id]?.notes || null,
          }));
          const absconded = absconding.map(a => ({
            issuance_id: a.issuance_id,
            quantity_absconded: a.quantity_outstanding,
            notes: returnState[a.issuance_id]?.notes || null,
          }));
          const unitPayload = buildUnitPayload(heldUnits, unitState, unitDate, unitStoreId);
          if (!returns.length && !absconded.length && !unitPayload.unit_returns) {
            toast.error('Select at least one item to return or mark absconded');
            return;
          }
          const unitIssue = unitProblem(heldUnits, unitState, unitDate);
          if (unitIssue) { toast.error(unitIssue); return; }
          const missingNotes = absconding.find(a => !returnState[a.issuance_id]?.notes?.trim());
          if (missingNotes) {
            toast.error('Notes are required for absconded items');
            return;
          }
          bulkReturnMutation.mutate({ returns, absconded, ...unitPayload });
        };

        return (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
            <div className="bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[90vh] flex flex-col">
              <div className="flex items-center justify-between px-6 py-4 border-b">
                <h3 className="font-semibold text-slate-900 text-lg">Return Assets</h3>
                <button onClick={() => { setShowReturnModal(false); setReturnState({}); setUnitState({}); setUnitStoreId(''); }}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
              </div>

              <div className="flex-1 overflow-y-auto p-6 space-y-4">
                {assets.map(a => {
                  const st = returnState[a.issuance_id] || { action: 'skip', qty: String(a.quantity_outstanding), condition: 'good', notes: '' };
                  const update = (patch) => setReturnState(prev => ({ ...prev, [a.issuance_id]: { ...st, ...patch } }));
                  return (
                    <div key={a.issuance_id} className="border border-slate-200 rounded-lg p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <div>
                          <p className="font-medium text-slate-900">{a.item_name}</p>
                          <p className="text-xs text-slate-500">{a.asset_type_name} · {a.quantity_outstanding} outstanding</p>
                        </div>
                      </div>
                      <div className="flex flex-col sm:flex-row gap-3">
                        {[
                          { value: 'returning', label: 'Returning' },
                          { value: 'absconded', label: 'Mark Absconded' },
                          { value: 'skip', label: 'Not yet' },
                        ].map(({ value, label }) => (
                          <label key={value} className="flex items-center gap-2 cursor-pointer">
                            <input type="radio" name={`action-${a.issuance_id}`} value={value} checked={st.action === value} onChange={() => update({ action: value })} className="accent-slate-900" />
                            <span className={`text-sm ${value === 'absconded' ? 'text-red-600 font-medium' : 'text-slate-700'}`}>{label}</span>
                          </label>
                        ))}
                      </div>
                      {st.action === 'returning' && (
                        <div className="grid grid-cols-2 gap-3 pt-1">
                          <div className="space-y-1">
                            <label className="text-xs text-slate-500 font-medium">Quantity</label>
                            <Input
                              type="number"
                              min="1"
                              max={a.quantity_outstanding}
                              value={st.qty}
                              onChange={e => update({ qty: e.target.value })}
                            />
                          </div>
                          <div className="space-y-1">
                            <label className="text-xs text-slate-500 font-medium">Condition</label>
                            <select
                              value={st.condition}
                              onChange={e => update({ condition: e.target.value })}
                              className="w-full border rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 border-slate-200"
                            >
                              <option value="good">Good</option>
                              <option value="fair">Fair</option>
                              <option value="poor">Poor</option>
                              <option value="damaged">Damaged</option>
                            </select>
                          </div>
                          <div className="col-span-2 space-y-1">
                            <label className="text-xs text-slate-500 font-medium">Notes</label>
                            <Input placeholder="Optional" value={st.notes} onChange={e => update({ notes: e.target.value })} />
                          </div>
                        </div>
                      )}
                      {st.action === 'absconded' && (
                        <div className="space-y-2 pt-1">
                          <div className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">
                            <AlertTriangle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
                            Will write off from inventory permanently
                          </div>
                          <div className="space-y-1">
                            <label className="text-xs text-slate-500 font-medium">Notes <span className="text-red-500">*</span></label>
                            <Input placeholder="Describe the absconding incident" value={st.notes} onChange={e => update({ notes: e.target.value })} className={!st.notes?.trim() ? 'border-red-300' : ''} />
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
                <UnitHandlingList
                  units={heldUnits}
                  state={unitState}
                  setState={setUnitState}
                  canAbscond={canAbscondUnits}
                  employeeRegionId={employee?.region_id}
                  date={unitDate}
                  setDate={setUnitDate}
                  storeId={unitStoreId}
                  setStoreId={setUnitStoreId}
                />
              </div>

              {/* Summary footer */}
              <div className="border-t px-6 py-4 space-y-3">
                <div className="flex items-center gap-6 text-sm text-slate-600">
                  <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-emerald-500 inline-block" />Returning: <strong>{returning.length + unitReturning}</strong></span>
                  <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-red-500 inline-block" />Absconded: <strong>{absconding.length + unitAbsconding}</strong>{abscondedValue > 0 && <span className="text-red-600 ml-1">({formatTZS(abscondedValue)})</span>}</span>
                  <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-slate-300 inline-block" />Outstanding: <strong>{outstanding.length + unitOutstanding}</strong></span>
                </div>
                <div className="flex gap-2">
                  <PermissionGate module="hr" action="edit"><Button
                    className="bg-[#0F172A] hover:bg-slate-800"
                    disabled={bulkReturnMutation.isPending}
                    onClick={handleSubmit}
                  >
                    {bulkReturnMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <ArrowRightLeft className="w-4 h-4 mr-2" />}
                    Confirm Return
                  </Button></PermissionGate>
                  <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => { setShowReturnModal(false); setReturnState({}); setUnitState({}); setUnitStoreId(''); }}>Cancel</Button></PermissionGate>
                </div>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Upload Document Modal */}
      {showUploadModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-md mx-4">
            <div className="flex items-center justify-between px-6 py-4 border-b">
              <h3 className="font-semibold text-slate-900">Upload Document</h3>
              <button onClick={() => setShowUploadModal(false)}><X className="w-5 h-5 text-slate-400 hover:text-slate-700" /></button>
            </div>
            <div className="p-6 space-y-4">
              {/* File picker */}
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">File *</label>
                <div
                  className={`border-2 border-dashed rounded-lg p-4 text-center cursor-pointer transition-colors ${uploadForm.file ? 'border-emerald-400 bg-emerald-50' : 'border-slate-200 hover:border-slate-400'} ${uploadErrors.file ? 'border-red-400' : ''}`}
                  onClick={() => document.getElementById('doc-file-input').click()}
                  onDragOver={e => e.preventDefault()}
                  onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setUploadForm(u => ({ ...u, file: f })); }}
                >
                  {uploadForm.file ? (
                    <div className="flex items-center justify-center gap-2 text-emerald-700">
                      <File className="w-4 h-4" />
                      <span className="text-sm font-medium truncate max-w-xs">{uploadForm.file.name}</span>
                      <span className="text-xs text-slate-500">({formatFileSize(uploadForm.file.size)})</span>
                    </div>
                  ) : (
                    <>
                      <Upload className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                      <p className="text-sm text-slate-500">Drag & drop or click to browse</p>
                      <p className="text-xs text-slate-400 mt-1">PDF, JPG, PNG, WEBP — max 20 MB</p>
                    </>
                  )}
                </div>
                <input id="doc-file-input" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" className="hidden"
                  onChange={e => { const f = e.target.files?.[0]; if (f) setUploadForm(u => ({ ...u, file: f })); }} />
                {uploadErrors.file && <p className="text-xs text-red-600 mt-1">{uploadErrors.file}</p>}
              </div>

              {/* Document type */}
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Document Type *</label>
                <select
                  value={uploadForm.document_type}
                  onChange={e => setUploadForm(u => ({ ...u, document_type: e.target.value }))}
                  className={`w-full border rounded-md px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 ${uploadErrors.document_type ? 'border-red-500' : 'border-slate-200'}`}
                >
                  <option value="">Select type...</option>
                  <option value="national_id">National ID</option>
                  <option value="referee_id">Referee ID Copy</option>
                  <option value="next_of_kin_id">Next of Kin ID</option>
                  <option value="contract">Contract Document</option>
                  <option value="certificate">Certificate / Qualification</option>
                  <option value="disciplinary_letter">Disciplinary Letter</option>
                  <option value="other">Other</option>
                </select>
                {uploadErrors.document_type && <p className="text-xs text-red-600 mt-1">{uploadErrors.document_type}</p>}
              </div>

              {/* Title */}
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Title *</label>
                <Input
                  value={uploadForm.title}
                  onChange={e => setUploadForm(u => ({ ...u, title: e.target.value }))}
                  placeholder='e.g. "NIDA Card"'
                  className={uploadErrors.title ? 'border-red-500' : ''}
                />
                {uploadErrors.title && <p className="text-xs text-red-600 mt-1">{uploadErrors.title}</p>}
              </div>

              {/* Notes */}
              <div>
                <label className="text-sm font-medium text-slate-700 block mb-1">Notes</label>
                <Input value={uploadForm.notes} onChange={e => setUploadForm(u => ({ ...u, notes: e.target.value }))} placeholder="Optional" />
              </div>

              {/* Progress bar */}
              {uploadProgress && (
                <div className="w-full bg-slate-100 rounded-full h-2">
                  <div className="bg-slate-900 h-2 rounded-full animate-pulse w-3/4" />
                </div>
              )}

              <div className="flex gap-2 pt-2">
                <PermissionGate module="hr" action="edit"><Button
                  className="bg-[#0F172A] hover:bg-slate-800"
                  disabled={uploadProgress}
                  onClick={async () => {
                    const e = {};
                    if (!uploadForm.file) e.file = 'Select a file';
                    if (!uploadForm.document_type) e.document_type = 'Select a document type';
                    if (!uploadForm.title.trim()) e.title = 'Title is required';
                    if (Object.keys(e).length) { setUploadErrors(e); return; }
                    setUploadProgress(true);
                    try {
                      await storageService.uploadDocument(id, uploadForm.file, uploadForm.document_type, uploadForm.title, uploadForm.notes || null);
                      refresh('documents');
                      toast.success('Document uploaded');
                      setShowUploadModal(false);
                    } catch (err) {
                      toast.error(formatApiError(err, 'Upload failed'));
                    } finally {
                      setUploadProgress(false);
                    }
                  }}
                >
                  {uploadProgress ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Upload className="w-4 h-4 mr-2" />}
                  Upload
                </Button></PermissionGate>
                <PermissionGate module="hr" action="edit"><Button variant="outline" onClick={() => setShowUploadModal(false)}>Cancel</Button></PermissionGate>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default EmployeeDetail;
