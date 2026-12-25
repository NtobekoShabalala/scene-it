import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
import { wayToGoogle, wordFor } from "./google.ts";

const kept = new Map<string, string>();
Object.assign(globalThis, {
  localStorage: { getItem: (key: string) => kept.get(key) ?? null, setItem: (key: string, value: string) => kept.set(key, value), removeItem: (key: string) => kept.delete(key) },
});

const ask = async () => new URL(await wayToGoogle("client-1", "https://sceneit.example/")).searchParams;

test("Google is asked for a pass that only this device can use, sent back to this site", async () => {
  const asked = await ask();
  assert.equal(asked.get("client_id"), "client-1");
  assert.equal(asked.get("redirect_uri"), "https://sceneit.example/");
  assert.equal(asked.get("response_type"), "id_token");
  const word = wordFor(asked.get("state") ?? "");
  assert.equal(createHash("sha256").update(word ?? "").digest("hex"), asked.get("nonce"));
});

test("an answer counts once, and only when it was asked for here", async () => {
  const state = (await ask()).get("state") ?? "";
  assert.notEqual(wordFor(state), null);
  assert.equal(wordFor(state), null);
  await ask();
  assert.equal(wordFor("made-up"), null);
  assert.equal(wordFor(""), null);
});
