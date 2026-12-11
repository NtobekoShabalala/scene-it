// Small building blocks from the design system, as React components.
import { useState, type ReactNode } from "react";
import type { Health } from "../api/types.ts";
import { clockText, timecodeLabel, timecodeText, toTimecode } from "../lib/format.ts";
import { ArrowMark, FingerprintMark } from "./marks.tsx";

export type Route = "identify" | "history" | "catalogue";

const NAV: { route: Route; label: string; href: string }[] = [
  { route: "identify", label: "Identify", href: "#/" },
  { route: "history", label: "History", href: "#/history" },
  { route: "catalogue", label: "Catalogue", href: "#/catalogue" },
];

export function AppBar({ route, health }: { route: Route; health: Health | null | undefined }) {
  const status =
    health === undefined ? "Checking the matcher" : health ? `Matcher online, ${health.films} films` : "Matcher offline";
  return (
    <header className="si-appbar">
      <a className="si-wordmark" href="#/">
        <FingerprintMark />
        Scene-It
      </a>
      <div style={{ display: "flex", alignItems: "center", gap: 40 }}>
        <span className={`si-label si-status${health === null ? " si-status--offline" : ""}`} role="status">
          <span className="si-dot" aria-hidden="true" />
          {status}
        </span>
        <nav className="si-nav" aria-label="Main">
          {NAV.map((item) => (
            <a key={item.route} href={item.href} aria-current={item.route === route ? "page" : undefined}>
              {item.label}
            </a>
          ))}
        </nav>
      </div>
    </header>
  );
}

/** The one primary action per screen: green pill plus a round arrow, one button. */
export function PrimaryAction({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="si-action" onClick={onClick} style={{ border: 0, background: "none", padding: 0, cursor: "pointer" }}>
      <span className="si-pill si-pill--primary">{label}</span>
      <span className="si-circ si-circ--primary">
        <ArrowMark />
      </span>
    </button>
  );
}

export function Row({ n, label, children, extra }: { n: number; label: string; children: ReactNode; extra?: ReactNode }) {
  return (
    <li className="si-row">
      <span className="si-label si-num">({String(n).padStart(2, "0")})</span>
      <span className="si-label">{label}</span>
      <span className="si-row__value">{children}</span>
      <span>{extra}</span>
    </li>
  );
}

export function Timecode({ seconds, fps, small = false }: { seconds: number; fps: number | null; small?: boolean }) {
  const [copied, setCopied] = useState(false);
  const tc = toTimecode(seconds, fps);
  const copy = () => {
    navigator.clipboard?.writeText(timecodeText(seconds, fps)).then(
      () => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1600);
      },
      () => undefined,
    );
  };
  const digits = (
    <>
      {tc.hours}<i>:</i>{tc.minutes}<i>:</i>{tc.seconds}<i>{tc.hundredths ? "." : ":"}</i>{tc.frames}
    </>
  );
  if (small) return <p className="si-tc si-tc--s" aria-label={timecodeLabel(seconds, fps)}>{digits}</p>;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <button type="button" className="si-tc" onClick={copy} aria-label={`${timecodeLabel(seconds, fps)}. Copy timecode`}
        style={{ background: "none", border: 0, padding: 0, textAlign: "left", cursor: "copy", color: "inherit", fontFamily: "inherit" }}>
        {digits}
      </button>
      <span className="si-label si-num" aria-live="polite">{copied ? "Timecode copied" : ""}</span>
    </div>
  );
}

const STRIP_WIDTH = 600;

export function SyncStrip({ startS, endS, durationS }: { startS: number; endS: number; durationS: number }) {
  const x0 = Math.max(0, Math.min(STRIP_WIDTH, (startS / durationS) * STRIP_WIDTH));
  const x1 = Math.max(x0 + 2, Math.min(STRIP_WIDTH, (endS / durationS) * STRIP_WIDTH));
  const range = `${clockText(startS)}–${clockText(endS)}`;
  return (
    <figure className="si-sync si-sync--reveal" aria-label={`The clip covers ${range} of a ${clockText(durationS)} film`}>
      <svg viewBox={`0 0 ${STRIP_WIDTH} 32`} preserveAspectRatio="none" aria-hidden="true">
        <line className="si-sync__film" x1="0" y1="24" x2={STRIP_WIDTH} y2="24" vectorEffect="non-scaling-stroke" />
        <line className="si-sync__film" x1="0.5" y1="18" x2="0.5" y2="30" vectorEffect="non-scaling-stroke" />
        <line className="si-sync__film" x1={STRIP_WIDTH - 0.5} y1="18" x2={STRIP_WIDTH - 0.5} y2="30" vectorEffect="non-scaling-stroke" />
        <rect className="si-sync__span" x={x0} y="17" width={x1 - x0} height="14" />
      </svg>
      <figcaption className="si-sync__labels si-label si-num">
        <span>00:00</span>
        <span className="si-here">Clip covers {range}</span>
        <span>{clockText(durationS)}</span>
      </figcaption>
    </figure>
  );
}

/** Log scale, because real scores span four orders of magnitude (docs: evidence meters). */
const METER_MIN_LOG = -4;
const meterX = (value: number) => Math.max(0, Math.min(400, (Math.log10(Math.max(value, 1e-4)) - METER_MIN_LOG) * 100));

export function Meter({ score, threshold, clears }: { score: number; threshold: number; clears: boolean }) {
  return (
    <div className="si-meter">
      <svg viewBox="0 0 400 20" preserveAspectRatio="none" role="img" aria-label={`Score ${score}, threshold ${threshold}`}>
        <line className="si-meter__track" x1="0" y1="10" x2="400" y2="10" vectorEffect="non-scaling-stroke" />
        <rect className={`si-meter__bar${clears ? "" : " si-meter__bar--below"}`} x="0" y="6" width={meterX(score)} height="8" />
        <line className="si-meter__threshold" x1={meterX(threshold)} y1="0" x2={meterX(threshold)} y2="20" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="si-meter__axis si-label si-num" aria-hidden="true">
        <span>0.0001</span><span>0.001</span><span>0.01</span><span>0.1</span><span>1</span>
      </div>
    </div>
  );
}

export function FilmFrame({ src, alt, caption, ratio = "4 / 3" }: { src: string | null; alt: string; caption: string; ratio?: string }) {
  const [failed, setFailed] = useState(false);
  return (
    <figure className="si-frame">
      {src && !failed ? (
        <img className="frame-img" src={src} alt={alt} style={{ aspectRatio: ratio }} onError={() => setFailed(true)} />
      ) : (
        <div className="frame-img" role="img" aria-label={alt} style={{ aspectRatio: ratio, display: "grid", placeItems: "center" }}>
          {failed && <span className="si-label" style={{ color: "var(--rule-strong)" }}>Frame not available</span>}
        </div>
      )}
      <figcaption className="si-label si-num">{caption}</figcaption>
    </figure>
  );
}

export function aspectOf(width: number | null, height: number | null): string {
  if (!width || !height) return "16 / 9";
  return `${width} / ${height}`;
}
