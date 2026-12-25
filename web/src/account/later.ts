// Accounts from a part of the app that is fetched after the first screen, so opening the app doesn't wait for it.
import { Refused, type Accounts, type Session } from "./accounts.ts";

type Asked = "hasGoogle" | "known" | "google" | "fromGoogle" | "enter" | "join" | "send" | "check" | "follow" | "choose" | "rename" | "signOut" | "erase";
type Listener = (session: Session) => void;

export function accountsLater(load: () => Promise<Accounts>): Accounts {
  let loaded: Accounts | null = null;
  let loading: Promise<Accounts> | null = null;
  /** Who wants to hear about the session, and how to stop telling them. They may have to wait for a later try. */
  const listeners = new Map<Listener, () => void>();
  const tell = (accounts: Accounts, listener: Listener) => void listeners.set(listener, accounts.watch(listener));

  const service = () => (loading ??= load().then((accounts) => {
    loaded = accounts;
    [...listeners.keys()].forEach((listener) => tell(accounts, listener));
    return accounts;
  }, () => {
    // It can be tried again once there is a connection.
    loading = null;
    throw new Refused("offline");
  }));
  const ask = <K extends Asked>(name: K) => (async (...given: unknown[]) => {
    const accounts = await service();
    return (accounts[name] as (...given: unknown[]) => Promise<unknown>)(...given);
  }) as unknown as Accounts[K];

  return {
    preview: false,
    ready: async () => void (await service()),
    drawer: {
      load: async (owner) => (await service()).drawer?.load(owner) ?? null,
      store: async (owner, data, version) => {
        const { drawer } = await service();
        if (!drawer) throw new Refused("other");
        return drawer.store(owner, data, version);
      },
    },
    watch: (listener) => {
      listeners.set(listener, () => {});
      if (loaded) tell(loaded, listener);
      else service().catch(() => {});
      return () => {
        listeners.get(listener)?.();
        listeners.delete(listener);
      };
    },
    keepPassword: () => void service().then((accounts) => accounts.keepPassword(), () => {}),
    hasGoogle: ask("hasGoogle"), known: ask("known"), google: ask("google"), fromGoogle: ask("fromGoogle"), enter: ask("enter"), join: ask("join"), send: ask("send"),
    check: ask("check"), follow: ask("follow"), choose: ask("choose"), rename: ask("rename"), signOut: ask("signOut"), erase: ask("erase"),
  };
}
