// Small things kept on this device (localStorage). A browser may refuse: then they last until the page closes.

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

export function readDevice(key: string): unknown {
  try {
    const raw = storage()?.getItem(key);
    return raw ? (JSON.parse(raw) as unknown) : null;
  } catch {
    return null;
  }
}

/** False when the browser refused, for example because its storage is full. */
export function writeDevice(key: string, value: unknown): boolean {
  try {
    if (value === null) storage()?.removeItem(key);
    else storage()?.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
