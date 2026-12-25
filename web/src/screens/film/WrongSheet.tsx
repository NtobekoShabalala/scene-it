// "Wrong film?": takes the answer out of what was found. SceneIt keeps no clips, so that is all it can do by itself.
import type { Film } from "../../catalogue/films.ts";
import { clockText } from "../../lib/format.ts";
import type { Moment } from "../../lib/nav.ts";
import { back } from "../../stage/stage.ts";
import { removeFind } from "../../state/finds.ts";
import { Button } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import styles from "./WrongSheet.module.css";

const ISSUES = "https://github.com/NtobekoShabalala/scene-it/issues/new";

function reportUrl(film: Film, moment: Moment): string {
  const at = moment.startS === null ? "several scenes" : `starting at ${clockText(moment.startS)}`;
  const text = { title: `Wrong answer: ${film.title}`, body: `SceneIt said my clip was from ${film.title}, ${at}.\n\nThe clip is really from: ` };
  return `${ISSUES}?${new URLSearchParams(text)}`;
}

export function WrongSheet({ film, moment, open, onClose }: { film: Film; moment: Moment; open: boolean; onClose: () => void }) {
  const remove = () => {
    if (moment.find) removeFind(moment.find);
    onClose();
    back();
  };
  return (
    <Sheet open={open} label="Wrong film?" onClose={onClose}>
      <Icon name="flag" size={32} color="var(--red)" />
      <h2 className={`t28 ${styles.title}`}>Not {film.title}?</h2>
      <p className="body muted">Take this answer out of your History. If you know which film it is, you can report that too.</p>
      <div className={styles.buttons}>
        <Button onClick={remove}>Remove this answer</Button>
        <a className={`glass ${styles.report}`} href={reportUrl(film, moment)} target="_blank" rel="noreferrer">Report it on GitHub</a>
        <Button look="glass" onClick={onClose}>Cancel</Button>
      </div>
    </Sheet>
  );
}
