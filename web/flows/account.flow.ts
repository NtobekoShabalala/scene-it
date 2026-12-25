// Accounts: making one, coming back to it, a forgotten password, and leaving.
import { flows, type Visitor } from "./app.ts";

const THANDI = ["Thandi", "thandi@example.com"] as const;
const [, EMAIL] = THANDI;

async function makesAccount(visitor: Visitor): Promise<void> {
  await visitor.tab("Sign in");
  await visitor.press("Create account");
  await visitor.joins(...THANDI);
  await visitor.reads("Thandi");
}

async function signsOut(visitor: Visitor): Promise<void> {
  await visitor.press("Account");
  await visitor.press(/^Sign out/);
  await visitor.tab("Sign in");
}

flows("Accounts", {
  "the tab has the first name, until signing out": async (visitor) => {
    await makesAccount(visitor);
    await visitor.tab("Thandi");
    await signsOut(visitor);
    await visitor.write("Email", EMAIL);
    await visitor.write("Password", "a long password");
    await visitor.sendForm("Sign in");
    await visitor.tab("Thandi");
  },

  "what is missing is said beside its box": async (visitor) => {
    await visitor.tab("Sign in");
    await visitor.press("Create account");
    await visitor.sendForm("Create account");
    await visitor.page.getByLabel("First name", { exact: true }).and(visitor.page.locator("[aria-invalid=true]")).waitFor();
    await visitor.write("First name", "Thandi");
    await visitor.write("Email", "thandi@");
    await visitor.write("Password", "short");
    await visitor.sendForm("Create account");
    await visitor.page.getByLabel("Email", { exact: true }).and(visitor.page.locator("[aria-invalid=true]")).waitFor();
  },

  "an address that has an account leads to signing in": async (visitor) => {
    await makesAccount(visitor);
    await signsOut(visitor);
    await visitor.press("Create account");
    await visitor.write("First name", "Thandi");
    await visitor.write("Email", EMAIL);
    await visitor.sees("There is an account with this address already.");
    await visitor.press("Sign in instead");
    await visitor.press("Forgot password?");
  },

  "a wrong code can be typed again": async (visitor) => {
    await visitor.tab("Sign in");
    await visitor.press("Create account");
    await visitor.write("First name", "Thandi");
    await visitor.write("Email", EMAIL);
    await visitor.write("Password", "a long password");
    await visitor.sendForm("Create account");
    await visitor.reads("Check your email");
    await visitor.typeCode("000000");
    await visitor.page.locator('input[autocomplete="one-time-code"][aria-invalid=true]').waitFor();
    await visitor.page.locator('input[autocomplete="one-time-code"]').fill("123456");
    await visitor.reads("Thandi");
  },

  "a forgotten password": async (visitor) => {
    await makesAccount(visitor);
    await signsOut(visitor);
    await visitor.press("Forgot password?");
    await visitor.write("Email", EMAIL);
    await visitor.sendForm("Send a code");
    await visitor.reads("Check your email");
    await visitor.typeCode("123456");
    await visitor.reads("Choose a new password");
    await visitor.write("New password", "another long password");
    await visitor.sendForm("Save password");
    await visitor.sees("Your new password is saved.");
    await visitor.reads("Thandi");
  },

  "a new first name shows on the tab": async (visitor) => {
    await makesAccount(visitor);
    await visitor.press("Account");
    await visitor.press(/^Change your first name/);
    await visitor.page.getByRole("dialog").getByLabel("First name").fill("Nomsa");
    await visitor.press("Save name");
    await visitor.page.keyboard.press("Escape");
    await visitor.tab("Nomsa");
  },

  "deleting an account asks once more, and it is gone": async (visitor) => {
    await makesAccount(visitor);
    await visitor.press("Account");
    await visitor.press("Delete my account");
    await visitor.press("Keep it");
    await visitor.press("Delete my account");
    await visitor.press("Delete it all");
    await visitor.tab("Sign in");
    await visitor.press("Sign in");
    await visitor.write("Email", EMAIL);
    await visitor.write("Password", "a long password");
    await visitor.sendForm("Sign in");
    await visitor.sees("That address and password don’t go together.");
  },
});
