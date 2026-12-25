import assert from "node:assert/strict";
import test from "node:test";
import { arrivalFrom, linkTrouble } from "./arrival.ts";
import { isStartedBefore, personOf } from "./person.ts";

test("an ordinary address says nothing about an account", () => {
  for (const [search, hash] of [["", ""], ["", "#/film/one_week?at=3"], ["?utm=1", "#/you"], ["?account=other&token_hash=x", ""]]) {
    assert.equal(arrivalFrom(search, hash), null, search + hash);
  }
});

test("a link from an email carries the way in", () => {
  assert.deepEqual(arrivalFrom("?account=confirm&token_hash=pkce_0a1b", ""), { link: "confirm", token: "pkce_0a1b", returning: false, failed: null });
  assert.deepEqual(arrivalFrom("?account=reset&token_hash=0a1b", "#/"), { link: "reset", token: "0a1b", returning: false, failed: null });
});

test("back from Google, let in or not", () => {
  assert.equal(arrivalFrom("?code=123", "")?.returning, true);
  assert.match(arrivalFrom("?error=access_denied&error_code=x", "")?.failed ?? "", /Google was told not to/);
  assert.match(arrivalFrom("", "#error=server_error")?.failed ?? "", /Try it once more/);
});

test("back from Google with a pass", () => {
  const came = arrivalFrom("", "#state=s1&id_token=aa.bb.cc&authuser=0&prompt=none&version_info=x");
  assert.deepEqual(came, { link: null, token: null, returning: false, google: { pass: "aa.bb.cc", state: "s1" }, failed: null });
  assert.match(arrivalFrom("", "#error=access_denied&state=s1")?.failed ?? "", /Google was told not to/);
  assert.match(linkTrouble(null, "stale"), /Try it once more/);
  assert.match(linkTrouble(null, "offline"), /connection/);
});

test("an old link says what to do next", () => {
  assert.match(arrivalFrom("?account=reset&error=access_denied", "#error=access_denied&error_code=otp_expired")?.failed ?? "", /ask for a new one here/);
  assert.match(arrivalFrom("?account=confirm&error=access_denied", "")?.failed ?? "", /you can sign in here/);
  assert.match(linkTrouble("confirm", "stale"), /sign in here/);
  assert.match(linkTrouble("confirm", "offline"), /connection/);
});

test("the first name is the one typed here, then Google's, then the address", () => {
  const named = (user_metadata: Record<string, unknown>, email = "sam.jones@example.com") => personOf({ id: "1", email, user_metadata }).name;
  assert.equal(named({ first_name: " Sam ", full_name: "Samantha Jones" }), "Sam");
  assert.equal(named({ full_name: "Samantha Jones" }), "Samantha");
  assert.equal(named({ name: "Samantha" }), "Samantha");
  assert.equal(named({ first_name: 4 }), "sam.jones");
  assert.equal(named({}, ""), "You");
  assert.equal(named({ first_name: "x".repeat(200) }).length, 30);
});

test("an account that was started before the email that let someone in", () => {
  const made = "2026-12-25T10:00:00.120Z";
  assert.equal(isStartedBefore({ id: "1", created_at: made, confirmation_sent_at: "2026-12-25T10:00:02.5Z" }), false);
  assert.equal(isStartedBefore({ id: "1", created_at: made, confirmation_sent_at: "2026-12-25T10:01:01Z" }), true);
  assert.equal(isStartedBefore({ id: "1", created_at: made }), false, "Google's people never got one");
});
