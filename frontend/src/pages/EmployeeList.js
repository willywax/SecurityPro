import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useFilterState } from '@/hooks/useFilterState';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../components/ui/select';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/table';
import { Badge } from '../components/ui/badge';
import { Card, CardContent } from '../components/ui/card';
import { Search, Plus, ChevronLeft, ChevronRight, User, Phone, Mail, Loader2, AlertTriangle, X, ArrowUp, ArrowDown, ArrowUpDown } from 'lucide-react';
import employeeService from '@/services/employeeService';
import regionService from '@/services/regionService';
import zoneService from '@/services/zoneService';
import reportService from '@/services/reportService';
import { API_BASE_URL } from '@/lib/api';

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

const kitScoreColor = (kitScore, kitComplete) => {
  if (!kitScore) return 'bg-slate-100 text-slate-500 border-slate-200';
  if (kitComplete) return 'bg-emerald-100 text-emerald-700 border-emerald-200';
  const [issued, total] = kitScore.split('/').map(Number);
  if (!total) return 'bg-slate-100 text-slate-500 border-slate-200';
  return issued / total >= 0.75
    ? 'bg-amber-100 text-amber-700 border-amber-200'
    : 'bg-red-100 text-red-700 border-red-200';
};

const completionDotColor = (percent) => {
  if (percent == null) return 'bg-slate-300';
  if (percent >= 100) return 'bg-emerald-500';
  if (percent >= 75) return 'bg-amber-500';
  return 'bg-red-500';
};

const ProfileCompletionCell = ({ percent }) => (
  <div className="flex items-center gap-2">
    <span className={`w-2 h-2 rounded-full shrink-0 ${completionDotColor(percent)}`} />
    <span className="text-sm text-slate-700">{percent != null ? `${percent}%` : '—'}</span>
  </div>
);

const EmployeeAvatar = ({ employee, size = 'md' }) => {
  const sizeClasses = {
    sm: 'w-8 h-8 text-xs',
    md: 'w-10 h-10 text-sm',
    lg: 'w-12 h-12 text-base',
  };
  const initials = `${employee.first_name?.[0] || ''}${employee.last_name?.[0] || ''}`.toUpperCase();
  const colors = ['bg-blue-500', 'bg-emerald-500', 'bg-amber-500', 'bg-rose-500', 'bg-cyan-500', 'bg-indigo-500'];
  const background = colors[(employee.first_name?.charCodeAt(0) || 0) % colors.length];

  const photoSrc = employee.photo_url || employee.profile_photo;

  if (photoSrc) {
    const src = photoSrc.startsWith('http')
      ? photoSrc
      : `${API_BASE_URL}${photoSrc}`;

    return <img src={src} alt={employee.full_name} className={`${sizeClasses[size]} rounded-full object-cover flex-shrink-0`} loading="lazy" />;
  }

  return (
    <div className={`${sizeClasses[size]} ${background} rounded-full flex items-center justify-center flex-shrink-0`}>
      <span className="font-medium text-white">{initials}</span>
    </div>
  );
};

const FILTER_DEFAULTS = {
  search: '',
  status: 'all',
  availability: 'all',
  zone: 'all',
  region: 'all',
  kit: 'all',
  completion: 'all',
  sort_by: '',
  sort_order: 'desc',
  page: '1',
};

