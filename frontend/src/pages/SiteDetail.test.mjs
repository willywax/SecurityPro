import { fileURLToPath } from 'node:url';
import { rm } from 'node:fs/promises';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';

const root = fileURLToPath(new URL('../../', import.meta.url));

// Bundles the real page with a stubbed login and renders /sites/new to HTML.
const renderNewSite = async (role) => {
  const outfile = `${root}node_modules/.site-detail-test-${role}.mjs`;
  await build({
    stdin: {
      resolveDir: root,
      loader: 'jsx',
      contents: `
        import { renderToString } from 'react-dom/server';
        import { MemoryRouter } from 'react-router-dom';
        import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
        import SiteDetail from '@/pages/SiteDetail';
        export const html = renderToString(
          <QueryClientProvider client={new QueryClient()}>
            <MemoryRouter initialEntries={['/sites/new']}><SiteDetail /></MemoryRouter>
          </QueryClientProvider>
        );`,
    },
    outfile,
    bundle: true,
    platform: 'node',
    format: 'esm',
    packages: 'external',
    jsx: 'automatic',
    loader: { '.js': 'jsx' },
    alias: { '@': `${root}src` },
    define: { 'import.meta.env': '{}' },
    logLevel: 'error',
    plugins: [{
      name: 'stub-auth',
      setup(b) {
        b.onResolve({ filter: /context\/AuthContext$/ }, () => ({ path: 'auth', namespace: 'stub' }));
        b.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
          contents: `export const useAuth = () => ({ user: { role: '${role}' } });`,
        }));
      },
    }],
  });
  try {
    return (await import(new URL(`../../node_modules/.site-detail-test-${role}.mjs`, import.meta.url))).html;
  } finally {
    await rm(outfile, { force: true });
  }
};

const clientButton = (html) => html.match(/<button[^>]*>(?=<span[^>]*>Search clients)/)?.[0];

for (const role of ['admin', 'zone_manager']) {
  test(`new site: client picker button is wired to its dropdown (${role})`, async () => {
    const button = clientButton(await renderNewSite(role));
    assert.ok(button, 'client picker button is rendered');
    assert.match(button, /aria-haspopup="dialog"/);
  });
}

test('new site: client picker stays hidden from site managers', async () => {
  assert.equal(clientButton(await renderNewSite('site_manager')), undefined);
});
