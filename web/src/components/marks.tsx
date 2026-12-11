// The two marks the design system allows: the fingerprint and the arrow.

/** Small fingerprint (drawn for 16-32 px): core plus three ridges. */
const FINGERPRINT_SMALL =
  "M32 44V32 M24 52V30A8 8.64 0 0 1 40 30V46 M16 58V30A16 17.28 0 0 1 48 30V54 M8 60V30A24 25.92 0 0 1 56 30V38 M56 47V58";

export function FingerprintMark() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <path d={FINGERPRINT_SMALL} fill="none" stroke="var(--green)" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

export function ArrowMark() {
  return (
    <svg viewBox="0 0 14 14" aria-hidden="true">
      <path d="M3 11L11 3M5 3h6v6" fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}
