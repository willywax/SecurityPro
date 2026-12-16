import test from 'node:test';
import assert from 'node:assert/strict';
import { tanzaniaToday, leaveDays, addDays, validDay, inSummary, filterLeaves, canDecide, mainAction, calendarBar, monthRange, formErrors, saveRequestAndCover } from './leave.js';

test('inclusive leave days, leap dates and next working date use calendar dates', () => {
  assert.equal(leaveDays('2026-12-16', '2027-01-12'), 28);
  assert.equal(addDays('2027-01-12', 1), '2027-01-13');
  assert.equal(leaveDays('2024-02-28', '2024-03-01'), 3);
  assert.equal(leaveDays('2026-01-01', '2026-01-01'), 1);
  assert.equal(leaveDays('2026-01-02', '2026-01-01'), 0);
  assert.equal(validDay('2026-02-30'), false);
  assert.equal(tanzaniaToday(new Date('2026-12-15T21:30:00Z')), '2026-12-16');
});
test('summary boundaries exclude pending leave from upcoming and current leave', () => {
  const row = { status: 'approved', start_date: '2026-12-16', end_date: '2026-12-16' };
  assert.equal(inSummary(row, 'on_leave', '2026-12-16'), true);
  assert.equal(inSummary(row, 'overdue', '2026-12-17'), true);
  assert.equal(inSummary({ ...row, actual_return_date: '2026-12-17' }, 'overdue', '2026-12-18'), false);
  assert.equal(inSummary({ ...row, start_date: '2026-12-23' }, 'starting', '2026-12-16'), true);
  assert.equal(inSummary({ ...row, start_date: '2026-12-24' }, 'starting', '2026-12-16'), false);
  assert.equal(inSummary(row, 'starting', '2026-12-16'), false);
  assert.equal(inSummary({ ...row, status: 'pending' }, 'on_leave', '2026-12-16'), false);
});
test('filters compose across guard number, type, zone, site and status', () => {
  const row = { employee: { first_name: 'Asha', last_name: 'Mussa', guard_no: 'G0042', current_site_id: 's1' }, leave_type_id: 'annual', zone_id: 'z1', status: 'pending' };
  assert.equal(filterLeaves([row], { search: 'g0042', type: 'annual', site: 's1', zone: 'z1', status: 'pending' }, '2026-12-16').length, 1);
  assert.equal(filterLeaves([row], { zone: 'z2' }, '2026-12-16').length, 0);
});
test('actions enforce roles and both self-approval identities', () => {
  const row = { employee_id: 'guard', requested_by: 'requester', status: 'pending', start_date: '2026-12-16', end_date: '2026-12-20' };
  assert.equal(canDecide({ role: 'hr', id: 'hr' }, row), true);
  assert.equal(canDecide({ role: 'hr', id: 'requester' }, row), false);
  assert.equal(canDecide({ role: 'hr', id: 'hr', employee_id: 'guard' }, row), false);
  assert.equal(canDecide({ role: 'zone_manager', id: 'zm' }, row), false);
  assert.equal(mainAction({ role: 'zone_manager' }, row, [], '2026-12-16'), 'reliever');
  assert.equal(mainAction({ role: 'hr' }, { ...row, status: 'approved' }, [], '2026-12-16'), 'return');
  assert.equal(mainAction({ role: 'zone_manager' }, { ...row, status: 'completed' }, [], '2026-12-16'), null);
});
test('calendar clips cross-month bars and stops at early return', () => {
  const range = monthRange('2026-12');
  assert.equal(calendarBar({ start_date: '2026-11-28', end_date: '2027-01-04' }, range).width, 100);
  assert.equal(calendarBar({ start_date: '2026-11-01', end_date: '2026-11-30' }, range), null);
  assert.equal(calendarBar({ start_date: '2026-12-16', end_date: '2026-12-20', actual_return_date: '2026-12-16' }, range), null);
  assert.equal(calendarBar({ start_date: '2026-12-01', end_date: '2026-12-20', actual_return_date: '2026-12-04' }, range).width, 3 / 31 * 100);
  assert.equal(monthRange('2026-13'), null);
});
test('validation errors target fields and unknown business errors remain visible', () => {
  assert.deepEqual(formErrors({ response: { data: { detail: [{ loc: ['body', 'reason'], msg: 'Required' }] } } }), { reason: 'Required' });
  assert.deepEqual(formErrors({ response: { data: { detail: 'Guard has overlapping pending or approved leave' } } }), { start_date: 'Guard has overlapping pending or approved leave' });
  assert.deepEqual(formErrors({ response: { data: { detail: 'Not authorized' } } }), { _form: 'Not authorized' });
});
test('retry after cover failure does not create another leave request', async () => {
  let saved, creates = 0, assigns = 0;
  const options = { payload: {}, cover: {}, create: async () => { creates++; return { id: 'created' }; }, assign: async () => { assigns++; if (assigns === 1) throw new Error('Reliever no longer available'); }, onCreated: row => { saved = row; } };
  await assert.rejects(saveRequestAndCover(options));
  await saveRequestAndCover({ ...options, savedRequest: saved });
  assert.equal(creates, 1); assert.equal(assigns, 2);
});
