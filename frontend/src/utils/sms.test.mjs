import test from 'node:test';
import assert from 'node:assert/strict';
import {
  normalizePhone, parseManualNumbers, countSegments, nonGsmCharacters, renderTemplate, insertPlaceholder,
  buildRecipients, hasAnyRecipient, toCsv, localInputToIso, describeTimeZone, minScheduleInput, isInProgress,
} from './sms.js';

test('phone normalisation mirrors the backend table', () => {
  const cases = [
    ['0712345678', '255712345678'], ['+255712345678', '255712345678'], ['255712345678', '255712345678'],
    ['712345678', '255712345678'], ['0612 345 678', '255612345678'], ['+255-754-123-456', '255754123456'],
    ['(0)712345678', '255712345678'], ['+255 0712345678', null], ['0222123456', null], ['812345678', null],
    ['+254712345678', null], ['254712345678', null], ['07123456789', null], ['071234567', null],
    ['2557123456789', null], ['abc', null], ['', null], [null, null], ['   ', null], ['+0712345678', null],
  ];
  for (const [raw, expected] of cases) assert.equal(normalizePhone(raw), expected, String(raw));
});

test('pasted numbers: lines, commas, blanks, invalid and duplicates', () => {
  const parsed = parseManualNumbers('0712345678\n+255712345678, 0754 000 001\n\n bad \r\n712345678;0612000000');
  assert.deepEqual(parsed.valid, ['255712345678', '255754000001', '255612000000']);
  assert.deepEqual(parsed.invalid, ['bad']);
  assert.equal(parsed.duplicates, 2);
  assert.equal(parsed.raws.length, 6);
  assert.deepEqual(parseManualNumbers('').valid, []);
});

test('segment counts: GSM-7 160/153, extension chars, Unicode 70/67, emoji', () => {
  const seg = (t) => [countSegments(t).segments, countSegments(t).isUnicode];
  assert.deepEqual(seg(''), [0, false]);
  assert.deepEqual(seg('a'.repeat(160)), [1, false]);
  assert.deepEqual(seg('a'.repeat(161)), [2, false]);
  assert.deepEqual(seg('a'.repeat(306)), [2, false]);
  assert.deepEqual(seg('a'.repeat(307)), [3, false]);
  assert.deepEqual(seg('{'.repeat(80)), [1, false]);
  assert.deepEqual(seg('{'.repeat(81)), [2, false]);
  assert.deepEqual(seg('€' + 'a'.repeat(159)), [2, false]);
  assert.deepEqual(seg('ü'.repeat(160)), [1, false]);
  assert.deepEqual(seg('ç'.repeat(70)), [1, true]);
  assert.deepEqual(seg('ç'.repeat(71)), [2, true]);
  assert.deepEqual(seg('ç'.repeat(134)), [2, true]);
  assert.deepEqual(seg('ç'.repeat(135)), [3, true]);
  assert.deepEqual(seg('😀'.repeat(35)), [1, true]);
  assert.deepEqual(seg('😀'.repeat(36)), [2, true]);
  assert.equal(countSegments('a'.repeat(150)).remaining, 10);
  assert.equal(countSegments('a'.repeat(200)).remaining, 106);
  assert.deepEqual(nonGsmCharacters('Habari ç😀ç'), ['ç', '😀']);
});

test('placeholder rendering and insertion', () => {
  const out = renderTemplate('Hi {first_name} ({guard_no}) at {site_name}, {zone_name}. Keep {unknown} and {}.',
    { first_name: 'Asha', guard_no: 'G0012', site_name: 'Bank HQ', zone_name: 'Dar' });
  assert.equal(out, 'Hi Asha (G0012) at Bank HQ, Dar. Keep {unknown} and {}.');
  assert.equal(renderTemplate('Hi {first_name}{guard_no}!', { first_name: null }), 'Hi !');
  assert.equal(renderTemplate('{first_name} {first_name}', { first_name: 'A' }), 'A A');
  assert.deepEqual(insertPlaceholder('Hi !', 'first_name', 3, 3), { value: 'Hi {first_name}!', cursor: 15 });
  assert.deepEqual(insertPlaceholder('Hi', 'zone_name'), { value: 'Hi{zone_name}', cursor: 13 });
});

test('recipients payload: ids, select-all filter, clients, manual, zone manager', () => {
  assert.deepEqual(buildRecipients({ employeeIds: ['a', 'b', 'a'] }), { employee_ids: ['a', 'b'] });
  assert.deepEqual(buildRecipients({
    employeeIds: ['a'], selectAllMatching: true,
    employeeFilter: { employee_type: 'guard', zone_id: 'z', region_id: '', site_id: 'all', unallocated: false },
  }), { employee_filter: { employee_type: 'guard', zone_id: 'z' } });
  assert.deepEqual(buildRecipients({ selectAllMatching: true, employeeFilter: { unallocated: true } }),
    { employee_filter: { unallocated: true } });
  assert.deepEqual(buildRecipients({ clientIds: ['c'], manualText: '0712345678\nbad' }),
    { client_ids: ['c'], manual_numbers: ['0712345678', 'bad'] });
  assert.deepEqual(buildRecipients({ employeeIds: ['a'], clientIds: ['c'], manualText: '0712345678', zoneScoped: true }),
    { employee_ids: ['a'] });
  assert.equal(hasAnyRecipient({}), false);
  assert.equal(hasAnyRecipient({ employee_filter: {} }), true);
  assert.equal(hasAnyRecipient({ manual_numbers: [] }), false);
});

test('CSV quoting and formula guard', () => {
  const csv = toCsv(
    [{ name: 'Asha, "A"', phone: '255712345678', note: '=SUM(A1)' }, { name: 'Line\nbreak', phone: null, note: '-1' }],
    [{ key: 'name', label: 'Name' }, { key: 'phone', label: 'Phone' }, { label: 'Note', value: (r) => r.note }],
  );
  assert.equal(csv, 'Name,Phone,Note\r\n"Asha, ""A""",255712345678,\'=SUM(A1)\r\n"Line\nbreak",,\'-1');
});

test('schedule helpers keep the instant and label the zone', () => {
  const iso = localInputToIso('2026-12-20T09:30');
  assert.equal(new Date(iso).getTime(), new Date(2026, 11, 20, 9, 30).getTime());
  assert.equal(localInputToIso(''), null);
  assert.equal(localInputToIso('nonsense'), null);
  assert.match(describeTimeZone(new Date()), /\(UTC[+-]\d\d:\d\d\)$/);
  assert.equal(describeTimeZone(new Date(), 'Africa/Dar_es_Salaam'), 'Africa/Dar_es_Salaam');
  assert.equal(minScheduleInput(new Date(2026, 0, 1, 23, 59)), '2026-01-02T00:01');
});

test('in-progress detection ignores future scheduled campaigns', () => {
  const future = new Date(Date.now() + 3600e3).toISOString();
  assert.equal(isInProgress({ status: 'sending' }), true);
  assert.equal(isInProgress({ status: 'queued' }), true);
  assert.equal(isInProgress({ status: 'queued', scheduled_at: future }), false);
  assert.equal(isInProgress({ status: 'sent' }), false);
});
