// Where accounts are kept. Both settings are public, and are given when the app is built (see README.md). Without them
// accounts are a preview that stays on the device.
export const SERVICE_URL: string | undefined = import.meta.env?.VITE_SUPABASE_URL;
export const SERVICE_KEY: string | undefined = import.meta.env?.VITE_SUPABASE_KEY;

/** Google's name for this app. It is public as well. Without it, Supabase takes people to Google, and Google's screen shows
    Supabase's address. */
export const GOOGLE_CLIENT: string | undefined = import.meta.env?.VITE_GOOGLE_CLIENT;

/** Where the browser keeps that someone is signed in. */
export const AUTH_KEY = "sceneit.auth.v1";
