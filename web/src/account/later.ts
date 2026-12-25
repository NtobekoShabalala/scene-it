// Accounts from a part of the app that is fetched after the first screen, so opening the app doesn't wait for it.
import { Refused, type Accounts } from "./accounts.ts";

type Asked = "hasGoogle" | "known" | "google" | "enter" | "join" | "send" | "check" | "follow" | "choose" | "rename" | "signOut" | "erase";

export function accountsLater(load: () => Promise<Accounts>): Accounts {
  let loading: Promise<Accounts> | null = null;
  const service = () => (loading ??= load().catch(() => {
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
    drawer: {
      load: async (owner) => (await service()).drawer?.load(owner) ?? null,
      store: async (owner, data, version) => {
        const { drawer } = await service();
        if (!drawer) throw new Refused("other");
        return drawer.store(owner, data, version);
      },
    },
    watch: (listener) => {
      let stop = () => {};
      let gone = false;
      service().then((accounts) => { if (!gone) stop = accounts.watch(listener); }, () => {});
      return () => { gone = true; stop(); };
    },
    keepPassword: () => void service().then((accounts) => accounts.keepPassword(), () => {}),
    hasGoogle: ask("hasGoogle"), known: ask("known"), google: ask("google"), enter: ask("enter"), join: ask("join"), send: ask("send"),
    check: ask("check"), follow: ask("follow"), choose: ask("choose"), rename: ask("rename"), signOut: ask("signOut"), erase: ask("erase"),
  };
}
