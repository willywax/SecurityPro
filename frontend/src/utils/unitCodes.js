// Parse typed / pasted unit codes. Codes are separated by whitespace, commas or semicolons; a range
// "RIF-DSM-0001..0010" or "RIF-DSM-0001..RIF-DSM-0010" expands to every code in between (zero padding kept).
// Everything is upper-cased. Returns { codes, errors }: duplicates and bad ranges are reported, never dropped silently.
export const MAX_UNIT_CODES = 500;

const splitTail = (code) => {
  const m = /^(.*?)(\d+)$/.exec(code);
  return m ? { prefix: m[1], digits: m[2] } : null;
};

export const parseUnitCodes = (text) => {
  const tokens = (text || '').split(/[\s,;]+/).map(t => t.trim().toUpperCase()).filter(Boolean);
  const codes = [];
  const errors = [];
  const seen = new Set();
  const add = (code) => {
    if (seen.has(code)) { errors.push(`Duplicate: ${code}`); return; }
    seen.add(code);
    codes.push(code);
  };

  for (const token of tokens) {
    if (!token.includes('..')) { add(token); continue; }
    const [from, to, ...rest] = token.split('..');
    const a = splitTail(from);
    const b = /^\d+$/.test(to || '') ? { prefix: a?.prefix, digits: to } : splitTail(to || '');
    if (rest.length || !a || !b || a.prefix !== b.prefix) {
      errors.push(`Bad range: ${token} (use CODE-0001..0010)`);
      continue;
    }
    const start = parseInt(a.digits, 10);
    const end = parseInt(b.digits, 10);
    if (end < start) { errors.push(`Bad range: ${token} (end is before start)`); continue; }
    if (end - start + 1 > MAX_UNIT_CODES) { errors.push(`Range ${token} is larger than ${MAX_UNIT_CODES} units`); continue; }
    for (let n = start; n <= end; n += 1) add(`${a.prefix}${String(n).padStart(a.digits.length, '0')}`);
  }
  if (codes.length > MAX_UNIT_CODES) errors.push(`At most ${MAX_UNIT_CODES} units per request`);
  return { codes, errors };
};
