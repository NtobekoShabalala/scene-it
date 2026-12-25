// Whether an address has an account already. It is asked once the address is whole and nobody has typed for a moment.
import { useEffect, useState } from "react";
import { isAddress } from "../../account/accounts.ts";
import { accounts } from "../../state/session.ts";

const PAUSE_MS = 450;

export function useKnown(on: boolean, typed: string): boolean {
  const [answers, setAnswers] = useState<Record<string, boolean>>({});
  const address = typed.trim().toLowerCase();
  const asking = on && isAddress(address) && !(address in answers);
  useEffect(() => {
    if (!asking) return;
    // Nothing is said when it can't be found out. Making the account tells them in any case.
    const timer = window.setTimeout(() => {
      accounts.known(address).then((known) => setAnswers((was) => ({ ...was, [address]: known })), () => {});
    }, PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [asking, address]);
  return on && answers[address] === true;
}
