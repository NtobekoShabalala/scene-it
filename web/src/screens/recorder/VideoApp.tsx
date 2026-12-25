// A made-up video app that plays a sample clip, so the pop-up has something to watch. A website can't record another
// app's screen; a phone app can.
import type { Sample } from "../../catalogue/samples.ts";
import { Icon, type IconName } from "../../ui/Icon.tsx";
import styles from "./VideoApp.module.css";

const COUNTS: [icon: IconName, count: string][] = [["heart", "24K"], ["talk", "312"], ["send", "Share"]];

/** `quiet`: a card of SceneIt is over it, so what would stick out from behind that card fades. */
export function VideoApp({ sample, playing, quiet }: { sample: Sample; playing: boolean; quiet: boolean }) {
  return (
    <div aria-hidden="true" className={styles.app} data-playing={playing || undefined} data-quiet={quiet || undefined}>
      <img src={sample.thumb} alt="" className={styles.glow} />
      <div className={styles.post}>
        <div className={styles.who}>
          <span className={styles.face}><Icon name="person" size={22} /></span>
          <span className={styles.said}>
            <span className="t15">oldfilmclips</span>
            <span className="t15">does anyone know this film??</span>
          </span>
        </div>
        <div className={styles.video} style={{ aspectRatio: sample.ratio }}>
          {sample.video ? (
            <video src={sample.video} poster={sample.thumb} muted loop playsInline autoPlay />
          ) : (
            <img src={sample.thumb} alt="" className={styles.still} />
          )}
        </div>
      </div>
      <div className={styles.counts}>
        {COUNTS.map(([icon, count]) => <span key={icon} className="t13"><Icon name={icon} size={28} />{count}</span>)}
      </div>
      <div className={styles.along}><span /></div>
    </div>
  );
}
