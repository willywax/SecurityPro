export const USER_ROLE_OPTIONS = [
  { value: 'admin', label: 'Admin' },
  { value: 'director', label: 'Director' },
  { value: 'hr', label: 'HR' },
  { value: 'zone_manager', label: 'Zone Manager' },
  { value: 'site_manager', label: 'Site Manager' },
];

export const USER_ROLE_LABELS = {
  admin: 'Admin',
  director: 'Director',
  hr: 'HR',
  zone_manager: 'Zone Manager',
  site_manager: 'Site Manager',
  manager: 'Manager',
  supervisor: 'Supervisor',
  guard: 'Guard',
  viewer: 'Viewer',
};

export const USER_MANAGEMENT_ROLES = new Set(['admin', 'director']);

// Individually tracked asset units. The backend is the authority; these only decide which controls are shown.
// Issue / return: zone managers too (their own zones). Abscond, recover and offboard-with-units: admin/director/hr only.
export const UNIT_ISSUE_ROLES = new Set(['admin', 'director', 'hr', 'zone_manager']);
export const UNIT_ABSCOND_ROLES = new Set(['admin', 'director', 'hr']);

// Bulk SMS. Zone managers may message employees of their zones only; the provider balance is admin/director/hr.
export const SMS_ROLES = new Set(['admin', 'director', 'hr', 'zone_manager']);
export const SMS_BALANCE_ROLES = new Set(['admin', 'director', 'hr']);
