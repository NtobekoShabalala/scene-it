// The Library: the Watchlist and the History as two halves that slide, and a search through both.
import { useCallback, useRef, useState, type KeyboardEvent } from "react";
import { useStore } from "../../lib/store.ts";
import { layerOf, view } from "../../stage/stage.ts";
import { finds as allFinds } from "../../state/finds.ts";
import { library as myLibrary } from "../../state/library.ts";
import { shelf as openShelf, type Shelf } from "../../state/shelf.ts";
import { Icon, type IconName } from "../../ui/Icon.tsx";
import { SearchBar } from "../../ui/SearchBar.tsx";
import { History } from "./History.tsx";
import styles from "./Library.module.css";
import { LibrarySearch } from "./LibrarySearch.tsx";
import { Watchlist } from "./Watchlist.tsx";
import { useLiquid } from "./liquid.ts";

const SHELVES: { shelf: Shelf; name: string; icon: IconName; full: IconName }[] = [
  { shelf: "watchlist", name: "Watchlist", icon: "save", full: "saveFull" },
  { shelf: "history", name: "History", icon: "history", full: "history" },
];

export function Library() {
  const shelf = useStore(openShelf);
  const library = useStore(myLibrary);
  const finds = useStore(allFinds);
  const [query, setQuery] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const seen = useCallback(() => layerOf(view.get().nav) === "library", []);
  useLiquid(root, shelf, seen);

  const counts: Record<Shelf, number> = { watchlist: Object.keys(library.saved).length, history: finds.length };
  const searching = query !== null;
  const nothing = counts.watchlist + counts.history + library.playlists.length === 0;
  const byKeys = (event: KeyboardEvent<HTMLElement>) => {
    const to = event.key === "ArrowRight" ? "history" : event.key === "ArrowLeft" ? "watchlist" : null;
    if (!to) return;
    event.preventDefault();
    openShelf.set(to);
    document.getElementById(`tab-${to}`)?.focus();
  };

  return (
    <div ref={root} className={`room ${styles.library}`} data-searching={searching || undefined}>
      <div className={styles.halves} inert={searching}>
        <h1 className={`t34 ${styles.title}`}>Library</h1>
        <div role="tablist" aria-label="Library" className={`glass-card ${styles.tabs}`} onKeyDown={byKeys}>
          <span className={`glass ${styles.thumb}`} aria-hidden="true" />
          {SHELVES.map(({ shelf: id, name, icon, full }) => {
            const on = id === shelf;
            return (
              <button key={id} id={`tab-${id}`} type="button" role="tab" data-still aria-selected={on} aria-controls={`half-${id}`} aria-label={`${name}, ${counts[id]}`} tabIndex={on ? 0 : -1}
                className={styles.tab} onClick={() => openShelf.set(id)}>
                <Icon name={on ? full : icon} size={20} />
                <span>{name}</span>
                <span className={styles.count}>{counts[id]}</span>
              </button>
            );
          })}
        </div>
        <div className={styles.panes}>
          <div id="half-watchlist" role="tabpanel" aria-labelledby="tab-watchlist" className={`scroll ${styles.pane}`} data-on={shelf === "watchlist" || undefined} inert={shelf !== "watchlist"}>
            <Watchlist library={library} />
          </div>
          <div id="half-history" role="tabpanel" aria-labelledby="tab-history" className={`scroll ${styles.pane}`} data-on={shelf === "history" || undefined} inert={shelf !== "history"}>
            <History finds={finds} />
          </div>
        </div>
      </div>
      <section aria-label="Search results" className={`scroll ${styles.results}`} inert={!searching}>
        <h1 className="unseen">Search your library</h1>
        {searching && <LibrarySearch library={library} finds={finds} query={query} />}
      </section>
      <div className={styles.bar}>
        <SearchBar open={searching} label="Search your library" value={query ?? ""} onChange={setQuery} onOpen={() => setQuery("")} onClose={() => setQuery(null)} hidden={nothing && !searching} />
      </div>
    </div>
  );
}
