import { COMPANY_MOTTO } from '@/constants/branding';
import { useState, useCallback, useEffect, useRef } from 'react';
import { LoadingButton } from '@/components/common/LoadingButton';
import { useFilterState } from '@/hooks/useFilterState';
import reportService from '@/services/reportService';
import { toast } from 'sonner';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Checkbox } from '@/components/ui/checkbox';
import { Separator } from '@/components/ui/separator';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command';
import {
  Check,
  ChevronsUpDown,
  X,
  FileText,
  Users,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { useZoneScope } from '@/hooks/useZoneScope';
import zoneService from '@/services/zoneService';
import regionService from '@/services/regionService';
import siteService from '@/services/siteService';
import clientService from '@/services/clientService';


// ─── Constants ────────────────────────────────────────────────────────────────

const EMPLOYMENT_STATUS_OPTIONS = [
  { value: 'active', label: 'Active' },
  { value: 'rehired', label: 'Rehired' },
  { value: 'inactive', label: 'Inactive' },
  { value: 'terminated', label: 'Terminated' },
  { value: 'resigned', label: 'Resigned' },
  { value: 'absconded', label: 'Absconded' },
];

const AVAILABILITY_OPTIONS = [
  { value: 'available', label: 'Available' },
  { value: 'allocated', label: 'Allocated' },
];

const CONTRACT_STATUS_OPTIONS = [
  { value: 'active', label: 'Active' },
  { value: 'expired', label: 'Expired' },
  { value: 'terminated', label: 'Terminated' },
  { value: 'no_contract', label: 'No Contract' },
];

const EXPIRY_DAYS = [null, 7, 30, 60, 90];

const TRI_STATE = [
  { label: 'Any', v: null },
  { label: 'Yes', v: true },
  { label: 'No', v: false },
];

const FIELD_CONFIG = [
  { key: 'basic',        label: 'Basic Info',         desc: 'Name, guard no, phone, email',          defaultOn: true },
  { key: 'employment',   label: 'Employment Details',  desc: 'Status, hire date, zone, region, site', defaultOn: true },
  { key: 'bank_details', label: 'Bank Details',        desc: 'Bank, branch, account name & number',   defaultOn: false },
  { key: 'next_of_kin',  label: 'Next of Kin',         desc: 'Name, relationship, phone',             defaultOn: false },
  { key: 'references',   label: 'References',          desc: 'Referee name, relationship, phone',     defaultOn: false },
  { key: 'contract',     label: 'Current Contract',    desc: 'Type, dates, salary',                   defaultOn: false },
  { key: 'assets_issued',label: 'Assets Issued',       desc: 'Item name, quantity, issue date',       defaultOn: false },
  { key: 'phone_numbers',label: 'Phone Numbers Only',  desc: 'Primary & secondary phone',             defaultOn: false },
];

const DEFAULT_FIELDS = Object.fromEntries(FIELD_CONFIG.map((f) => [f.key, f.defaultOn]));

// ─── Sub-components ───────────────────────────────────────────────────────────

/** Popover-based searchable multi-select with tag display. */
const MultiSelect = ({ label, options, selected, onChange }) => {
  const [open, setOpen] = useState(false);

  const toggle = (value) =>
    onChange(
      selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value],
    );

  return (
    <div>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            variant="outline"
            className="w-full justify-between h-9 font-normal text-sm"
          >
            {selected.length === 0 ? (
              <span className="text-slate-400">Select {label}…</span>
            ) : (
              <span className="text-slate-900">
                {selected.length} {label.toLowerCase()} selected
              </span>
            )}
            <ChevronsUpDown className="w-3.5 h-3.5 ml-2 text-slate-400 shrink-0" />
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-72 p-0" align="start">
          <Command>
            <CommandInput placeholder={`Search ${label.toLowerCase()}…`} className="h-9" />
            <CommandList>
              <CommandEmpty>No {label.toLowerCase()} found.</CommandEmpty>
              <CommandGroup>
                {options.map((opt) => (
                  <CommandItem
                    key={opt.value}
                    value={opt.label}
                    onSelect={() => toggle(opt.value)}
                  >
                    <div
                      className={cn(
                        'mr-2 flex h-4 w-4 items-center justify-center rounded-sm border shrink-0',
                        selected.includes(opt.value)
                          ? 'bg-slate-900 border-slate-900'
                          : 'border-slate-300',
                      )}
                    >
                      {selected.includes(opt.value) && (
                        <Check className="w-3 h-3 text-white" />
                      )}
                    </div>
                    <span className="truncate">{opt.label}</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>

      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2">
          {selected.map((v) => {
            const opt = options.find((o) => o.value === v);
            return (
              <Badge
                key={v}
                variant="secondary"
                className="gap-1 py-0 pr-1 text-xs font-normal"
              >
                {opt?.label || v}
                <button
                  type="button"
                  onClick={() => toggle(v)}
                  className="ml-0.5 hover:text-red-500"
                >
                  <X className="w-3 h-3" />
                </button>
              </Badge>
            );
          })}
        </div>
      )}
    </div>
  );
};

/** Inline checkbox row for status arrays. */
const CheckboxGroup = ({ options, selected, onChange }) => {
  const toggle = (value) =>
    onChange(
      selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value],
    );
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-2">
      {options.map((opt) => (
        <label key={opt.value} className="flex items-center gap-2 cursor-pointer select-none">
          <Checkbox
            checked={selected.includes(opt.value)}
            onCheckedChange={() => toggle(opt.value)}
            className="h-4 w-4"
          />
          <span className="text-sm text-slate-700">{opt.label}</span>
        </label>
      ))}
    </div>
  );
};

