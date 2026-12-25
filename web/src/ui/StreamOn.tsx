// Where to watch a film, free places first.
import type { Film } from "../catalogue/films.ts";
import { SERVICES, ServiceIcon } from "./ServiceIcon.tsx";
import styles from "./StreamOn.module.css";

export function StreamOn({ film }: { film: Film }) {
  return (
    <section className={styles.stream}>
      <h2 className="t20">Stream on</h2>
      <ul className={styles.list}>
        {film.watch.map(({ on, url }) => {
          const { name, free } = SERVICES[on];
          return (
            <li key={on}>
              <a href={url} target="_blank" rel="noreferrer" className={styles.link} aria-label={`Stream ${film.title} on ${name}, ${free ? "free" : "paid"}`}>
                <span className={`glass ${styles.icon}`}><ServiceIcon service={on} /></span>
                <span className={`t13 w6 ${styles.name}`}>{name}</span>
                <span className={free ? "t13 mint" : "t13 muted"}>{free ? "Free" : "Paid"}</span>
              </a>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
