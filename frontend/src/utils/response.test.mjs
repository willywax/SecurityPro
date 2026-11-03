import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const source = await readFile(new URL('./response.js', import.meta.url), 'utf8');
const { unwrapListResponse } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

test('employee data alias retains rows and pagination', () => {
  const rows = [{ id: 'employee-a' }];
  const result = unwrapListResponse({ data: { employees: rows, data: rows, total: 3, page: 2, page_size: 1, total_pages: 3 } }, 'employees');
  assert.deepEqual(result, { data: rows, total: 3, page: 2, pageSize: 1, totalPages: 3 });
});

test('existing resource, nested, data-only and bare-array responses', () => {
  const rows = [{ id: 'site-a' }];
  for (const body of [{ sites: rows }, { data: { sites: rows } }, { data: rows }, rows]) {
    assert.deepEqual(unwrapListResponse({ data: body }, 'sites').data, rows);
  }
});
