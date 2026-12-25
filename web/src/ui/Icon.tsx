// One icon set, drawn on a 24-unit grid with the fingerprint's round line. "Full" is the filled version of a chosen one.
import type { CSSProperties, ReactNode } from "react";

const SHAPES = {
  home: (
    <>
      <path d="M4 11.2 12 4.5l8 6.7V19a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19z" />
      <path d="M9.7 20.5v-5.2h4.6v5.2" />
    </>
  ),
  homeFull: <path fill="currentColor" d="M4 11.2 12 4.5l8 6.7V19a1.5 1.5 0 0 1-1.5 1.5h-3.7v-5H9.2v5H5.5A1.5 1.5 0 0 1 4 19z" />,
  library: (
    <>
      <rect x="3.5" y="9.5" width="17" height="11" rx="2" />
      <path d="M6 6.2h12M8.5 3h7" />
    </>
  ),
  libraryFull: (
    <>
      <rect x="3.5" y="9.5" width="17" height="11" rx="2" fill="currentColor" />
      <path d="M6 6.2h12M8.5 3h7" />
    </>
  ),
  person: (
    <>
      <circle cx="12" cy="8.2" r="3.9" />
      <path d="M4.8 20c.7-3.9 3.6-6 7.2-6s6.5 2.1 7.2 6" />
    </>
  ),
  personFull: (
    <>
      <circle cx="12" cy="8.2" r="3.9" fill="currentColor" />
      <path fill="currentColor" d="M4.8 20c.7-3.9 3.6-6 7.2-6s6.5 2.1 7.2 6z" />
    </>
  ),
  film: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <path d="M7.8 5v14M16.2 5v14M3 12h18" />
    </>
  ),
  upload: (
    <>
      <path d="M12 15.5V4.5" />
      <path d="m7.5 8.5 4.5-4.5 4.5 4.5" />
      <path d="M4 15.5v2.5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2.5" />
    </>
  ),
  clip: (
    <>
      <rect x="3" y="6.5" width="12.5" height="11" rx="2" />
      <path d="m15.5 11 5.5-3v8l-5.5-3" />
    </>
  ),
  check: <path d="m5 12.8 4.4 4.4L19 7.5" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  back: <path d="m14.5 5-7 7 7 7" />,
  right: <path d="m9.5 5.5 6.5 6.5-6.5 6.5" />,
  up: <path d="m5.5 14.8 6.5-6.5 6.5 6.5" />,
  down: <path d="m5.5 9.2 6.5 6.5 6.5-6.5" />,
  play: <path fill="currentColor" d="M8 5.6v12.8l10.4-6.4z" />,
  save: <path d="M6.5 4h11v16.2L12 16.2l-5.5 4z" />,
  saveFull: <path fill="currentColor" d="M6.5 4h11v16.2L12 16.2l-5.5 4z" />,
  shuffle: <path d="M3.5 7.5h3.2c4.6 0 6 9 10.6 9h3M3.5 16.5h3.2c1.6 0 2.8-1.1 3.8-2.6M13.5 10c1-1.5 2.2-2.5 3.8-2.5h3M17.8 4.8l2.7 2.7-2.7 2.7M17.8 13.8l2.7 2.7-2.7 2.7" />,
  dots: <path strokeWidth={3.2} d="M5.5 12h.01M12 12h.01M18.5 12h.01" />,
  history: <path d="M3.8 12.6a8.3 8.3 0 1 0 2.3-6.4L3.8 8.5M3.8 4.2v4.3h4.3M12 7.8v4.5l3.1 1.9" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  flag: <path d="M5.5 21V4.2h12.3l-2.6 4.3 2.6 4.3H5.5" />,
  cut: (
    <>
      <circle cx="6.5" cy="7" r="2.6" />
      <circle cx="6.5" cy="17" r="2.6" />
      <path d="M8.8 8.4 20 17M8.8 15.6 20 7" />
    </>
  ),
  alert: <path d="M12 4 2.9 19.5h18.2zM12 10v4.2M12 16.9v.1" />,
  calendar: (
    <>
      <rect x="4" y="5.5" width="16" height="15" rx="2" />
      <path d="M4 10.5h16M8.5 3v4M15.5 3v4" />
    </>
  ),
  search: (
    <>
      <circle cx="10.8" cy="10.8" r="6.6" />
      <path d="m15.8 15.8 4.7 4.7" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  eye: (
    <>
      <path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12z" />
      <circle cx="12" cy="12" r="2.8" />
    </>
  ),
  eyeOff: <path d="M9.9 6.1A8.7 8.7 0 0 1 12 5.8c5.8 0 9.2 6.2 9.2 6.2a16.6 16.6 0 0 1-2.6 3.3M6.3 7.7A15.4 15.4 0 0 0 2.8 12S6.2 18.2 12 18.2a8.9 8.9 0 0 0 4.2-1.1M10 10a2.8 2.8 0 0 0 4 4M4 4l16 16" />,
  leave: <path d="M13.5 4.5h-7A1.5 1.5 0 0 0 5 6v12a1.5 1.5 0 0 0 1.5 1.5h7M10.5 12h10M16.7 8.2l3.8 3.8-3.8 3.8" />,
  bin: <path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.9 12.5h9.2L17.5 7M10.3 10.8v5M13.7 10.8v5" />,
  tune: (
    <>
      <path d="M4 8h8.8M17.6 8H20M4 16h2.4M11.2 16H20" />
      <circle cx="15.2" cy="8" r="2.3" />
      <circle cx="8.8" cy="16" r="2.3" />
    </>
  ),
  pen: <path d="m5 19 .9-4L15.8 5.1a1.6 1.6 0 0 1 2.3 0l.8.8a1.6 1.6 0 0 1 0 2.3L9 18.1zM13.8 7.2l3 3" />,
  mail: (
    <>
      <rect x="3.5" y="5.5" width="17" height="13" rx="2" />
      <path d="m4 7.5 8 6 8-6" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="10.5" width="14" height="9.5" rx="2" />
      <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    </>
  ),
  heart: <path d="M12 20.3S3.7 15.6 3.7 9.6A4.6 4.6 0 0 1 12 6.8a4.6 4.6 0 0 1 8.3 2.8c0 6-8.3 10.7-8.3 10.7z" />,
  talk: <path d="M4 11.5a8 7.3 0 1 1 3.6 6.1L4.5 19l.9-3.2A7 7 0 0 1 4 11.5z" />,
  send: <path d="M20 4.5 3.8 10.6l6.7 2.9 2.9 6.7zM10.5 13.5 20 4.5" />,
  print: <path d="M4.4 17.2c.6-1.6.8-3 .8-4.6a6.8 6.8 0 0 1 13.6 0c0 1.8-.1 3.2-.4 4.6M8 20c.7-2.4 1-4.7 1-7.2a3 3 0 0 1 6 0c0 2.7-.2 4.8-.7 7.2M12 13c0 1.4-.1 2.6-.3 3.8M8 4.2a9.6 9.6 0 0 1 8 0" />,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof SHAPES;

interface Props {
  name: IconName;
  size?: number;
  /** Any CSS colour; the text colour by default. */
  color?: string;
  weight?: number;
  className?: string;
  style?: CSSProperties;
}

export function Icon({ name, size = 24, color, weight = 2, className, style }: Props) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={weight} strokeLinecap="round" strokeLinejoin="round"
      aria-hidden="true" className={className} style={color ? { color, ...style } : style}>
      {SHAPES[name]}
    </svg>
  );
}
