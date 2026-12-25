// The picture of a clip. A clip that can be played plays over it, without sound. Until it does, or when it can't, and
// with reduced motion, the picture is what people see.
import { useEffect, useRef, useState, type Ref } from "react";
import { calm } from "../lib/motion.ts";
import styles from "./ClipPicture.module.css";

interface Props {
  thumb: string;
  video?: string | null;
  alt?: string;
  /** False shows the picture again, for example before it flies into a page. */
  playing?: boolean;
  /** For the picture alone. */
  still?: string;
  className?: string;
  ref?: Ref<HTMLSpanElement>;
}

export function ClipPicture({ thumb, video, alt = "", playing = true, still = "", className = "", ref }: Props) {
  const [ready, setReady] = useState(false);
  const film = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (!playing) film.current?.pause();
  }, [playing]);
  return (
    <span ref={ref} data-pic className={`${styles.clip} ${className}`}>
      <img src={thumb} alt={alt} className={still} />
      {video && !calm() && (
        <video ref={film} src={video} data-on={(ready && playing) || undefined} aria-hidden="true" tabIndex={-1} autoPlay muted loop playsInline disablePictureInPicture onPlaying={() => setReady(true)} />
      )}
    </span>
  );
}
