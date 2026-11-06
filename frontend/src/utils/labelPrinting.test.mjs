import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const source = await readFile(new URL('./labelPrinting.js', import.meta.url), 'utf8');
const { DEFAULT_LAYOUT, layoutError, printLabels, readLabelLayout } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

test('A4 layout validation and stored settings fail safely', () => {
  assert.equal(layoutError(DEFAULT_LAYOUT), '');
  assert.ok(layoutError({ ...DEFAULT_LAYOUT, width: 80 }));
  assert.ok(layoutError({ ...DEFAULT_LAYOUT, rows: 2.5 }));
  assert.ok(layoutError({ ...DEFAULT_LAYOUT, left: -1 }));
  globalThis.localStorage = { getItem: () => '{broken' };
  assert.deepEqual(readLabelLayout(), DEFAULT_LAYOUT);
  const custom = { ...DEFAULT_LAYOUT, columns: 2 };
  globalThis.localStorage = { getItem: () => JSON.stringify(custom) };
  assert.deepEqual(readLabelLayout(), custom);
  delete globalThis.localStorage;
});

test('empty, truncated and over-cap selections cannot open a print window', async () => {
  globalThis.window = { open: () => { throw new Error('Must not open'); } };
  await assert.rejects(printLabels([], DEFAULT_LAYOUT), /No labels/);
  await assert.rejects(printLabels([{ unit_code: 'SMP-XXX-0001' }], DEFAULT_LAYOUT, { truncated: true }), /truncated, narrow your selection/);
  await assert.rejects(printLabels(Array(501).fill({}), DEFAULT_LAYOUT), /truncated/);
  delete globalThis.window;
});

test('calibration is one page; typing labels preserve codes, truncate names and paginate safely', async () => {
  let html = '', printed = 0;
  const popup = { document: { body: {}, open() {}, write(value) { html = value; }, close() {}, fonts: { ready: Promise.resolve() } }, focus() {}, print() { printed++; }, close() {} };
  globalThis.window = { open: () => popup };
  const labels = Array.from({ length: 24 }, (_, i) => ({ unit_code: `SMP-XXX-${String(i + 1).padStart(4, '0')}`, item_name: '<img onerror="bad">', size: 'L & XL' }));
  await printLabels(labels, DEFAULT_LAYOUT, { sample: true });
  assert.equal((html.match(/<section>/g) || []).length, 1);
  assert.equal((html.match(/<article>/g) || []).length, 24);
  assert.equal((html.match(/<b class="sample">SAMPLE<\/b>/g) || []).length, 24);
  assert.ok(!/<svg|<canvas|<img/.test(html));
  assert.ok(html.includes('<strong class="unit-code" style="font-size:20.00pt">SMP-XXX-0001</strong>'));
  assert.ok(html.includes('monospace; font-weight: 700'));
  assert.ok(html.includes('Size: L &amp; XL'));
  assert.ok(html.includes('&lt;img onerror=&quot;bad&quot;&gt;'));
  assert.ok(!html.includes('<img onerror'));
  assert.equal(popup.opener, null);
  await printLabels([...labels, { unit_code: 'SMP-XXX-0025', item_name: 'A'.repeat(80) }], DEFAULT_LAYOUT);
  assert.equal((html.match(/<section>/g) || []).length, 2);
  assert.ok(html.includes(`${'A'.repeat(47)}…`));
  assert.ok(!html.includes('A'.repeat(48)));
  assert.ok(!html.includes('<b class="sample">'));
  assert.equal(printed, 2);
  delete globalThis.window;
});
