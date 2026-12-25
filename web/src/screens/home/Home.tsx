// Home: the fingerprint, and what it found lately. Search and a running scan are states of this same screen, so the
// fingerprint never leaves it.
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { topPage } from "../../lib/nav.ts";
import { useStore } from "../../lib/store.ts";
import { back, keepQuery, layerOf, openSearch, view } from "../../stage/stage.ts";
import { recorder, startRecorder } from "../../state/recorder.ts";
import { CAN_UPLOAD, restScan, scan, scanFile, scanSample } from "../../state/scan.ts";
import { Fingerprint, type FingerprintHandle } from "../../ui/Fingerprint.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Logo } from "../../ui/Logo.tsx";
import { SearchBar } from "../../ui/SearchBar.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import styles from "./Home.module.css";
import { RecentlyFound } from "./RecentlyFound.tsx";
import { Samples } from "./Samples.tsx";
import { ScanWords, Scanning, useBusyScan } from "./Scanning.tsx";
import { Search } from "./Search.tsx";
import { TroubleSheet } from "./TroubleSheet.tsx";
import { STAGE_COUNT } from "./phrases.ts";

/** The search that is open, also while the Home screen slides away with it. */
function useSearch() {
  const { nav, leaving, closing } = useStore(view);
  const pages = leaving === "home" ? [...nav.stack, ...closing] : nav.stack;
  const page = pages.find((p) => p.k === "search");
  return page?.k === "search" ? page : null;
}

/** A scan belongs to the plain Home screen: going anywhere else stops it, and its answer clears it. */
function useScanStaysHome() {
  const { nav, leaving } = useStore(view);
  const away = layerOf(nav) !== "home" || topPage(nav) !== null;
  useEffect(() => {
    if (!away || leaving) return;
    const { k } = scan.get();
    if (k === "reading" || k === "done") restScan();
  }, [away, leaving]);
}

export function Home() {
  const search = useSearch();
  const { now, last } = useBusyScan();
  const { open: recording } = useStore(recorder);
  const [choosing, setChoosing] = useState(false);
  const print = useRef<FingerprintHandle>(null);
  const file = useRef<HTMLInputElement>(null);
  useScanStaysHome();

  const mode = search ? "search" : now ? "scan" : "home";
  const upload = () => (CAN_UPLOAD ? file.current?.click() : setChoosing(true));
  const chosen = (event: ChangeEvent<HTMLInputElement>) => {
    const [clip] = event.target.files ?? [];
    event.target.value = "";
    if (clip) void scanFile(clip);
  };
  const stages = now?.k === "reading" ? now.stages : STAGE_COUNT;

  return (
    <div className={`room ${styles.home}`} data-mode={mode}>
      <div className={styles.rest} inert={mode !== "home"}>
        <header className={styles.logo}><h1><span aria-hidden="true"><Logo /></span><span className="unseen">SceneIt: find the film a clip is from</span></h1></header>
        <RecentlyFound />
      </div>
      <Search open={mode === "search"} query={search?.q ?? ""} still={search?.still} />
      <div className={styles.centre} inert={mode === "search"}>
        <div className={styles.print} data-gone={recording || undefined}>
          <Fingerprint ref={print} mode={now ? (now.k === "done" ? "done" : "scan") : "rest"} progress={stages / STAGE_COUNT} intro
            label={now ? "Your clip is being scanned" : "Tap to scan"} onPress={() => !now && startRecorder(print.current?.element ?? null)} />
        </div>
        <div className={styles.words}>
          <div className={styles.invite} inert={mode !== "home"}>
            <button type="button" tabIndex={-1} aria-hidden="true" className={`t20 ${styles.tap}`} onClick={() => startRecorder(print.current?.element ?? null)}>Tap to scan</button>
            <button type="button" className={`t15 w5 ${styles.upload}`} onClick={upload}>
              <Icon name={CAN_UPLOAD ? "upload" : "play"} size={18} color="var(--mint)" />
              {CAN_UPLOAD ? <span>or <b>upload a short clip</b> (3 to 30 seconds)</span> : <span>or <b>try a sample clip</b></span>}
            </button>
          </div>
          <div className={styles.phrase} inert={mode !== "scan"}>{last && <ScanWords now={now ?? last} />}</div>
        </div>
      </div>
      <div className={styles.scanning} inert={mode !== "scan"}>{last && <Scanning now={now ?? last} />}</div>
      <div className={styles.bar}>
        <SearchBar open={mode === "search"} label="Search our catalogue" value={search?.q ?? ""} hidden={mode === "scan"} onChange={keepQuery} onOpen={() => openSearch()} onClose={back} />
      </div>
      <input ref={file} type="file" accept="video/*" hidden onChange={chosen} />
      <SampleSheet open={choosing} onClose={() => setChoosing(false)} />
      <TroubleSheet onChoose={upload} onSample={() => setChoosing(true)} />
    </div>
  );
}

function SampleSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Sheet open={open} label="Sample clips" onClose={onClose}>
      <h2 className="t20">Pick a sample clip</h2>
      <p className={`t15 muted ${styles.note}`}>One of them is from a film SceneIt doesn’t know.</p>
      <Samples onPick={(sample) => { onClose(); scanSample(sample); }} />
    </Sheet>
  );
}
