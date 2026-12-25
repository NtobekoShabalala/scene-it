import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { arrivalFrom } from "./arrival.ts";

const SITE = `https://${/"pattern": "([^"]+)"/.exec(readFileSync("wrangler.jsonc", "utf8"))?.[1]}`;

for (const what of ["confirm", "reset"] as const) {
  test(`the ${what} email carries a code, and a link that the app understands`, () => {
    const page = readFileSync(`supabase/templates/${what}.html`, "utf8").replaceAll("{{ .TokenHash }}", "pkce_0a1b");
    assert.ok(page.includes("{{ .Token }}"));
    const links = [...page.matchAll(/href="([^"]+)"/g)].map(([, href]) => new URL(href.replaceAll("&amp;", "&")));
    // A link to anywhere but where the email comes from is what spam looks like.
    assert.deepEqual(links.map((link) => link.origin), [SITE, SITE]);
    assert.doesNotMatch(page, /<(img|script|link)\b/);
    assert.deepEqual(arrivalFrom(links[0].search, ""), { link: what, token: "pkce_0a1b", returning: false, failed: null });
  });
}
