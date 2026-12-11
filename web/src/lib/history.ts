// Past queries, kept in this browser only (localStorage). Never sent anywhere.

export const HISTORY_KEY = "scene-it.history.v1";
/** Thumbnails are small JPEG data URLs; this many entries stays well under storage limits. */
export const HISTORY_LIMIT = 30;

export interface HistoryEntry {
  id: string;
  at: number;
  fileName: string;
  kind: "match" | "nomatch" | "error";
  /** Film title, "No match", or the error headline. */
  headline: string;
  startS: number | null;
  fps: number | null;
  detail: string;
  thumb: string | null;
}

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = storage()?.getItem(HISTORY_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? (parsed as HistoryEntry[]) : [];
  } catch {
    return [];
  }
}

export function addToHistory(entries: HistoryEntry[], entry: HistoryEntry): HistoryEntry[] {
  return [entry, ...entries].slice(0, HISTORY_LIMIT);
}

/** Saves; if the browser refuses (full storage), drops thumbnails and tries once more. */
export function saveHistory(entries: HistoryEntry[]): void {
  const store = storage();
  if (!store) return;
  try {
    store.setItem(HISTORY_KEY, JSON.stringify(entries));
  } catch {
    try {
      store.setItem(HISTORY_KEY, JSON.stringify(entries.map((e) => ({ ...e, thumb: null }))));
    } catch {
      // Storage unavailable: history simply isn't kept.
    }
  }
}

export function clearHistory(): void {
  try {
    storage()?.removeItem(HISTORY_KEY);
  } catch {
    // Nothing to clear.
  }
}
