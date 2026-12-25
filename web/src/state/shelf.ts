// Which half of the Library is open. Home's "See all" opens it at the History.
import { createStore } from "../lib/store.ts";

export type Shelf = "watchlist" | "history";

export const shelf = createStore<Shelf>("watchlist");
