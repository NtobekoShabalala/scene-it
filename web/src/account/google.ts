// The way to Google and back. The app asks Google itself, so Google's screen names this site. When Supabase does the
// asking, it names Supabase's address.
import { readDevice, writeDevice } from "../lib/device.ts";

const WAY_KEY = "sceneit.google-way.v1";
interface Way {
  /** Comes back with the answer, so an answer nobody here asked for is not taken. */
  state: string;
  /** Google puts its fingerprint in the pass it gives. Only whoever has the word itself can use that pass. */
  nonce: string;
}

async function fingerprint(word: string): Promise<string> {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(word));
  return Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Where to go to sign in with Google. `home` is where it sends people back to, exactly as Google Cloud has it. */
export async function wayToGoogle(client: string, home: string): Promise<string> {
  const way: Way = { state: crypto.randomUUID(), nonce: crypto.randomUUID() };
  writeDevice(WAY_KEY, way);
  return `https://accounts.google.com/o/oauth2/v2/auth?${new URLSearchParams({
    client_id: client, redirect_uri: home, response_type: "id_token", scope: "openid email profile",
    state: way.state, nonce: await fingerprint(way.nonce), prompt: "select_account",
  })}`;
}

/** The word that belongs to an answer from Google, once. Null when nobody asked for that answer here. */
export function wordFor(state: string): string | null {
  const way = readDevice(WAY_KEY) as Partial<Way> | null;
  writeDevice(WAY_KEY, null);
  return way?.state === state && way.nonce ? way.nonce : null;
}
