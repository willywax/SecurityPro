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

import { localToday } from './localDate.js';
import { currentLeave, leaveOn, leaveStateLabel, allocationLeave, leaveCancelledByOffboarding, splitRoster } from './leave.js';
const TODAY = '2027-01-05';
const approved = (over = {}) => ({ id: 'r1', employee_id: 'g1', status: 'approved', start_date: '2027-01-01', end_date: '2027-01-12', actual_return_date: null, ...over });

test('current leave: none, on leave, overdue, returned and future', () => {
  assert.equal(currentLeave([], 'g1', TODAY), null);
  assert.deepEqual(currentLeave([approved()], 'g1', TODAY), { request: approved(), overdue: false });
  assert.equal(leaveStateLabel(currentLeave([approved()], 'g1', TODAY)), 'On leave until 12 Jan');
  const late = currentLeave([approved({ end_date: '2027-01-03' })], 'g1', TODAY);
  assert.equal(late.overdue, true);
  assert.equal(leaveStateLabel(late), 'Return overdue · leave ended 3 Jan');
  assert.equal(currentLeave([approved({ actual_return_date: '2027-01-04' })], 'g1', TODAY), null);
  assert.equal(currentLeave([approved({ start_date: '2027-01-06' })], 'g1', TODAY), null);
  assert.equal(currentLeave([approved({ status: 'pending' })], 'g1', TODAY), null);
  assert.equal(currentLeave([approved()], 'g2', TODAY), null);
});
test('leave on a past log date honours early return and completed requests', () => {
  const done = approved({ status: 'completed', actual_return_date: '2027-01-04' });
  assert.ok(leaveOn([done], 'g1', '2027-01-03'));
  assert.equal(leaveOn([done], 'g1', '2027-01-04'), null);
  assert.equal(leaveOn([approved({ status: 'pending' })], 'g1', '2027-01-03'), null);
});
test('allocation: only leave covering the start date blocks', () => {
  const check = (rows, blocked, label, day = TODAY) => assert.deepEqual(allocationLeave(rows, 'g1', day), { blocked, label });
  check([], false, '');
  check([approved()], true, 'On leave until 12 Jan');
  check([approved()], true, 'On leave until 12 Jan', '2027-01-12');
  check([approved({ status: 'pending' })], true, 'Leave requested until 12 Jan');
  check([approved()], false, 'Return overdue', '2027-01-13');
  check([approved({ start_date: '2027-02-01', end_date: '2027-02-03' })], false, 'Leave booked from 1 Feb');
  check([approved({ status: 'pending', start_date: '2027-02-01', end_date: '2027-02-03' })], false, 'Leave requested from 1 Feb');
  check([approved({ start_date: '2026-12-01', end_date: '2026-12-03', status: 'completed' })], false, '');
});
test('localToday is the Tanzanian date, not UTC', () => {
  assert.equal(localToday(new Date('2027-01-04T21:30:00Z')), '2027-01-05');
  assert.equal(localToday(new Date('2027-01-05T20:59:00Z')), '2027-01-05');
});
test('offboarding cancels only open leave starting after the last working day', () => {
  const rows = [approved(), approved({ id: 'r2', start_date: '2027-02-01', end_date: '2027-02-02' }), approved({ id: 'r3', status: 'pending', start_date: '2027-01-20', end_date: '2027-01-21' }), approved({ id: 'r4', status: 'rejected', start_date: '2027-03-01', end_date: '2027-03-02' })];
  assert.deepEqual(leaveCancelledByOffboarding(rows, 'g1', '2027-01-05').map(r => r.id), ['r3', 'r2']);
  assert.deepEqual(leaveCancelledByOffboarding(rows, 'g1', ''), []);
});
test('daily log roster: reliever is submittable, guard on leave is locked', () => {
  const siteGuards = [{ employee_id: 'g1', employee_name: 'Guard One', guard_no: 'G1' }, { employee_id: 'g3', employee_name: 'Guard Three', guard_no: 'G3' }];
  const roster = [{ id: 'g2', first_name: 'Guard', last_name: 'Two', guard_no: 'G2' }, { id: 'g3', first_name: 'Guard', last_name: 'Three', guard_no: 'G3' }];
  const split = splitRoster(siteGuards, roster, [approved()], TODAY);
  assert.deepEqual(split.rows.map(r => [r.employee_id, r.reliever]), [['g2', true], ['g3', false]]);
  assert.deepEqual(split.locked.map(r => [r.employee_id, r.leave?.id]), [['g1', 'r1']]);
  assert.deepEqual(splitRoster(siteGuards, roster.concat({ id: 'g1', first_name: 'Guard', last_name: 'One' }), [], TODAY).locked, []);
});