const EmployeeList = () => {
  const navigate = useNavigate();
  const { filters, setFilters, setFilter, clearFilters, hasActiveFilters } = useFilterState(FILTER_DEFAULTS);
  const [bannerDismissed, setBannerDismissed] = useState(
    () => sessionStorage.getItem('contractExpiryDismissed') === '1'
  );

  const contractExpiryQuery = useQuery({
    queryKey: ['contract-expiry'],
    queryFn: () => reportService.getContractExpiry(),
    staleTime: 5 * 60 * 1000,
  });
  const expiryCount = contractExpiryQuery.data?.within_30_days || 0;

  const dismissBanner = () => {
    sessionStorage.setItem('contractExpiryDismissed', '1');
    setBannerDismissed(true);
  };

  const search = filters.search;
  const statusFilter = filters.status;
  const availabilityFilter = filters.availability;
  const regionFilter = filters.region;
  const zoneFilter = filters.zone;
  const kitFilter = filters.kit;
  const completionFilter = filters.completion;
  const sortBy = filters.sort_by || null;
  const sortOrder = filters.sort_order;
  const page = Number(filters.page);

  const [debouncedSearch, setDebouncedSearch] = useState(search);

  const toggleCompletionSort = () => {
    if (sortBy !== 'completion_percent') {
      setFilters({ sort_by: 'completion_percent', sort_order: 'asc', page: '1' });
    } else {
      setFilters({ sort_order: sortOrder === 'asc' ? 'desc' : 'asc', page: '1' });
    }
  };

  const zonesQuery = useQuery({ queryKey: ['zones', 'filter'], queryFn: () => zoneService.getAll() });
  const regionsQuery = useQuery({
    queryKey: ['regions', 'filter', zoneFilter],
    queryFn: () => regionService.getAll({ zone_id: zoneFilter !== 'all' ? zoneFilter : undefined }),
  });
  const zones = zonesQuery.data || [];
  const regions = regionsQuery.data || [];
  const pageSize = 10;

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['employees', { page, pageSize, search: debouncedSearch, statusFilter, availabilityFilter, regionFilter, zoneFilter, kitFilter, completionFilter, sortBy, sortOrder }],
    queryFn: () =>
      employeeService.getAll({
        page,
        page_size: pageSize,
        search: debouncedSearch || undefined,
        status_filter: statusFilter !== 'all' ? statusFilter : undefined,
        availability_status: availabilityFilter !== 'all' ? availabilityFilter : undefined,
        region_id: regionFilter !== 'all' ? regionFilter : undefined,
        zone_id: regionFilter === 'all' && zoneFilter !== 'all' ? zoneFilter : undefined,
        kit_status: kitFilter !== 'all' ? kitFilter : undefined,
        completion_status: completionFilter !== 'all' ? completionFilter : undefined,
        sort_by: sortBy || undefined,
        sort_order: sortBy ? sortOrder : undefined,
      }),
  });

  const employees = data?.data || [];
  const total = data?.total || 0;
  const totalPages = data?.totalPages || 1;

  return (
    <div className="space-y-6" data-testid="employees-page">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Employees</h1>
          <p className="text-slate-500 text-sm mt-1">Manage your workforce records</p>
        </div>
        <Link to="/employees/new">
          <Button className="bg-[#0F172A] hover:bg-slate-800" data-testid="btn-add-employee">
            <Plus className="w-4 h-4 mr-2" />
            Add Employee
          </Button>
        </Link>
      </div>

      {/* Contract expiry banner */}
      {!bannerDismissed && expiryCount > 0 && (
        <div className="flex items-center justify-between gap-3 px-4 py-3 bg-amber-50 border border-amber-200 rounded-lg">
          <div className="flex items-center gap-2.5 min-w-0">
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
            <span className="text-sm text-amber-800">
              <strong>{expiryCount}</strong> contract{expiryCount !== 1 ? 's' : ''} expiring in the next 30 days
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() => navigate('/reports/employees?contractExpiry=30')}
              className="text-xs font-medium text-amber-700 underline hover:text-amber-900"
            >
              View Contracts
            </button>
            <button
              onClick={dismissBanner}
              className="text-amber-500 hover:text-amber-700"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <Input
            type="search"
            placeholder="Search by name, phone, ID..."
            value={search}
            onChange={(event) => {
              setFilters({ search: event.target.value, page: '1' });
            }}
            className="pl-9"
            data-testid="input-search-employees"
          />
        </div>
        <Select value={statusFilter} onValueChange={(value) => setFilters({ status: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[160px]" data-testid="select-status-filter">
            <SelectValue placeholder="All Statuses" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Statuses</SelectItem>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="rehired">Rehired</SelectItem>
            <SelectItem value="on_leave">On Leave</SelectItem>
            <SelectItem value="inactive">Inactive</SelectItem>
            <SelectItem value="resigned">Resigned</SelectItem>
            <SelectItem value="terminated">Terminated</SelectItem>
            <SelectItem value="absconded">Absconded</SelectItem>
          </SelectContent>
        </Select>
        <Select value={availabilityFilter} onValueChange={(value) => setFilters({ availability: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[160px]">
            <SelectValue placeholder="All Availability" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Availability</SelectItem>
            <SelectItem value="available">Available</SelectItem>
            <SelectItem value="allocated">Allocated</SelectItem>
          </SelectContent>
        </Select>
        <Select value={zoneFilter} onValueChange={(value) => setFilters({ zone: value, region: 'all', page: '1' })}>
          <SelectTrigger className="w-full sm:w-[160px]">
            <SelectValue placeholder="All Zones" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Zones</SelectItem>
            {zones.map((z) => <SelectItem key={z.id} value={z.id}>{z.zone_name}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={regionFilter} onValueChange={(value) => setFilters({ region: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[160px]">
            <SelectValue placeholder="All Regions" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Regions</SelectItem>
            {regions.map((r) => <SelectItem key={r.id} value={r.id}>{r.region_name}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={kitFilter} onValueChange={(value) => setFilters({ kit: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[160px]">
            <SelectValue placeholder="Kit Status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Kit Status</SelectItem>
            <SelectItem value="complete">Complete</SelectItem>
            <SelectItem value="incomplete">Incomplete</SelectItem>
            <SelectItem value="missing_required">Missing Required</SelectItem>
          </SelectContent>
        </Select>
        <Select value={completionFilter} onValueChange={(value) => setFilters({ completion: value, page: '1' })}>
          <SelectTrigger className="w-full sm:w-[180px]" data-testid="select-completion-filter">
            <SelectValue placeholder="Profile Completion" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Profile Completion</SelectItem>
            <SelectItem value="complete">Complete (100%)</SelectItem>
            <SelectItem value="nearly_complete">Nearly Complete (75%+)</SelectItem>
            <SelectItem value="incomplete">Incomplete (under 75%)</SelectItem>
          </SelectContent>
        </Select>
        {hasActiveFilters && (
          <Button variant="ghost" onClick={clearFilters} className="text-gray-500">
            Clear Filters
          </Button>
        )}
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="w-8 h-8 animate-spin text-slate-400" />
        </div>
      ) : isError ? (
        <Card className="border-red-200">
          <CardContent className="py-12 text-center text-red-600">
            {error?.response?.data?.detail || 'Failed to load employees'}
          </CardContent>
        </Card>
      ) : employees.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="py-12 text-center">
            <User className="w-12 h-12 text-slate-300 mx-auto mb-4" />
            <h3 className="text-lg font-medium text-slate-900 mb-1">No employees found</h3>
            <p className="text-slate-500 text-sm mb-4">
              {search || statusFilter !== 'all' || availabilityFilter !== 'all' || zoneFilter !== 'all' || regionFilter !== 'all' || kitFilter !== 'all' || completionFilter !== 'all'
                ? 'Try adjusting your search or filters'
                : 'Get started by adding your first employee'}
            </p>
            {!search && statusFilter === 'all' && availabilityFilter === 'all' && zoneFilter === 'all' && regionFilter === 'all' && kitFilter === 'all' && completionFilter === 'all' && (
              <Link to="/employees/new">
                <Button className="bg-[#0F172A] hover:bg-slate-800">
                  <Plus className="w-4 h-4 mr-2" />
                  Add Employee
                </Button>
              </Link>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="hidden md:block bg-white rounded-lg border border-slate-200 overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow className="bg-slate-50">
                  <TableHead className="font-semibold">Employee</TableHead>
                  <TableHead className="font-semibold">ID / Guard No</TableHead>
                  <TableHead className="font-semibold">Contact</TableHead>
                  <TableHead className="font-semibold">Region / Zone</TableHead>
                  <TableHead className="font-semibold">Current Site</TableHead>
                  <TableHead className="font-semibold">Availability</TableHead>
                  <TableHead className="font-semibold">Status</TableHead>
                  <TableHead className="font-semibold">Kit</TableHead>
                  <TableHead
                    className="font-semibold cursor-pointer select-none"
                    onClick={toggleCompletionSort}
                    data-testid="th-sort-completion"
                  >
                    <span className="inline-flex items-center gap-1">
                      Profile
                      {sortBy === 'completion_percent'
                        ? (sortOrder === 'asc' ? <ArrowUp className="w-3.5 h-3.5" /> : <ArrowDown className="w-3.5 h-3.5" />)
                        : <ArrowUpDown className="w-3.5 h-3.5 text-slate-300" />}
                    </span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {employees.map((employee) => (
                  <TableRow
                    key={employee.id}
                    className="hover:bg-slate-50 cursor-pointer"
                    onClick={() => navigate(`/employees/${employee.id}`)}
                    data-testid={`employee-row-${employee.id}`}
                  >
                    <TableCell>
                      <div className="flex items-center gap-3">
                        <EmployeeAvatar employee={employee} size="md" />
                        <div>
                          <p className="font-medium text-slate-900">{employee.full_name}</p>
                          {employee.email && <p className="text-sm text-slate-500">{employee.email}</p>}
                        </div>
                      </div>
                    </TableCell>
                    <TableCell>
                      <p className="text-slate-900">{employee.employee_id}</p>
                      {employee.guard_no && <p className="text-sm text-slate-500">Guard #{employee.guard_no}</p>}
                    </TableCell>
                    <TableCell>{employee.phone_1 ? <p className="text-slate-600">{employee.phone_1}</p> : '-'}</TableCell>
                    <TableCell>
                      {employee.region_name ? (
                        <div>
                          <p className="text-slate-900 text-sm">{employee.region_name}</p>
                          {employee.zone_name && <p className="text-slate-400 text-xs">{employee.zone_name}</p>}
                        </div>
                      ) : '-'}
                    </TableCell>
                    <TableCell>
                      {employee.current_site_name
                        ? <p className="text-slate-800 text-sm">{employee.current_site_name}</p>
                        : <span className="text-slate-400 text-sm">—</span>}
                    </TableCell>
                    <TableCell>
                      {employee.availability_status === 'allocated'
                        ? <Badge className="bg-blue-100 text-blue-700 border-blue-200 font-normal">Allocated</Badge>
                        : <Badge className="bg-emerald-100 text-emerald-700 border-emerald-200 font-normal">Available</Badge>}
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline" className={statusColors[employee.employment_status]}>
                        {statusLabels[employee.employment_status] || employee.employment_status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline" className={kitScoreColor(employee.kit_score, employee.kit_complete)}>
                        {employee.kit_score || '—'}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <ProfileCompletionCell percent={employee.completion_percent} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          <div className="md:hidden space-y-3">
            {employees.map((employee) => (
              <Link key={employee.id} to={`/employees/${employee.id}`} className="block" data-testid={`employee-card-${employee.id}`}>
                <Card className="hover:border-slate-300 transition-colors">
                  <CardContent className="p-4">
                    <div className="flex items-start gap-3">
                      <EmployeeAvatar employee={employee} size="lg" />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="font-medium text-slate-900 truncate">{employee.full_name}</p>
                            <p className="text-sm text-slate-500">{employee.employee_id}</p>
                          </div>
                          <Badge variant="outline" className={`${statusColors[employee.employment_status]} flex-shrink-0`}>
                            {statusLabels[employee.employment_status] || employee.employment_status}
                          </Badge>
                        </div>
                        <div className="mt-2 space-y-1">
                          <p className="text-sm text-slate-600">{employee.address || '-'}</p>
                          <div className="flex flex-wrap gap-3 text-sm text-slate-500">
                            {employee.phone_1 && (
                              <span className="flex items-center gap-1">
                                <Phone className="w-3.5 h-3.5" />
                                {employee.phone_1}
                              </span>
                            )}
                            {employee.email && (
                              <span className="flex items-center gap-1 truncate">
                                <Mail className="w-3.5 h-3.5" />
                                {employee.email}
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <Badge variant="outline" className={kitScoreColor(employee.kit_score, employee.kit_complete)}>
                              Kit: {employee.kit_score || '—'}
                            </Badge>
                            <ProfileCompletionCell percent={employee.completion_percent} />
                          </div>
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-between">
              <p className="text-sm text-slate-500">
                Showing {(page - 1) * pageSize + 1} to {Math.min(page * pageSize, total)} of {total} employees
              </p>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page - 1))} disabled={page <= 1} data-testid="btn-prev-page">
                  <ChevronLeft className="w-4 h-4" />
                </Button>
                <span className="text-sm text-slate-600 min-w-[100px] text-center">Page {page} of {totalPages}</span>
                <Button variant="outline" size="sm" onClick={() => setFilter('page', String(page + 1))} disabled={page >= totalPages} data-testid="btn-next-page">
                  <ChevronRight className="w-4 h-4" />
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default EmployeeList;
