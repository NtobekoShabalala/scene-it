import { useEffect, useState } from "react";
import type { ClipPreview } from "../lib/clip.ts";
import { bytesText } from "../lib/format.ts";
import { STAGE_TITLES, currentStage, stageRows, type StageProgress, type StageRow } from "../lib/stages.ts";

/** With no stage event for this long, the running row says so rather than pretending. */
export const STALL_MS = 5000;
const TICK_MS = 100;

function StageItem({ row, index, stalled }: { row: StageRow; index: number; stalled: boolean }) {
  const time =
    row.state === "done" ? `${Math.round(row.ms ?? 0)} ms`
      : row.state === "running" ? (stalled ? "Still working" : "Running")
        : row.state === "skipped" ? row.skipReason : "";
  return (
    <li className="si-stage" data-state={row.state} aria-current={row.state === "running" ? "step" : undefined}>
      <span className="si-label si-num">({String(index + 1).padStart(2, "0")})</span>
      <span className="si-stage__name">{STAGE_TITLES[row.stage].row}</span>
      <span className="si-stage__bar" aria-hidden="true" />
      <span className={`si-label si-num si-stage__time${row.state === "done" ? " si-label--ink" : ""}`}>{time}</span>
    </li>
  );
}

interface Props {
  file: File;
  preview: ClipPreview;
  progress: StageProgress;
  startedAt: number;
  lastEventAt: number;
  onCancel: () => void;
}

export function Processing({ file, preview, progress, startedAt, lastEventAt, onCancel }: Props) {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(performance.now()), TICK_MS);
    return () => window.clearInterval(timer);
  }, []);
  const stage = currentStage(progress);
  const rows = stageRows(progress);
  const noSound = rows.find((r) => r.stage === "sound")?.state === "skipped";
  const facts = [
    file.name,
    preview.durationS !== null ? `${preview.durationS.toFixed(1)} s` : bytesText(file.size),
    preview.width && preview.height ? `${preview.width} × ${preview.height}` : null,
  ].filter(Boolean).join(", ");
  const portrait = (preview.height ?? 0) > (preview.width ?? 0);
  return (
    <>
      <div className="grid" style={{ alignItems: "end" }}>
        <div className="processing__head">
          <span className="si-label si-num">Identifying {facts}</span>
          <h1 className="si-d si-d--xl" aria-live="polite">
            {stage ? STAGE_TITLES[stage].headline : "Sending the clip."}
          </h1>
        </div>
        <figure className="processing__clip si-frame">
          {preview.thumb ? (
            <img className={`frame-img${portrait ? " frame-img--portrait" : ""}`} src={preview.thumb} alt="First frame of your clip" />
          ) : (
            <div className={`frame-img${portrait ? " frame-img--portrait" : ""}`} aria-hidden="true" />
          )}
          <figcaption className="si-label">Your clip</figcaption>
        </figure>
      </div>
      {noSound && (
        <div className="si-notice" role="status" style={{ paddingBottom: 0 }}>
          <span className="si-label si-label--ink si-status"><span className="si-dot si-dot--info" />Notice, search carries on</span>
          <p className="si-notice__text">This clip has no sound. Scene-It is searching by picture only.</p>
        </div>
      )}
      <div>
        <ol className="si-stages" aria-label="Progress">
          {rows.map((row, i) => (
            <StageItem key={row.stage} row={row} index={i} stalled={now - lastEventAt > STALL_MS} />
          ))}
        </ol>
        <div className="processing__foot">
          <span className="si-label si-num">
            Elapsed {((now - startedAt) / 1000).toFixed(2)} s. Most clips take 1 to 2 seconds.
          </span>
          <button type="button" className="si-pill" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </>
  );
}
