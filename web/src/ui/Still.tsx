// A film's picture. `data-pic` lets it grow into the film's page.
import { stillUrl, type TitleId } from "../catalogue/films.ts";
import styles from "./Still.module.css";

interface Props {
  film: TitleId;
  width?: number | string;
  height: number;
  radius?: number;
  alt?: string;
  className?: string;
}

export function Still({ film, width = "100%", height, radius = 16, alt = "", className = "" }: Props) {
  return <img data-pic src={stillUrl(film)} alt={alt} draggable={false} className={`${styles.still} ${className}`} style={{ width, height, borderRadius: radius }} />;
}

/** The picture of a playlist: its first film, or an empty frame. */
export function Cover({ film, width, height, radius }: { film: TitleId | null; width: number | string; height: number; radius: number }) {
  return film ? (
    <Still film={film} width={width} height={height} radius={radius} />
  ) : (
    <span className={`glass ${styles.empty}`} style={{ width, height, borderRadius: radius }} />
  );
}
