import { useState } from "react";
import { PrimaryAction, Timecode } from "../components/parts.tsx";
import type { HistoryEntry } from "../lib/history.ts";

const timeFormat = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });

interface Props {
  entries: HistoryEntry[];
  onClear: () => void;
  onChoose: () => void;
}

export function History({ entries, onClear, onChoose }: Props) {
  const [hovered, setHovered] = useState<{ thumb: string; top: number } | null>(null);
  if (entries.length === 0) {
    return (
      <>
        <h1 className="si-d si-d--xl">History.</h1>
        <p className="si-body">Clips you identify appear here. They're kept in this browser only.</p>
        <div className="si-actions"><PrimaryAction label="Choose a clip" onClick={onChoose} /></div>
      </>
    );
  }
  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "end", gap: 24, flexWrap: "wrap" }}>
        <h1 className="si-d si-d--xl">History.</h1>
        <span className="si-label">
          Kept in this browser only.{" "}
          <button type="button" className="si-label si-label--ink" onClick={onClear}
            style={{ background: "none", border: 0, padding: 0, textDecoration: "underline", cursor: "pointer" }}>
            Clear history
          </button>
        </span>
      </div>
      <div className="history-wrap" onMouseLeave={() => setHovered(null)}>
        <ol className="si-history history">
          {entries.map((entry, i) => (
            <li key={entry.id} tabIndex={0}
              onMouseEnter={(e) => entry.thumb && setHovered({ thumb: entry.thumb, top: (e.currentTarget as HTMLElement).offsetTop - 40 })}
              onFocus={(e) => entry.thumb && setHovered({ thumb: entry.thumb, top: (e.currentTarget as HTMLElement).offsetTop - 40 })}>
              <span className="si-label si-num">({String(i + 1).padStart(2, "0")})</span>
              <div>
                <span className="si-history__what" style={entry.kind === "error" ? { color: "var(--ink-muted)" } : undefined}>{entry.headline}</span>
                <div className="si-label si-num history__file">{entry.fileName}{entry.detail ? `, ${entry.detail}` : ""}</div>
              </div>
              {entry.startS !== null ? <Timecode seconds={entry.startS} fps={entry.fps} small /> : <span className="si-label">No position</span>}
              <span className="si-label si-num" style={{ textAlign: "right" }}>{timeFormat.format(entry.at)}</span>
            </li>
          ))}
        </ol>
        {hovered && <img className="history__preview" src={hovered.thumb} alt="" style={{ top: hovered.top }} />}
      </div>
    </>
  );
}
