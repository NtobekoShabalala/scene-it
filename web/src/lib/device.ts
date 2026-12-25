// Small things kept on this device (localStorage), or only in this tab until it closes (sessionStorage). A browser may
// refuse: then they last until the page closes.

type Where = "localStorage" | "sessionStorage";

function read(where: Where, key: string): unknown {
  try {
    const raw = globalThis[where]?.getItem(key);
    return raw ? (JSON.parse(raw) as unknown) : null;
  } catch {
    return null;
  }
}

function write(where: Where, key: string, value: unknown): boolean {
  try {
    if (value === null) globalThis[where]?.removeItem(key);
    else globalThis[where]?.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export const readDevice = (key: string) => read("localStorage", key);
/** False when the browser refused, for example because its storage is full. */
export const writeDevice = (key: string, value: unknown) => write("localStorage", key, value);
export const readTab = (key: string) => read("sessionStorage", key);
export const writeTab = (key: string, value: unknown) => write("sessionStorage", key, value);
