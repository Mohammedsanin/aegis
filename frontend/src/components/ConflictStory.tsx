import type { DocRow, Fact } from '../api';
import { TIERS, docTitle, humanize, shortUnit } from '../lib';
import { Icon } from './Icon';

interface Story {
  current: Fact[]; earlier: Fact[]; odd: Fact[]; agree: Fact[];
  now: number; before: number | null; reading: number; unit: string;
  /** Revision in which the earlier value was replaced, when both scopes state the same one. */
  changedIn: string | null;
}

const isNum = (f: Fact): f is Fact & { value: number } => typeof f.value === 'number';
const distinct = (fs: Fact[]) => [...new Set(fs.map(f => f.value as number))];

/**
 * Separates "the specification was updated" from "a reading doesn't fit".
 * Returns null unless the claims support exactly that story; callers then show the plain list.
 */
export function buildStory(facts: Fact[]): Story | null {
  const nums = facts.filter(isNum);
  const current = nums.filter(f => f.kind === 'spec' && f.status === 'current');
  const earlier = nums.filter(f => f.kind === 'spec' && f.status === 'historical');
  const readings = nums.filter(f => f.kind === 'observation');
  const now = distinct(current), before = distinct(earlier);
  if (now.length !== 1 || before.length > 1 || before[0] === now[0]) return null;
  const agree = readings.filter(f => f.value === now[0]);
  const odd = readings.filter(f => f.value !== now[0]);
  const off = distinct(odd);
  if (off.length !== 1 || off[0] === before[0]) return null;
  const starts = new Set(current.map(f => f.scope_range.min)), ends = new Set(earlier.map(f => f.scope_range.max));
  const start = [...starts][0];
  return {
    current, earlier, odd, agree, now: now[0], before: before[0] ?? null, reading: off[0],
    unit: current.find(f => f.unit && f.unit.length < 8)?.unit || '',
    changedIn: earlier.length && start && starts.size === 1 && ends.size === 1 && ends.has(start) ? start : null,
  };
}

export function ConflictStory({ story: s, docs, onOpen }: {
  story: Story;
  docs: Record<string, DocRow>;
  onOpen: (segId: string) => void;
}) {
  const u = s.unit ? ` ${s.unit}` : '';
  const oddUnitStr = shortUnit(s.odd[0].unit).short;
  const oddUnit = oddUnitStr ? ` ${oddUnitStr}` : '';
  const all = [s.now, s.reading, ...(s.before === null ? [] : [s.before])];
  const lo = Math.min(...all), hi = Math.max(...all);
  const pos = (v: number) => 8 + ((v - lo) / (hi - lo)) * 84;
  const side = (v: number) => (pos(v) < 40 ? 'start' : pos(v) > 60 ? 'end' : 'mid');
  const at = (v: number) => ({ left: `${pos(v)}%` });
  const open = (f: Fact) => () => f.evidence[0] && onOpen(f.evidence[0].seg_id);
  const tier = (f: Fact) => { const t = docs[f.source]?.trust_tier || ''; return TIERS[t]?.label || humanize(t); };

  const odd = s.odd[0];
  const q = odd.qualifiers;
  const noRev = !odd.scope_range.known, noCal = q.calibrated_reference === false;
  const where = [q.site, q.instrument].filter((x): x is string => typeof x === 'string').join(', ');
  const docsNow = new Set(s.current.map(f => f.source)).size;

  const srSummary = [
    'Official value:',
    s.before !== null ? `${s.before}${u} ${s.changedIn ? `before rev ${s.changedIn}` : 'earlier'},` : '',
    `${s.now}${u} ${s.changedIn ? `rev ${s.changedIn} and later` : 'current'}.`,
    `Reading: ${s.reading}${oddUnit} from ${tier(odd)}.`,
  ].filter(Boolean).join(' ');

  return (
    <div className="story">
      <p className="story-lead">
        <b>{s.now}{u} is the current value.</b>{' '}
        {s.odd.length === 1 ? 'One field reading' : `${s.odd.length} field readings`} of {s.reading}{oddUnit} {s.odd.length === 1 ? "doesn't" : "don't"} match it.
      </p>

      <p className="visually-hidden">{srSummary}</p>

      <div className="story-line" role="group" aria-label="Official values and actual readings on one scale">
        <span className="story-cap top">Official value</span>
        <span className="story-cap bottom">Actual reading</span>
        <div className="story-track">
          <i className="axis" />
          {s.before !== null && (
            <>
              <i className="change" style={{ left: `${Math.min(pos(s.before), pos(s.now))}%`, width: `${Math.abs(pos(s.now) - pos(s.before))}%` }} />
              <span className="change-lbl" style={{ left: `${(pos(s.before) + pos(s.now)) / 2}%` }}>
                updated{s.changedIn ? ` in rev ${s.changedIn}` : ''} {s.now > s.before ? '→' : '←'}
              </span>
              <i className="dot old" style={at(s.before)} />
              <button type="button" className={`pt up ${side(s.before)}`} style={at(s.before)} onClick={open(s.earlier[0])} title="Open source">
                <b>{s.before}{u}</b><small>{s.changedIn ? `before rev ${s.changedIn}` : 'earlier'}</small>
              </button>
            </>
          )}
          <i className="dot now" style={at(s.now)} />
          <button type="button" className={`pt up now ${side(s.now)}`} style={at(s.now)} onClick={open(s.current[0])} title="Open source">
            <b>{s.now}{u}</b><small>{s.changedIn ? `rev ${s.changedIn} and later` : 'current'}</small>
          </button>
          <i className="dot odd" style={at(s.reading)} />
          <button type="button" className={`pt down odd ${side(s.reading)}`} style={at(s.reading)} onClick={open(odd)} title="Open source">
            <b>{s.reading}{oddUnit}</b><small>{tier(odd)}</small>
          </button>
          {s.agree[0] && (
            <button type="button" className={`pt down ok ${side(s.now)}`} style={at(s.now)} onClick={open(s.agree[0])} title="Open source">
              <b>{s.now}{u} ✓</b><small>{tier(s.agree[0])}</small>
            </button>
          )}
        </div>
      </div>

      <div className="story-notes">
        {s.before !== null && (
          <div className="story-note ok">
            <Icon name="check" size={15} />
            <div>
              <b>{s.before} → {s.now}{u}: an update, not a conflict</b>
              <p>{docsNow} document{docsNow === 1 ? ' gives' : 's give'} {s.now}{u} as the current value{s.changedIn ? `, starting with software rev ${s.changedIn}` : ''}.</p>
            </div>
          </div>
        )}
        <div className="story-note odd">
          <Icon name="alert" size={15} />
          <div>
            <b>{s.reading}{oddUnit}: the one that doesn't fit</b>
            <p>
              <button type="button" className="link-btn" onClick={open(odd)}>{docTitle(docs, odd.source)}</button>
              {where && <> ({where})</>}.
              {noRev && " The unit's software revision wasn't recorded."}
              {noCal && ' The gauge was not checked against a calibrated reference.'}
              {' '}A reading does not replace the official value.
            </p>
            {(noRev || noCal) && (
              <p className="story-next">
                <b>To settle it:</b> {[noCal && 'measure again with a calibrated gauge', noRev && "note the unit's software revision"].filter(Boolean).join(' and ')}.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
