import { useState } from "react";
import { frameUrl } from "../api/client.ts";
import { FilmFrame, Meter, PrimaryAction, Row, SyncStrip, Timecode, aspectOf } from "../components/parts.tsx";
import type { EvidenceRow, MatchView, NoMatchView } from "../lib/answer.ts";
import type { ClipPreview } from "../lib/clip.ts";
import { fpsText, ratioText, scoreText, speedSentence, timecodeText } from "../lib/format.ts";

function EvidenceItem({ row, n }: { row: EvidenceRow; n: number }) {
  return (
    <div className="si-evidence-row">
      <span className="si-label si-num">({String(n).padStart(2, "0")})</span>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="si-label si-label--ink">{row.path}</span>
        <span className="si-label" style={row.agrees ? { color: "var(--green)" } : undefined}>{row.state}</span>
      </div>
      <p className="si-body" style={{ fontSize: 18 }}>{row.sentence}</p>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {row.meter && (
          <>
            <Meter {...row.meter} />
            <span className="si-label si-label--ink si-num">
              {scoreText(row.meter.score)}, threshold {scoreText(row.meter.threshold)}, {ratioText(row.meter.score, row.meter.threshold, row.meter.clears)}
            </span>
          </>
        )}
      </div>
    </div>
  );
}

function Evidence({ rows, title }: { rows: EvidenceRow[]; title: string }) {
  return (
    <section aria-label="Evidence" style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <h2 className="si-d si-d--title">{title}</h2>
      <div style={{ borderBottom: "1px solid var(--rule)" }}>
        {rows.map((row, i) => <EvidenceItem key={row.path} row={row} n={i + 1} />)}
      </div>
      <span className="si-label">Scores count fingerprints that line up. They aren't percentages.</span>
    </section>
  );
}

function EvidenceToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <button type="button" className="si-link" aria-expanded={open} onClick={onToggle} style={{ background: "none", border: 0, padding: 0, cursor: "pointer" }}>
      {open ? "Hide evidence" : "Show evidence"}
    </button>
  );
}

interface MatchProps { view: MatchView; file: File; preview: ClipPreview; onAgain: () => void }

export function Match({ view, file, preview, onAgain }: MatchProps) {
  const [open, setOpen] = useState(false);
  const speed = speedSentence(view.speed);
  const meta = `Starts at ${view.startS.toFixed(2)} s${view.fps ? `, ${fpsText(view.fps)}` : ""}`;
  return (
    <>
      <div className="grid" style={{ alignItems: "end" }}>
        <div className="result__verdict" aria-live="polite">
          <span className="si-label si-label--ink si-status"><span className="si-dot" aria-hidden="true" />{view.status}</span>
          <h1 className="si-d si-d--l">{view.title}.</h1>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <Timecode seconds={view.startS} fps={view.fps} />
            <span className="si-label si-num">{meta}</span>
          </div>
        </div>
        <div className="result__frame">
          <FilmFrame src={frameUrl(view.filmId, view.startS)} alt={`${view.title} at the matched start`}
            caption={`Film at ${timecodeText(view.startS, view.fps)}`} />
        </div>
      </div>
      {view.durationS !== null && <SyncStrip startS={view.startS} endS={view.endS} durationS={view.durationS} />}
      <ol className="si-rows">
        <Row n={1} label="Speed">{speed.lead}{speed.value && <strong className="si-num">{speed.value}</strong>}{speed.tail}</Row>
        <Row n={2} label="Found by">{view.foundBy}</Row>
        <Row n={3} label="Your clip" extra={preview.thumb && <img className="history__thumb" src={preview.thumb} alt="" style={{ width: 72 }} />}>
          {file.name}, {view.clip.duration_s.toFixed(1)} s{view.clip.portrait ? ", portrait" : ""}
        </Row>
      </ol>
      <div className="si-actions">
        <PrimaryAction label="Try another clip" onClick={onAgain} />
        <EvidenceToggle open={open} onToggle={() => setOpen(!open)} />
      </div>
      {open && <Evidence rows={view.evidence} title="How Scene-It decided." />}
    </>
  );
}

interface NoMatchProps { view: NoMatchView; file: File; preview: ClipPreview; filmCount: number | null; onAgain: () => void }

export function NoMatch({ view, file, preview, filmCount, onAgain }: NoMatchProps) {
  const [open, setOpen] = useState(false);
  const all = filmCount ? `all ${filmCount} films` : "every film";
  return (
    <>
      <div className="grid" style={{ alignItems: "end" }}>
        <div className="result__nomatch" aria-live="polite">
          <span className="si-label si-label--ink">No match</span>
          <h1 className="si-d si-d--xl">No match.</h1>
          <p className="si-body" style={{ maxWidth: "52ch" }}>
            Scene-It checked this clip against {all} in the catalogue and won't name one. Either it comes from a film
            that isn't in the catalogue, or nothing matched closely enough to be sure.
          </p>
        </div>
        <div className="result__clip">
          <FilmFrame src={preview.thumb} alt="First frame of your clip" ratio={aspectOf(preview.width, preview.height)}
            caption={`${file.name}, ${view.clip.duration_s.toFixed(1)} s`} />
        </div>
      </div>
      <ol className="si-rows">
        <Row n={1} label="Checked">{filmCount ? `All ${filmCount} films in the catalogue` : "Every film in the catalogue"}</Row>
        <Row n={2} label="Why no answer">Naming the wrong film is worse than naming none</Row>
      </ol>
      <div className="si-actions">
        <PrimaryAction label="Try another clip" onClick={onAgain} />
        <a className="si-pill" href="#/catalogue">See the catalogue</a>
        <EvidenceToggle open={open} onToggle={() => setOpen(!open)} />
      </div>
      {open && <Evidence rows={view.evidence} title="Why Scene-It held back." />}
    </>
  );
}
