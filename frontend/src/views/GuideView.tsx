import { PageHead, SectionHead, Stamp, TierTag } from '../components/ui';
import { useApp } from '../context';
import { STATUS, TIERS, go } from '../lib';

const WORKED_Q = 'What is the current normal operating pressure for the HPU, and under what conditions does that apply?';

const SECTIONS: [string, string][] = [
  ['ask', 'Ask a question'],
  ['result', 'Read the result'],
  ['evidence', 'Check the evidence'],
  ['revisions', 'Revisions'],
  ['updates', 'Updates are not conflicts'],
  ['conflicts', 'Conflicts'],
  ['picture', 'Where the picture comes from'],
  ['confidence', 'Confidence'],
  ['trust', 'Source trust'],
  ['ai', 'AI rewording'],
  ['export', 'Export'],
  ['shortcuts', 'Keyboard shortcuts'],
];

/** In-app user guide. Single-column readable layout with sticky table of contents. */
export function GuideView() {
  const { openSettings } = useApp();

  const scrollTo = (id: string) => {
    document.getElementById(`guide-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="guide-shell">
      <article className="guide-main">
        <PageHead icon="book" title="Guide" sub="How to ask questions, verify evidence on the original page, and interpret revisions, conflicts, and confidence." />

        <section id="guide-ask" className="guide-sec">
          <h2>Ask a question</h2>
          <p>Type a natural-language question about pressures, alarms, components, software revisions, or schematics. Press <kbd className="kbd">/</kbd> anywhere to focus the input, or <kbd className="kbd">Ctrl</kbd><kbd className="kbd">K</kbd> to search documents and components.</p>
          <div className="guide-example-box">
            <div>
              <small className="muted">Worked example</small>
              <div className="guide-example-q">“{WORKED_Q}”</div>
            </div>
            <button type="button" className="btn btn-primary sm" onClick={() => go('ask', undefined, { q: WORKED_Q })}>
              View live answer
            </button>
          </div>
        </section>

        <section id="guide-result" className="guide-sec">
          <h2>Read the result</h2>
          <p>When all current specification claims agree on a single value and unit, the answer leads with that value and its revision scope. Every answer carries one of these status badges:</p>
          <div className="guide-badge-table">
            {Object.keys(STATUS).map(k => (
              <div key={k} className="guide-badge-row">
                <span className="guide-badge-col"><Stamp status={k} hasUnresolved={k === 'answered_with_conflicts'} small /></span>
                <span>{GLOSS[k]}</span>
              </div>
            ))}
            <div className="guide-badge-row">
              <span className="guide-badge-col"><Stamp status="answered_with_conflicts" onlyReading small /></span>
              <span>The documents agree. Only one reading from the field, for example a gauge on one unit, shows a different value. A reading does not replace the official value.</span>
            </div>
          </div>
        </section>

        <section id="guide-evidence" className="guide-sec">
          <h2>Check the evidence</h2>
          <p>Every claim links to its source document and exact locator — page and section, spreadsheet row, slide, JSON path, or image region. Numbered citations like <code>[1]</code> in the full answer match the <b>Sources used</b> list.</p>
          <p>On wide screens, selecting a citation updates the sticky <b>Evidence preview</b> panel with the original rendered page and highlighted bounding box. Click <b>View in source</b> or <b>Open full document</b> to inspect the entire file.</p>
        </section>

        <section id="guide-revisions" className="guide-sec">
          <h2>Revisions</h2>
          <p>Specifications in this documentation depend on controller software revision. The revision chart plots each distinct value across software revisions so earlier specifications (such as pre-3.2 limits) stay visible without being mixed into current specs. Claims without a recorded software revision appear as dashed <b>Revision not recorded</b> chips.</p>
        </section>

        <section id="guide-updates" className="guide-sec">
          <h2>Updates are not conflicts</h2>
          <p>When a value changes in a new software revision, such as 180 bar before rev 3.2 and 200 bar from rev 3.2, both are correct for their revision. The page shows the update on one line, with the current value highlighted.</p>
        </section>

        <section id="guide-conflicts" className="guide-sec">
          <h2>Conflicts</h2>
          <p>When sources disagree, every value stays in the knowledge base. The conflict summary explains the type of disagreement (revision change, superseded document, field observation differing from specification, missing reference, or unresolved conflict) and shows the conflicting claims side by side.</p>
        </section>

        <section id="guide-picture" className="guide-sec">
          <h2>Where the picture comes from</h2>
          <p>Official values come from specifications and change notices. Readings come from screens or field notes. They are shown on separate sides of the line.</p>
        </section>

        <section id="guide-confidence" className="guide-sec">
          <h2>Confidence</h2>
          <p>Each fact&apos;s confidence is <em>extraction confidence × source trust</em>. An answer&apos;s confidence combines its best specification facts from independent documents: agreement raises it. Conflicts marked &apos;Unresolved conflict&apos; lower it; a field reading that differs from the specification does not.</p>
          <p>For <b>Not found in documents</b>, the percentage reflects how thoroughly the corpus was checked without finding a supporting claim.</p>
        </section>

        <section id="guide-trust" className="guide-sec">
          <h2>Source trust</h2>
          <p>Trust comes from document metadata and revision control — never from numeric values. It ranks evidence and never discards it (except out-of-scope documents, which are never used as evidence).</p>
          <div className="guide-badge-table">
            {Object.keys(TIERS).map(k => (
              <div key={k} className="guide-badge-row">
                <span className="guide-badge-col"><TierTag tier={k} /></span>
                <span>{TIERS[k].blurb}</span>
              </div>
            ))}
          </div>
        </section>

        <section id="guide-ai" className="guide-sec">
          <h2>AI rewording</h2>
          <p>If a question&apos;s wording isn&apos;t recognized, an optional AI model can reword it into a supported form. The answer shows <b>Interpreted as …</b> so you can verify how it was read. The model never sees the documents and never supplies facts.</p>
          <button type="button" className="btn btn-secondary sm" onClick={() => openSettings('ai')}>Open AI settings</button>
        </section>

        <section id="guide-export" className="guide-sec">
          <h2>Export</h2>
          <p><b>PDF</b> and <b>Word (.docx)</b> reports include the answer, caveats, conflicts, a claims table, quotes, and cropped source page images with the cited region highlighted. <b>Markdown</b> exports plain text for tickets and wikis.</p>
        </section>

        <section id="guide-shortcuts" className="guide-sec">
          <SectionHead title="Keyboard shortcuts" />
          <div className="guide-badge-table">
            <div className="guide-badge-row"><span className="guide-badge-col"><kbd className="kbd">/</kbd></span><span>Focus the question input</span></div>
            <div className="guide-badge-row"><span className="guide-badge-col"><kbd className="kbd">Ctrl</kbd> <kbd className="kbd">K</kbd></span><span>Open global search</span></div>
            <div className="guide-badge-row"><span className="guide-badge-col"><kbd className="kbd">Esc</kbd></span><span>Close dialogs or the document viewer</span></div>
          </div>
        </section>
      </article>

      <aside className="guide-toc" aria-label="On this page">
        <div className="guide-toc-inner">
          <div className="guide-toc-title">On this page</div>
          <ul>
            {SECTIONS.map(([id, label]) => (
              <li key={id}>
                <button type="button" className="guide-toc-link" onClick={() => scrollTo(id)}>{label}</button>
              </li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  );
}

const GLOSS: Record<string, string> = {
  answered: 'The documents answer this directly.',
  answered_with_caveats: 'Answered, with something you should know — an ambiguity, a population qualifier, or a missing cited revision.',
  answered_with_conflicts: 'Answered, but two sources disagree and the system could not decide which is right. The conflict is shown, not hidden.',
  not_determinable: 'No document states this. Related passages that were checked and rejected are listed.',
  partially_answered: 'Part of the question could be answered.',
};