/** Pill button group — value is compared by identity (handles null/bool). */
const PillGroup = ({ options, value, onChange }) => (
  <div className="flex flex-wrap gap-1.5">
    {options.map(({ label, v }) => (
      <button
        key={label}
        type="button"
        onClick={() => onChange(v)}
        className={cn(
          'px-3 py-1 text-sm rounded-md border transition-colors',
          value === v
            ? 'bg-slate-900 text-white border-slate-900'
            : 'bg-white text-slate-700 border-slate-200 hover:border-slate-400',
        )}
      >
        {label}
      </button>
    ))}
  </div>
);


// ─── Main Page ────────────────────────────────────────────────────────────────

const EmployeeReportPage = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { isFullAccess } = useZoneScope();

  // Seed contract_expiry_within_days from ?contractExpiry= URL param
  const [filters, setFilters] = useState(() => {
    const expiry = searchParams.get('contractExpiry');
    return {
      zone_ids: [],
      region_ids: [],
      site_ids: [],
      client_ids: [],
      employment_status: [],
      availability_status: [],
      contract_status: [],
      contract_expiry_within_days: expiry ? parseInt(expiry, 10) : null,
      has_disciplinary: null,
      has_assets_issued: null,
    };
  });

  const [fields, setFields] = useState(DEFAULT_FIELDS);

  // ── Data for filter dropdowns ───────────────────────────────────────────────
  const zonesQuery = useQuery({
    queryKey: ['zones'],
    queryFn: () => zoneService.getAll(),
    staleTime: 5 * 60 * 1000,
  });
  const regionsQuery = useQuery({
    queryKey: ['regions'],
    queryFn: () => regionService.getAll(),
    staleTime: 5 * 60 * 1000,
  });
  const sitesQuery = useQuery({
    queryKey: ['sites', 'report'],
    queryFn: () => siteService.getAll({ page_size: 200, status_filter: 'active' }),
    staleTime: 5 * 60 * 1000,
  });
  const clientsQuery = useQuery({
    queryKey: ['clients', 'report'],
    queryFn: () => clientService.getAll({ page_size: 100 }),
    staleTime: 5 * 60 * 1000,
  });

  const allZones   = zonesQuery.data   || [];
  const allRegions = regionsQuery.data || [];
  const allSites   = sitesQuery.data?.data   || [];
  const allClients = clientsQuery.data?.data || [];

  // Cascade: regions filtered to selected zones
  const visibleRegions =
    filters.zone_ids.length > 0
      ? allRegions.filter((r) => filters.zone_ids.includes(String(r.zone_id)))
      : allRegions;

  // ── Filter helpers ──────────────────────────────────────────────────────────
  const setFilter = useCallback((key, val) => {
    setFilters((p) => ({ ...p, [key]: val }));
  }, []);

  const clearFilters = useCallback(() => {
    setFilters({
      zone_ids: [],
      region_ids: [],
      site_ids: [],
      client_ids: [],
      employment_status: [],
      availability_status: [],
      contract_status: [],
      contract_expiry_within_days: null,
      has_disciplinary: null,
      has_assets_issued: null,
    });
  }, []);

  const handleGenerate = () => {
    navigate('/reports/employees/results', { state: { filters, fields } });
  };

  const toggleField = useCallback(
    (key) => setFields((p) => ({ ...p, [key]: !p[key] })),
    [],
  );

  const activeFilterCount = [
    filters.zone_ids.length > 0,
    filters.region_ids.length > 0,
    filters.site_ids.length > 0,
    filters.client_ids.length > 0,
    filters.employment_status.length > 0,
    filters.availability_status.length > 0,
    filters.contract_status.length > 0,
    filters.contract_expiry_within_days !== null,
    filters.has_disciplinary !== null,
    filters.has_assets_issued !== null,
  ].filter(Boolean).length;

  return (
    <div className="space-y-6 max-w-5xl" data-testid="employee-report-page">

      {/* Page header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Employee Report Generator
          </h1>
          <p className="text-slate-500 text-sm mt-1">
            Select filters and fields, preview results, then export to CSV or print.
          </p>
        </div>
        {activeFilterCount > 0 && (
          <div className="flex items-center gap-2 mt-1 shrink-0">
            <Badge variant="secondary" className="text-xs font-normal gap-1">
              {activeFilterCount} filter{activeFilterCount !== 1 ? 's' : ''} active
            </Badge>
            <Button
              variant="ghost"
              size="sm"
              onClick={clearFilters}
              className="h-7 px-2 text-xs text-slate-500 hover:text-slate-900"
            >
              <X className="w-3 h-3 mr-1" />
              Clear
            </Button>
          </div>
        )}
      </div>

      {/* ── Step 1: Filters ─────────────────────────────────────────────────── */}
      <Card className="border-slate-200">
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-semibold text-slate-900 flex items-center gap-2">
            <span className="w-6 h-6 rounded-full bg-slate-900 text-white text-xs flex items-center justify-center font-bold shrink-0">
              1
            </span>
            Filter Employees By
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">

          {/* Zone / Region / Site / Client */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {isFullAccess && (
              <div>
                <p className="text-sm font-medium text-slate-700 mb-1.5">Zone</p>
                <MultiSelect
                  label="Zones"
                  options={allZones.map((z) => ({ value: String(z.id), label: z.zone_name }))}
                  selected={filters.zone_ids}
                  onChange={(v) => {
                    setFilters((p) => ({ ...p, zone_ids: v, region_ids: [] }));
                  }}
                />
              </div>
            )}
            <div>
              <p className="text-sm font-medium text-slate-700 mb-1.5">
                Region
                {filters.zone_ids.length > 0 && (
                  <span className="ml-1 text-xs font-normal text-slate-400">(filtered by zone)</span>
                )}
              </p>
              <MultiSelect
                label="Regions"
                options={visibleRegions.map((r) => ({
                  value: String(r.id),
                  label: r.region_name,
                }))}
                selected={filters.region_ids}
                onChange={(v) => setFilter('region_ids', v)}
              />
            </div>
            <div>
              <p className="text-sm font-medium text-slate-700 mb-1.5">Client</p>
              <MultiSelect
                label="Clients"
                options={allClients.map((c) => ({ value: String(c.id), label: c.client_name }))}
                selected={filters.client_ids}
                onChange={(v) => setFilter('client_ids', v)}
              />
            </div>
            <div>
              <p className="text-sm font-medium text-slate-700 mb-1.5">Site</p>
              <MultiSelect
                label="Sites"
                options={allSites.map((s) => ({ value: String(s.id), label: s.site_name }))}
                selected={filters.site_ids}
                onChange={(v) => setFilter('site_ids', v)}
              />
            </div>
          </div>

          <Separator />

          {/* Status checkboxes */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
            <div>
              <p className="text-sm font-medium text-slate-700 mb-2">Employment Status</p>
              <CheckboxGroup
                options={EMPLOYMENT_STATUS_OPTIONS}
                selected={filters.employment_status}
                onChange={(v) => setFilter('employment_status', v)}
              />
            </div>
            <div>
              <p className="text-sm font-medium text-slate-700 mb-2">Availability</p>
              <CheckboxGroup
                options={AVAILABILITY_OPTIONS}
                selected={filters.availability_status}
                onChange={(v) => setFilter('availability_status', v)}
              />
            </div>
            <div>
              <p className="text-sm font-medium text-slate-700 mb-2">Contract Status</p>
              <CheckboxGroup
                options={CONTRACT_STATUS_OPTIONS}
                selected={filters.contract_status}
                onChange={(v) => setFilter('contract_status', v)}
              />
            </div>
          </div>

          <Separator />

          {/* Expiry + tri-state */}
          <div className="space-y-4">
            <div>
              <p className="text-sm font-medium text-slate-700 mb-2">Contract Expiring Within</p>
              <PillGroup
                value={filters.contract_expiry_within_days}
                onChange={(v) => setFilter('contract_expiry_within_days', v)}
                options={EXPIRY_DAYS.map((d) => ({ label: d ? `${d} days` : 'Any', v: d }))}
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
              <div>
                <p className="text-sm font-medium text-slate-700 mb-2">Has Disciplinary Events</p>
                <PillGroup
                  value={filters.has_disciplinary}
                  onChange={(v) => setFilter('has_disciplinary', v)}
                  options={TRI_STATE}
                />
              </div>
              <div>
                <p className="text-sm font-medium text-slate-700 mb-2">Has Assets Issued</p>
                <PillGroup
                  value={filters.has_assets_issued}
                  onChange={(v) => setFilter('has_assets_issued', v)}
                  options={TRI_STATE}
                />
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* ── Step 2: Fields ──────────────────────────────────────────────────── */}
      <Card className="border-slate-200">
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-semibold text-slate-900 flex items-center gap-2">
            <span className="w-6 h-6 rounded-full bg-slate-900 text-white text-xs flex items-center justify-center font-bold shrink-0">
              2
            </span>
            Select Information to Include
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {FIELD_CONFIG.map((f) => (
              <label
                key={f.key}
                className={cn(
                  'flex items-start gap-3 p-3 rounded-lg border cursor-pointer transition-colors select-none',
                  fields[f.key]
                    ? 'border-slate-900 bg-slate-50'
                    : 'border-slate-200 hover:border-slate-300',
                )}
              >
                <Checkbox
                  checked={fields[f.key]}
                  onCheckedChange={() => toggleField(f.key)}
                  className="mt-0.5 shrink-0"
                />
                <div>
                  <p className="text-sm font-medium text-slate-900">{f.label}</p>
                  <p className="text-xs text-slate-500 mt-0.5">{f.desc}</p>
                </div>
              </label>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* ── Step 3: Generate ───────────────────────────────────────────────── */}
      <Card className="border-slate-200">
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-semibold text-slate-900 flex items-center gap-2">
            <span className="w-6 h-6 rounded-full bg-slate-900 text-white text-xs flex items-center justify-center font-bold shrink-0">
              3
            </span>
            Generate Report
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center gap-4">
            <Button
              onClick={handleGenerate}
              className="bg-[#0F172A] hover:bg-slate-800"
            >
              <FileText className="w-4 h-4 mr-2" />
              Generate Report
            </Button>
            <p className="text-xs text-slate-400">
              Opens a full results page with export and print options.
            </p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

const ASSET_FILTER_DEFAULTS = { zone_id: '', region_id: '', selected_items: '' };

const AssetLocationSelect = ({ label, value, options, placeholder, disabled, onChange }) => {
  const [open, setOpen] = useState(false);
  return <div>
    <p className="text-sm font-medium text-slate-700 mb-2">{label}</p>
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button role="combobox" aria-label={label} aria-expanded={open} variant="outline" disabled={disabled} className="w-full justify-between">
          {options.find(option => option.value === value)?.label || placeholder}
          <ChevronsUpDown className="w-4 h-4 ml-2" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-80 p-0" align="start">
        <Command>
          <CommandInput placeholder={`Search ${label.toLowerCase()}...`} />
          <CommandList><CommandEmpty>No matches found.</CommandEmpty><CommandGroup>
            {options.map(option => <CommandItem key={option.value} value={`${option.label} ${option.value}`} onSelect={() => { onChange(option.value); setOpen(false); }}>
              <Check className={cn('mr-2 h-4 w-4', value === option.value ? 'opacity-100' : 'opacity-0')} />{option.label}
            </CommandItem>)}
          </CommandGroup></CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  </div>;
};

const RECONCILIATION_PRINT_CSS = `
  @page { size: landscape; margin: 12mm 10mm 16mm;
    @bottom-right { content: "Page " counter(page) " of " counter(pages); font-size: 10px; }
  }
  body { font-family: Arial, sans-serif; color: #111; margin: 0; }
  h1 { font-size: 20px; } h2 { font-size: 15px; }
  .company-name { text-align: center; font-weight: bold; font-size: 20px; }
  table { width: 100%; border-collapse: collapse; font-size: 11px; margin: 12px 0; }
  th, td { border: 1px solid #555; padding: 5px; text-align: left; overflow-wrap: anywhere; }
  thead { display: table-header-group; } tr { break-inside: avoid; page-break-inside: avoid; }
  .asset-held { color: #166534; } .asset-missing { color: #b91c1c; }
  .report-table-scroll { overflow: visible; }
  @media print { button, nav, aside, .print-controls { display: none !important; }
    body { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  }
`;

const AssetReconciliationReport = () => {
  const { filters, setFilters: persistFilters } = useFilterState(ASSET_FILTER_DEFAULTS);
  const pending = useRef({});
  const latestFilters = useRef(filters);
  latestFilters.current = filters;
  const [report, setReport] = useState(null);
  const [generated, setGenerated] = useState(null);
  const [generating, setGenerating] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState('');
  const reportRef = useRef(null);
  const generation = useRef(0);
  useEffect(() => {
    if (Object.entries(pending.current).every(([key, value]) => filters[key] === value)) pending.current = {};
  }, [filters]);
  useEffect(() => () => { generation.current += 1; }, []);
  const updateFilters = changes => {
    pending.current = { ...pending.current, ...changes };
    persistFilters(pending.current);
    generation.current += 1;
    setGenerating(false);
    setReport(null);
    setError('');
  };
  const selectedIds = [...new Set(filters.selected_items.split(',').filter(Boolean))];
  const zones = useQuery({ queryKey: ['asset-report-zones'], queryFn: reportService.getAssetReportZones });
  const regions = useQuery({ queryKey: ['asset-report-regions', filters.zone_id], queryFn: () => reportService.getAssetReportRegions(filters.zone_id), enabled: Boolean(filters.zone_id) });
  const inventory = useQuery({ queryKey: ['asset-report-items'], queryFn: reportService.getAssetReportItems });
  const kit = useQuery({ queryKey: ['asset-report-kit'], queryFn: reportService.getAssetReportKit });
  const organization = useQuery({ queryKey: ['asset-report-organization'], queryFn: reportService.getAssetReportOrganization });
  const companyName = organization.data?.company_name || organization.data?.org_name || organization.data?.name || '';
  const items = inventory.data || [];
  const groups = Object.entries(items.reduce((result, item) => {
    const type = item.asset_type_name || 'Other';
    (result[type] ||= []).push(item);
    return result;
  }, {})).sort(([a], [b]) => a.localeCompare(b));
  const updateItems = (ids, checked) => {
    const current = (pending.current.selected_items ?? latestFilters.current.selected_items).split(',').filter(Boolean);
    const next = checked ? [...new Set([...current, ...ids])] : current.filter(id => !ids.includes(id));
    updateFilters({ selected_items: next.join(',') });
  };
  const selectionValid = Boolean(filters.zone_id) && selectedIds.length > 0 &&
    selectedIds.every(id => items.some(item => item.id === id)) &&
    (zones.data || []).some(zone => zone.id === filters.zone_id) &&
    (!filters.region_id || (regions.data || []).some(region => region.id === filters.region_id));
  const canGenerate = selectionValid && !zones.isError && !inventory.isError && !regions.isError;
  const generate = async () => {
    if (!canGenerate) return;
    const request = { zone_id: filters.zone_id, region_id: filters.region_id || undefined, item_ids: selectedIds };
    const ticket = ++generation.current;
    const filterSnapshot = JSON.stringify(filters);
    setGenerating(true); setReport(null); setError('');
    try {
      const result = await reportService.generateEmployeeAssetReport(request);
      if (ticket !== generation.current || JSON.stringify(latestFilters.current) !== filterSnapshot) return;
      setReport(result);
      setGenerated({ request, date: new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Dar_es_Salaam' }) });
    } catch (err) {
      if (ticket === generation.current) setError(typeof err?.response?.data?.detail === 'string' ? err.response.data.detail : 'Failed to generate report. Please try again.');
    } finally {
      if (ticket === generation.current) setGenerating(false);
    }
  };
  const exportCsv = async () => {
    setExporting(true);
    try {
      const blob = await reportService.exportEmployeeAssets(generated.request);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const zone = report.filters_used.zone_name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'zone';
      link.download = `reconciliation-${zone}-${generated.date}.csv`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { toast.error('Could not export CSV. Please try again.'); }
    finally { setExporting(false); }
  };
  const print = () => {
    const popup = window.open('', '_blank', 'width=1200,height=850');
    if (!popup) { toast.error('Allow popups to print this report.'); return; }
    popup.document.write('<!doctype html><html><head><meta charset="utf-8"><title>Asset Reconciliation Report</title></head><body></body></html>');
    const style = popup.document.createElement('style');
    style.textContent = RECONCILIATION_PRINT_CSS;
    popup.document.head.appendChild(style);
    popup.document.body.appendChild(reportRef.current.cloneNode(true));
    popup.document.close();
    popup.focus();
    popup.print();
  };
  const employees = [...(report?.employees || [])].sort((a, b) =>
    Number(a.assets_held_count === 0) - Number(b.assets_held_count === 0) || a.region_name.localeCompare(b.region_name) || b.assets_held_count - a.assets_held_count || a.last_name.localeCompare(b.last_name));
  const selected = report?.filters_used.items || [];
  return <div className="space-y-6" data-testid="asset-report-tab">
    <Card><CardHeader><CardTitle>Asset Reconciliation Report</CardTitle></CardHeader>
      <CardContent className="space-y-5">
        <p className="text-sm text-slate-600">Includes active and rehired employees, plus other employees with outstanding assets. Employees holding none of the checked items appear at the bottom.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <AssetLocationSelect label="Zone" placeholder={zones.isLoading ? 'Loading zones...' : 'Select zone'} value={filters.zone_id}
            options={(zones.data || []).map(zone => ({ value: zone.id, label: zone.zone_name }))}
            onChange={value => updateFilters({ zone_id: value, region_id: '' })} />
          <AssetLocationSelect label="Region" placeholder="All regions in zone" value={filters.region_id} disabled={!filters.zone_id || regions.isLoading}
            options={[{ value: '', label: 'All regions in zone' }, ...(regions.data || []).map(region => ({ value: region.id, label: region.region_name }))]}
            onChange={value => updateFilters({ region_id: value })} />
        </div>
        {(zones.isError || regions.isError || inventory.isError) && <p role="alert" className="text-red-700">Could not load report filters. Please reload to try again.</p>}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">Select Assets to Check</h2>
          <Button variant="outline" onClick={() => updateItems((kit.data || []).map(item => item.item_id).filter(id => items.some(item => item.id === id)), true)} disabled={kit.isLoading || kit.isError || inventory.isLoading}>Select Kit Items</Button>
        </div>
        {kit.isError && <p role="alert" className="text-sm text-red-700">Guard kit items could not be loaded.</p>}
        {inventory.isLoading ? <p>Loading inventory items...</p> : items.length === 0 ? <p>No inventory items available.</p> :
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {groups.map(([type, group]) => {
              const allChecked = group.every(item => selectedIds.includes(item.id));
              const someChecked = group.some(item => selectedIds.includes(item.id));
              return <fieldset key={type} className="border rounded-lg p-4 space-y-3"><legend className="px-1 font-medium">{type}</legend>
                <label className="flex items-center gap-2 font-medium text-sm"><Checkbox aria-label={`Select All ${type}`} checked={allChecked || (someChecked ? 'indeterminate' : false)} onCheckedChange={checked => updateItems(group.map(item => item.id), checked === true)} />Select All</label>
                {group.map(item => <label key={item.id} className="flex items-center gap-2 text-sm"><Checkbox aria-label={`${item.item_name} (${type})`} checked={selectedIds.includes(item.id)} onCheckedChange={checked => updateItems([item.id], checked === true)} />{item.item_name} <span className="text-slate-500">({type})</span></label>)}
              </fieldset>;
            })}
          </div>}
        <p className="text-sm text-slate-600" aria-live="polite">{selectedIds.length} items selected</p>
        <LoadingButton loading={generating} disabled={!canGenerate || generating} onClick={generate} className="bg-[#0F172A] hover:bg-slate-800">{generating ? 'Generating...' : 'Generate Report'}</LoadingButton>
        {error && <p role="alert" className="text-red-700">{error}</p>}
      </CardContent>
    </Card>
    {report && <>
      <div className="flex justify-end gap-2 print-controls">
        <Button variant="outline" onClick={exportCsv} disabled={exporting}>{exporting ? 'Exporting...' : 'Export CSV'}</Button>
        <Button variant="outline" onClick={print} disabled={!companyName || organization.isError}>Print</Button>
      </div>
      {organization.isError && <p role="alert" className="text-red-700">Company details could not be loaded. Reload before printing.</p>}
      <section ref={reportRef} className="bg-white rounded-lg border p-5 space-y-5" data-testid="reconciliation-results">
        <div><p className="company-name text-center text-xl font-bold">{companyName}</p><p style={{ textAlign: 'center', fontSize: '12px' }}>{COMPANY_MOTTO}</p></div>
        <header><h1 className="text-xl font-bold">Asset Reconciliation Report</h1>
          <p>Zone: {report.filters_used.zone_name}</p><p>Region: {report.filters_used.region_name || 'All Regions'}</p>
          <p>Date: {generated.date}</p><p>Assets checked: {selected.map(item => item.item_name).join(', ')}</p>
        </header>
        <div><h2 className="font-semibold">Summary</h2>
          <table className="w-full text-sm border-collapse mt-2"><thead><tr>
            {['Asset Item', 'Employees With Item', 'Outstanding in employee table', 'Units with former employees', 'Lost units', 'Absconded units'].map(label => <th key={label} className="border p-2 text-left">{label}</th>)}
          </tr></thead><tbody>{report.summary.per_item.map(item => <tr key={item.item_id}><td className="border p-2">{item.item_name}</td><td className="border p-2">{item.employees_with_item} employees</td><td className="border p-2">{item.total_outstanding_qty}</td>{[item.former_employee_units, item.lost_units, item.absconded_units].map((value, index) => <td key={index} className="border p-2">{value ?? 0}</td>)}</tr>)}</tbody>
          <tfoot><tr><td colSpan={6} className="border p-2 font-medium">{report.summary.total_employees} employees in report</td></tr></tfoot></table>
        </div>
        {employees.length === 0 ? <p>No eligible employees found in {report.filters_used.zone_name}</p> :
          <div className="report-table-scroll overflow-x-auto"><table className="w-full text-sm border-collapse" aria-label="Employee asset reconciliation"><thead><tr>
            {['#', 'Guard No', 'Name', 'Phone', 'Region', 'Site', ...selected.map(item => item.item_name), 'Held', 'Missing'].map((label, index) => <th key={index} className="border p-2 text-left">{label}</th>)}
          </tr></thead><tbody>{employees.map((employee, index) => <tr key={employee.employee_id} className={employee.assets_missing_count === 0 ? 'bg-white' : employee.assets_held_count <= 1 ? 'bg-red-50' : 'bg-amber-50'}>
            {[index + 1, employee.guard_no, `${employee.first_name} ${employee.last_name}`, employee.phone_1, employee.region_name, employee.site_name].map((value, i) => <td key={i} className="border p-2">{value || '—'}</td>)}
            {selected.map(item => { const asset = employee.assets[item.item_id]; return <td key={item.item_id} className={cn('border p-2 whitespace-nowrap', asset.has_asset ? 'asset-held text-green-700' : 'asset-missing text-red-700')} aria-label={asset.has_asset ? `${item.item_name}: ${asset.quantity}` : `${item.item_name}: missing`}>{asset.has_asset ? `✅ ${asset.quantity}` : '❌'}{asset.unit_codes?.length > 0 && <div className="font-mono text-xs whitespace-normal">{asset.unit_codes.map(u => <div key={u.code}>{u.code}{u.size && ` (${u.size})`}</div>)}</div>}</td>; })}
            <td className="border p-2">{employee.assets_held_count}/{selected.length}</td><td className="border p-2">{employee.assets_missing_count}</td>
          </tr>)}</tbody></table></div>}
        <section><h2 className="font-semibold">Units issued to former employees</h2>
          {report.former_employee_units?.length ? <ul className="space-y-3">{report.former_employee_units.map(employee => <li key={employee.employee_id} className="border p-2">
            <p>{employee.guard_no} · {employee.first_name} {employee.last_name} · {employee.employment_status} · {employee.phone_1} · {employee.region_name}</p>
            {employee.units.map(unit => <p key={unit.unit_id}>{unit.item_name}: <span className="font-mono">{unit.unit_code}</span>{unit.size && ` (${unit.size})`} · Issued: {unit.issue_date || '—'}</p>)}
          </li>)}</ul> : <p>None</p>}
        </section>
        {['lost', 'absconded'].map(status => <section key={status}><h2 className="font-semibold capitalize">{status} units</h2>
          {report.lost_absconded_units?.some(unit => unit.status === status) ? <ul className="space-y-2">{report.lost_absconded_units.filter(unit => unit.status === status).map(unit => <li key={unit.unit_id} className="border p-2">
            <p><span className="font-mono">{unit.unit_code}</span> · {unit.item_name}{unit.size && ` (${unit.size})`}</p>
            <p>Holder: {unit.holder_name || '—'} · Store: {unit.store_name || '—'} · {unit.region_name} · {unit.zone_name} · Date: {unit.event_date || '—'}</p>
          </li>)}</ul> : <p>None</p>}
        </section>)}
        <footer className="text-sm font-medium">Total: {report.summary.total_employees} employees</footer>
      </section>
    </>}
  </div>;
};

const ReportGenerator = () => {
  const [params] = useSearchParams();
  const [tab, setTab] = useState(() => params.has('zone_id') || params.has('selected_items') ? 'assets' : 'employees');
  return <div className="space-y-6">
    <div role="tablist" aria-label="Report type" className="flex gap-2 border-b pb-3">
      <Button role="tab" id="employees-tab" aria-selected={tab === 'employees'} aria-controls="employees-panel" variant={tab === 'employees' ? 'default' : 'outline'} onClick={() => setTab('employees')}>Employee Report</Button>
      <Button role="tab" id="assets-tab" aria-selected={tab === 'assets'} aria-controls="assets-panel" variant={tab === 'assets' ? 'default' : 'outline'} onClick={() => setTab('assets')}>Asset Reconciliation</Button>
    </div>
    <div role="tabpanel" id="employees-panel" aria-labelledby="employees-tab" hidden={tab !== 'employees'}><EmployeeReportPage /></div>
    <div role="tabpanel" id="assets-panel" aria-labelledby="assets-tab" hidden={tab !== 'assets'}>{tab === 'assets' && <AssetReconciliationReport />}</div>
  </div>;

};

export default ReportGenerator;
