import { useCallback, useEffect, useRef, useState } from "react";
import { getFilms, getHealth } from "./api/client.ts";
import type { Film, Health } from "./api/types.ts";
import { AppBar, type Route } from "./components/parts.tsx";
import { addToHistory, clearHistory, loadHistory, saveHistory, type HistoryEntry } from "./lib/history.ts";
import { Catalogue } from "./screens/Catalogue.tsx";
import { ErrorScreen } from "./screens/ErrorScreen.tsx";
import { History } from "./screens/History.tsx";
import { Processing } from "./screens/Processing.tsx";
import { Ready } from "./screens/Ready.tsx";
import { Match, NoMatch } from "./screens/Result.tsx";
import { useIdentify } from "./useIdentify.ts";

const HEALTH_POLL_MS = 10_000;

function routeFromHash(hash: string): Route {
  if (hash.startsWith("#/history")) return "history";
  if (hash.startsWith("#/catalogue")) return "catalogue";
  return "identify";
}

function useRoute(): Route {
  const [route, setRoute] = useState(() => routeFromHash(window.location.hash));
  useEffect(() => {
    const onHash = () => setRoute(routeFromHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return route;
}

/** undefined while the first check runs, null when offline. */
function useMatcher() {
  const [health, setHealth] = useState<Health | null | undefined>(undefined);
  const [films, setFilms] = useState<Film[]>([]);
  useEffect(() => {
    let alive = true;
    const check = async () => {
      const next = await getHealth();
      if (!alive) return;
      setHealth(next);
      if (next) getFilms().then((list) => alive && setFilms(list.films), () => undefined);
    };
    check();
    const timer = window.setInterval(check, HEALTH_POLL_MS);
    window.addEventListener("focus", check);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, []);
  return { health, films };
}

function firstFile(list: FileList | null | undefined): File | null {
  return list && list.length > 0 ? list[0] : null;
}

export function App() {
  const route = useRoute();
  const { health, films } = useMatcher();
  const [history, setHistory] = useState<HistoryEntry[]>(() => loadHistory());
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const remember = useCallback((entry: HistoryEntry) => {
    setHistory((old) => {
      const next = addToHistory(old, entry);
      saveHistory(next);
      return next;
    });
  }, []);
  const { phase, identify, cancel, reset } = useIdentify(films, remember);

  const start = useCallback((file: File | null) => {
    if (!file) return;
    if (window.location.hash && routeFromHash(window.location.hash) !== "identify") window.location.hash = "#/";
    identify(file);
  }, [identify]);

  const choose = useCallback(() => inputRef.current?.click(), []);

  useEffect(() => {
    const busy = () => phase.name === "processing";
    const onDragOver = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files") || busy()) return;
      e.preventDefault();
      setDragging(true);
    };
    const onDragLeave = (e: DragEvent) => { if (e.relatedTarget === null) setDragging(false); };
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (!busy()) start(firstFile(e.dataTransfer?.files));
    };
    const onPaste = (e: ClipboardEvent) => { if (!busy()) start(firstFile(e.clipboardData?.files)); };
    window.addEventListener("dragover", onDragOver);
    window.addEventListener("dragleave", onDragLeave);
    window.addEventListener("drop", onDrop);
    window.addEventListener("paste", onPaste);
    return () => {
      window.removeEventListener("dragover", onDragOver);
      window.removeEventListener("dragleave", onDragLeave);
      window.removeEventListener("drop", onDrop);
      window.removeEventListener("paste", onPaste);
    };
  }, [phase.name, start]);

  const filmCount = health?.films ?? (films.length || null);

  const identifyScreen = () => {
    switch (phase.name) {
      case "ready":
        return <Ready onChoose={choose} filmCount={filmCount} />;
      case "processing":
        return <Processing {...phase} onCancel={cancel} />;
      case "result":
        return phase.view.kind === "match"
          ? <Match view={phase.view} file={phase.file} preview={phase.preview} onAgain={() => { reset(); choose(); }} />
          : <NoMatch view={phase.view} file={phase.file} preview={phase.preview} filmCount={filmCount} onAgain={() => { reset(); choose(); }} />;
      case "error":
        return (
          <ErrorScreen error={phase.error} fileName={phase.file?.name ?? null}
            facts={{ durationS: phase.preview?.durationS ?? null, sizeBytes: phase.file?.size }}
            onChoose={() => { reset(); choose(); }} onRetry={() => (phase.file ? identify(phase.file) : reset())} />
        );
    }
  };

  return (
    <div className="app">
      <AppBar route={route} health={health} />
      <main className={`page${dragging ? " page--dragging" : ""}`}>
        {route === "identify" && identifyScreen()}
        {route === "history" && (
          <History entries={history} onChoose={() => { window.location.hash = "#/"; reset(); choose(); }}
            onClear={() => { clearHistory(); setHistory([]); }} />
        )}
        {route === "catalogue" && <Catalogue films={films} offline={health === null} />}
      </main>
      <input ref={inputRef} type="file" accept="video/*" className="visually-hidden" tabIndex={-1} aria-hidden="true"
        onChange={(e) => { start(firstFile(e.currentTarget.files)); e.currentTarget.value = ""; }} />
    </div>
  );
}
