// Pure SMS helpers for the compose/detail pages. No imports, so `node --test src/utils/sms.test.mjs` runs them.
// The server is the source of truth (backend/utils/sms.py); these mirror it for live feedback only.

const TZ_MOBILE = /^[67]\d{8}$/;

/** 0712…, +255712…, 255712…, 712… → 255XXXXXXXXX; anything else → null (mirrors the backend). */
export function normalizePhone(raw) {
  if (raw === null || raw === undefined) return null;
  let value = String(raw).replace(/[\s\-().]/g, '');
  if (!value) return null;
  if (value.startsWith('+')) {
    value = value.slice(1);
    if (!value.startsWith('255')) return null;
  }
  if (!/^\d+$/.test(value)) return null;
  let local;
  if (value.startsWith('255') && value.length === 12) local = value.slice(3);
  else if (value.startsWith('0') && value.length === 10) local = value.slice(1);
  else if (value.length === 9) local = value;
  else return null;
  return TZ_MOBILE.test(local) ? `255${local}` : null;
}

/** Pasted text (one number per line; commas/semicolons also split) → valid unique numbers + problems. */
export function parseManualNumbers(text) {
  const raws = String(text || '')
    .split(/[\n\r,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const seen = new Set();
  const valid = [];
  const invalid = [];
  let duplicates = 0;
  for (const raw of raws) {
    const phone = normalizePhone(raw);
    if (!phone) {
      invalid.push(raw);
    } else if (seen.has(phone)) {
      duplicates += 1;
    } else {
      seen.add(phone);
      valid.push(phone);
    }
  }
  return { raws, valid, invalid, duplicates };
}

// GSM 03.38 basic table and extension table (extension characters cost 2 septets).
const GSM_BASIC = new Set(
  '@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&\'()*+,-./0123456789:;<=>?' +
  '¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà'
);
const GSM_EXTENDED = new Set('^{}\\[~]|€\f');

/** GSM-7: 160 / 153 per part; Unicode: 70 / 67 per part (UTF-16 code units, emoji = 2). */
export function countSegments(text) {
  const value = String(text || '');
  if (!value) return { segments: 0, units: 0, isUnicode: false, perPart: 160, remaining: 160 };
  const chars = Array.from(value);
  const gsm = chars.every((ch) => GSM_BASIC.has(ch) || GSM_EXTENDED.has(ch));
  let units;
  let single;
  let multi;
  if (gsm) {
    units = chars.reduce((n, ch) => n + (GSM_EXTENDED.has(ch) ? 2 : 1), 0);
    single = 160;
    multi = 153;
  } else {
    units = value.length; // JS strings are UTF-16 code units
    single = 70;
    multi = 67;
  }
  const segments = units <= single ? 1 : Math.ceil(units / multi);
  const perPart = segments <= 1 ? single : multi;
  const remaining = segments <= 1 ? single - units : segments * multi - units;
  return { segments, units, isUnicode: !gsm, perPart, remaining };
}

/** Characters that force Unicode, for the warning ("ç", "😀"). */
export function nonGsmCharacters(text) {
  const out = [];
  for (const ch of Array.from(String(text || ''))) {
    if (!GSM_BASIC.has(ch) && !GSM_EXTENDED.has(ch) && !out.includes(ch)) out.push(ch);
  }
  return out;
}

export const PLACEHOLDERS = ['first_name', 'guard_no', 'site_name', 'zone_name'];

export const PLACEHOLDER_LABELS = {
  first_name: 'First name',
  guard_no: 'Guard no.',
  site_name: 'Site',
  zone_name: 'Zone',
};

/** Replace known placeholders only; unknown braces stay as typed (mirrors the backend). */
export function renderTemplate(template, context = {}) {
  let out = String(template || '');
  for (const key of PLACEHOLDERS) {
    const token = `{${key}}`;
    if (out.includes(token)) out = out.split(token).join(String(context[key] ?? '').trim());
  }
  return out;
}

/** Insert `{key}` at the cursor of a textarea value. Returns { value, cursor }. */
export function insertPlaceholder(value, key, start, end) {
  const text = String(value || '');
  const from = Number.isInteger(start) ? start : text.length;
  const to = Number.isInteger(end) ? end : from;
  const token = `{${key}}`;
  return { value: text.slice(0, from) + token + text.slice(to), cursor: from + token.length };
}

const clean = (obj) => Object.fromEntries(Object.entries(obj).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== 'all' && v !== false));

/**
 * Compose state → backend `recipients` body. "Select all matching" sends the filter (the server resolves it at
 * send time); otherwise the ticked employee ids. Zone managers never send clients or manual numbers.
 */
export function buildRecipients({
  employeeIds = [], selectAllMatching = false, employeeFilter = {}, clientIds = [], manualText = '', zoneScoped = false,
} = {}) {
  const recipients = {};
  if (selectAllMatching) {
    recipients.employee_filter = clean({
      employee_type: employeeFilter.employee_type,
      zone_id: employeeFilter.zone_id,
      region_id: employeeFilter.region_id,
      site_id: employeeFilter.site_id,
      unallocated: employeeFilter.unallocated ? true : undefined,
    });
  } else if (employeeIds.length) {
    recipients.employee_ids = [...new Set(employeeIds)];
  }
  if (!zoneScoped) {
    if (clientIds.length) recipients.client_ids = [...new Set(clientIds)];
    const manual = parseManualNumbers(manualText).raws;
    if (manual.length) recipients.manual_numbers = manual;
  }
  return recipients;
}

export const hasAnyRecipient = (recipients) =>
  Boolean(recipients.employee_filter || recipients.employee_ids?.length || recipients.client_ids?.length || recipients.manual_numbers?.length);

/** CSV with RFC 4180 quoting; cells starting with = + - @ are prefixed with ' so spreadsheets don't run them. */
export function toCsv(rows, columns) {
  const cell = (value) => {
    let s = value === null || value === undefined ? '' : String(value);
    if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const header = columns.map((c) => cell(c.label)).join(',');
  const body = rows.map((row) => columns.map((c) => cell(typeof c.value === 'function' ? c.value(row) : row[c.key])).join(','));
  return [header, ...body].join('\r\n');
}

/** Browser-only: save a CSV string as a file. */
export function downloadCsv(filename, csv) {
  const blob = new Blob(['﻿', csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** `<input type="datetime-local">` value (browser local time) → ISO string with UTC offset, or null. */
export function localInputToIso(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

/** "Africa/Dar_es_Salaam (UTC+03:00)" for the schedule picker label. */
export function describeTimeZone(date = new Date(), timeZone) {
  const zone = timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'local time';
  const offsetMinutes = timeZone ? null : -date.getTimezoneOffset();
  if (offsetMinutes === null) return zone;
  const sign = offsetMinutes >= 0 ? '+' : '-';
  const abs = Math.abs(offsetMinutes);
  const pad = (n) => String(n).padStart(2, '0');
  return `${zone} (UTC${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)})`;
}

/** Minimum value for the schedule picker: now + 2 minutes, local, minute precision. */
export function minScheduleInput(now = new Date()) {
  const d = new Date(now.getTime() + 2 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const ISSUE_LABELS = {
  invalid: 'Invalid number',
  no_phone: 'No phone number',
  duplicate: 'Duplicate number',
  not_found: 'Not found or inactive',
};

export const CAMPAIGN_STATUS_STYLES = {
  draft: 'bg-slate-100 text-slate-700 border-slate-200',
  queued: 'bg-blue-100 text-blue-700 border-blue-200',
  sending: 'bg-amber-100 text-amber-700 border-amber-200',
  sent: 'bg-emerald-100 text-emerald-700 border-emerald-200',
  partial: 'bg-orange-100 text-orange-700 border-orange-200',
  failed: 'bg-red-100 text-red-700 border-red-200',
  cancelled: 'bg-slate-100 text-slate-500 border-slate-200',
};

export const MESSAGE_STATUS_STYLES = {
  pending: 'bg-slate-100 text-slate-700 border-slate-200',
  sent: 'bg-emerald-100 text-emerald-700 border-emerald-200',
  delivered: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  failed: 'bg-red-100 text-red-700 border-red-200',
};

/** A campaign that may still change on its own (poll it). */
export const isInProgress = (campaign) => ['queued', 'sending'].includes(campaign?.status) &&
  !(campaign?.status === 'queued' && campaign?.scheduled_at && new Date(campaign.scheduled_at) > new Date());
