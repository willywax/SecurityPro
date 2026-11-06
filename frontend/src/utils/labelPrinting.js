export const DEFAULT_LAYOUT = { columns: 3, rows: 8, width: 63.5, height: 33.9, top: 12.9, bottom: 12.9, left: 9.75, right: 9.75 };
export const LABEL_LAYOUT_KEY = 'securitypro.label-layout.v1';

export function layoutError(layout) {
  if (Object.values(DEFAULT_LAYOUT).length !== Object.keys(layout).length ||
      Object.keys(DEFAULT_LAYOUT).some(k => !Number.isFinite(Number(layout[k])) || String(layout[k]).trim() === '')) return 'Enter all layout measurements.';
  const l = Object.fromEntries(Object.entries(layout).map(([k, v]) => [k, Number(v)]));
  if (![l.columns, l.rows].every(n => Number.isInteger(n) && n > 0 && n <= 24) || l.columns * l.rows > 500) return 'Use whole rows and columns (1–24), at most 500 labels per page.';
  if (l.width < 35 || l.height < 25 || [l.top, l.bottom, l.left, l.right].some(n => n < 0)) return 'Labels must be at least 35 × 25 mm; margins cannot be negative.';
  if (l.columns * l.width + l.left + l.right > 210.01 || l.rows * l.height + l.top + l.bottom > 297.01) return 'The labels and margins must fit A4 (210 × 297 mm).';
  return '';
}

export function readLabelLayout() {
  try { const l = JSON.parse(localStorage.getItem(LABEL_LAYOUT_KEY)); if (l && !layoutError(l)) return l; } catch { /* storage may be unavailable */ }
  return { ...DEFAULT_LAYOUT };
}

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Open synchronously from the user's click so browsers can permit the print window.
export async function printLabels(labels, layout, { truncated = false, sample = false } = {}) {
  if (truncated || labels.length > 500) throw new Error('Selection truncated, narrow your selection. Printing is blocked.');
  if (!labels.length) throw new Error('No labels selected.');
  const error = layoutError(layout);
  if (error) throw new Error(error);
  const popup = window.open('', '_blank');
  if (!popup) throw new Error('Allow popups to print labels.');
  popup.opener = null;
  popup.document.body.textContent = 'Preparing labels…';
  try {
    const l = Object.fromEntries(Object.entries(layout).map(([k, v]) => [k, Number(v)]));
    const perPage = l.columns * l.rows;
    const rendered = labels.map(row => {
      const code = String(row.unit_code ?? '');
      // Keep the entire code on one line, including on narrow custom labels.
      const codeSize = Math.min(20, (l.width - 4) * 72 / 25.4 / (Math.max(code.length, 1) * 0.65));
      const name = String(row.item_name ?? '');
      const shortName = name.length > 48 ? `${name.slice(0, 47)}…` : name;
      return `<article>${sample ? '<b class="sample">SAMPLE</b>' : ''}<strong class="unit-code" style="font-size:${codeSize.toFixed(2)}pt">${escapeHtml(code)}</strong><div class="item-name">${escapeHtml(shortName)}</div>${row.size ? `<div class="size">Size: ${escapeHtml(row.size)}</div>` : ''}</article>`;
    });
    const pages = [];
    for (let i = 0; i < rendered.length; i += perPage) pages.push(`<section>${rendered.slice(i, i + perPage).join('')}</section>`);
    popup.document.open();
    popup.document.write(`<!doctype html><html><head><title>${sample ? 'SAMPLE calibration' : 'Asset labels'}</title><style>
      @page { size: A4 portrait; margin: 0; } * { box-sizing: border-box; } body { margin: 0; font: 9pt Arial, sans-serif; }
      section { width: 210mm; height: 297mm; padding: ${l.top}mm ${l.right}mm ${l.bottom}mm ${l.left}mm; display: grid; grid-template-columns: repeat(${l.columns}, ${l.width}mm); grid-template-rows: repeat(${l.rows}, ${l.height}mm); align-content: start; break-after: page; }
      section:last-child { break-after: auto; } article { width: ${l.width}mm; height: ${l.height}mm; padding: 2mm; display: flex; flex-direction: column; justify-content: center; align-items: center; overflow: hidden; text-align: center; ${sample ? 'outline: .2mm dashed #555; outline-offset: -.2mm;' : ''} }
      .unit-code { display: block; font-family: "Courier New", Courier, monospace; font-weight: 700; white-space: nowrap; line-height: 1.2; }
      .item-name { width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-top: 2mm; font-size: 9pt; }
      .size { font-size: 9pt; margin-top: 1mm; overflow-wrap: anywhere; } .sample { font-size: 8pt; margin-bottom: 1mm; }
      nav { padding: 12px; } @media print { nav { display: none; } }
      </style></head><body><nav>Print at 100% / actual size on A4; disable browser headers and footers. <button onclick="window.print()">Print again</button></nav>${pages.join('')}</body></html>`);
    popup.document.close();
    await popup.document.fonts.ready;
    popup.focus();
    popup.print();
  } catch (error) { popup.close(); throw error; }
}
