// Sample clips to try, as pictures with a play sign.
import { SAMPLES, type Sample } from "../../catalogue/samples.ts";
import { Icon } from "../../ui/Icon.tsx";
import styles from "./Samples.module.css";

export function Samples({ onPick }: { onPick: (sample: Sample) => void }) {
  return (
    <ul className={styles.samples}>
      {SAMPLES.map((sample, i) => (
        <li key={sample.id}>
          <button type="button" className={styles.sample} aria-label={`Try sample clip ${i + 1}: ${sample.shows}`} onClick={() => onPick(sample)}>
            <img src={sample.thumb} alt="" draggable={false} />
            <span className={`glass-over ${styles.play}`}><Icon name="play" size={18} /></span>
          </button>
        </li>
      ))}
    </ul>
  );
}
