import assert from "node:assert/strict";
import test from "node:test";
import { PASSWORD_MAX, Refused, inWords, isAddress, trouble, whyOf } from "./accounts.ts";

test("whole addresses, also with spaces around them", () => {
  assert.equal(isAddress(" sam@example.com "), true);
  for (const part of ["", "sam", "sam@", "sam@example", "sam jones@example.com"]) assert.equal(isAddress(part), false, part);
});

test("what is wrong is said in words, and nothing when nothing is", () => {
  assert.equal(trouble.name("  "), "Type your first name.");
  assert.equal(trouble.name("Sam"), null);
  assert.equal(trouble.email(""), "Type your email address.");
  assert.match(trouble.email("sam@") ?? "", /isn’t a whole address/);
  assert.equal(trouble.newPassword("1234567"), "Use 8 characters or more.");
  assert.equal(trouble.newPassword("12345678"), null);
  assert.equal(trouble.newPassword("x".repeat(PASSWORD_MAX + 1)), "Use 72 characters or fewer.");
  assert.equal(trouble.password("short"), null, "an old password may have had other rules");
  assert.equal(trouble.code("12345"), "Type the whole code from the email.");
  assert.equal(trouble.code("123456"), null);
  assert.equal(trouble.code("12345678"), null, "the service can be set to longer codes");
});

test("a refusal keeps its reason, and anything else gets plain words", () => {
  assert.equal(whyOf(new Refused("taken")), "taken");
  assert.equal(whyOf(new TypeError("x is undefined")), "other");
  assert.doesNotMatch(inWords(whyOf(new TypeError("x is undefined"))), /undefined/);
});
