import type { ReactNode, Ref } from 'react';

export interface SheetSegment { seg_id: string; text: string; locator: string }

export function parseLocatorTags(loc: string): { k: string; v: string }[] {
  if (!loc) return [];
  return loc.split(/,\s*(?=[a-z_]+=)/i).map(part => {
    const idx = part.indexOf('=');
    return idx > 0 ? { k: part.slice(0, idx).trim(), v: part.slice(idx + 1).trim() } : { k: 'locator', v: part.trim() };
  });
}

export function locatorTag(loc: string, key: string): string {
  return parseLocatorTags(loc).find(t => t.k.toLowerCase() === key)?.v || '';
}

/** "Label: value | Label: value" -> pairs. Splits at the first ": " only, so "480:120V" stays whole. */
export function parsePipeRow(text: string): { k: string; v: string }[] | null {
  if (!text.includes(' | ')) return null;
  const pairs = text.split(' | ').map(p => {
    const idx = p.indexOf(': ');
    if (idx > 0) return { k: p.slice(0, idx).trim(), v: p.slice(idx + 2).trim() };
    return /^[^:]+:$/.test(p.trim()) ? { k: p.trim().slice(0, -1), v: '' } : null;
  });
  return pairs.every(Boolean) ? (pairs as { k: string; v: string }[]) : null;
}

/** True when the segments can be drawn as a spreadsheet grid. */
export function isSheet(segments: SheetSegment[]): boolean {
  return segments.some(s => (parsePipeRow(s.text)?.length || 0) >= 2);
}

const toIndex = (letters: string) => [...letters.toUpperCase()].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;
const toLetters = (index: number) => {
  let s = '';
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
};

/**
 * Spreadsheet grid with column letters, real row numbers and the header row.
 * `around` limits it to that many rows either side of the active one.
 * `value` marks the active row's cell that holds the cited value.
 */
export function SheetTable({ segments, activeSegId, around, value, onSelect, activeRef }: {
  segments: SheetSegment[];
  activeSegId: string | null;
  around?: number;
  value?: string;
  onSelect?: (segId: string) => void;
  activeRef?: Ref<HTMLTableRowElement>;
}): ReactNode {
  const active = segments.find(s => s.seg_id === activeSegId);
  const sheet = active ? locatorTag(active.locator, 'sheet') : '';
  // A workbook may hold several sheets: a windowed preview shows only the cited one.
  const pool = around === undefined ? segments : segments.filter(s => locatorTag(s.locator, 'sheet') === sheet);
  const parsed = pool.map(seg => ({ seg, cols: parsePipeRow(seg.text) }));
  const columns: string[] = [];
  parsed.forEach(r => r.cols?.forEach(c => { if (!columns.includes(c.k)) columns.push(c.k); }));

  const at = parsed.findIndex(r => r.seg.seg_id === activeSegId);
  const rows = around === undefined || at < 0 ? parsed : parsed.slice(Math.max(0, at - around), at + around + 1);
  const cellOf = (s: SheetSegment) => /^([A-Z]+)(\d+)/i.exec(locatorTag(s.locator, 'cell'));
  const first = parsed[0] ? toIndex(cellOf(parsed[0].seg)?.[1] || 'A') : 0;
  const holds = (text?: string) => Boolean(value && text?.includes(value));
  const rowNo = (s: SheetSegment, i: number) => locatorTag(s.locator, 'row') || cellOf(s)?.[2] || String(i + 2);

  return (
    <table className="ev-sheet-table" style={{ ['--cols' as string]: columns.length }}>
      <thead>
        <tr className="ev-sheet-letters">
          <th className="ev-row-num" aria-label="Row number" />
          {columns.map((c, i) => <th key={c}>{toLetters(first + i)}</th>)}
        </tr>
        <tr className="ev-sheet-headers">
          <th className="ev-row-num">1</th>
          {columns.map(c => <th key={c}>{c}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ seg, cols }) => {
          const focus = seg.seg_id === activeSegId;
          const byCol = new Map((cols || []).map(c => [c.k, c.v]));
          return (
            <tr
              key={seg.seg_id}
              ref={focus ? activeRef : undefined}
              className={focus ? 'focus' : undefined}
              onClick={onSelect ? () => onSelect(seg.seg_id) : undefined}
            >
              <td className="ev-row-num tabular">{rowNo(seg, pool.indexOf(seg))}</td>
              {cols
                ? columns.map(c => <td key={c} data-value={focus && holds(byCol.get(c)) ? '' : undefined}>{byCol.get(c) ?? ''}</td>)
                : <td colSpan={Math.max(1, columns.length)}>{seg.text}</td>}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
