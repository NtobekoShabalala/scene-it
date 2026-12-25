// The app: a phone-shaped room with the screens, the tab bar, and whatever lies on top of them.
import { FilmPage } from "./screens/film/FilmPage.tsx";
import { NoMatch } from "./screens/film/NoMatch.tsx";
import { Home } from "./screens/home/Home.tsx";
import { Library } from "./screens/library/Library.tsx";
import { PlaylistPage } from "./screens/library/PlaylistPage.tsx";
import { RecorderPopup } from "./screens/recorder/RecorderPopup.tsx";
import { You } from "./screens/you/You.tsx";
import styles from "./App.module.css";
import type { Page } from "./lib/nav.ts";
import { useStore } from "./lib/store.ts";
import { Stage } from "./stage/Stage.tsx";
import { pose, recorder } from "./state/recorder.ts";
import { SaveSheet } from "./ui/SaveSheet.tsx";
import { SheetRoom } from "./ui/Sheet.tsx";
import { TabBar } from "./ui/TabBar.tsx";

const TABS = { home: <Home />, library: <Library />, you: <You /> };

function pageOf(page: Exclude<Page, { k: "search" }>) {
  switch (page.k) {
    case "film":
      return <FilmPage film={page.film} moment={page.moment} />;
    case "nomatch":
      return <NoMatch thumb={page.thumb ?? null} />;
    case "playlist":
      return <PlaylistPage id={page.id} />;
  }
}

export function App() {
  const stands = useStore(pose);
  const { open: recording } = useStore(recorder);
  return (
    <div className="frame">
      <div className="phone">
        <div className={styles.app} data-pose={stands} inert={recording}>
          <Stage tabs={TABS} page={pageOf} />
          <TabBar />
        </div>
        <SaveSheet />
        <SheetRoom />
        <RecorderPopup />
      </div>
    </div>
  );
}
