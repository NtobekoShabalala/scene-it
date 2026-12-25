import assert from "node:assert/strict";
import test from "node:test";
import type { Accounts, Session } from "./accounts.ts";
import { accountsLater } from "./later.ts";

/** Accounts whose code only arrives at the second try. */
function flaky() {
  const inside: ((session: Session) => void)[] = [];
  let tries = 0;
  const accounts = accountsLater(async () => {
    if (++tries === 1) throw new Error("no connection");
    return {
      ready: async () => {},
      watch: (listener) => { inside.push(listener); return () => inside.splice(inside.indexOf(listener), 1); },
      enter: async () => inside.forEach((listener) => listener({ person: { id: "1", name: "Sam", email: "" }, choosing: false })),
    } as Partial<Accounts> as Accounts;
  });
  return { accounts, inside };
}

test("whoever listens hears about a sign-in, also when the code for it came late", async () => {
  const { accounts, inside } = flaky();
  const heard: Session[] = [];
  const stop = accounts.watch((session) => heard.push(session));
  await assert.rejects(accounts.ready(), { why: "offline" });
  await accounts.enter("sam@example.com", "x");
  assert.deepEqual(heard.map(({ person }) => person?.name), ["Sam"]);
  stop();
  assert.equal(inside.length, 0);
});

test("nobody is told twice", async () => {
  const { accounts, inside } = flaky();
  accounts.watch(() => {});
  await accounts.ready().catch(() => {});
  await accounts.ready();
  accounts.watch(() => {});
  assert.equal(inside.length, 2);
});
