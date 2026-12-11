import type { Film } from "../api/types.ts";
import { clockText, fpsText } from "../lib/format.ts";

export function Catalogue({ films, offline }: { films: Film[]; offline: boolean }) {
  return (
    <>
      <h1 className="si-d si-d--xl">Catalogue.</h1>
      {offline && films.length === 0 ? (
        <p className="si-body">The matcher isn't running, so the catalogue can't be read. Start it, then reload this page.</p>
      ) : (
        <>
          <p className="si-body">
            Scene-It can identify clips from these {films.length} films. A clip from anything else gets an honest no match.
          </p>
          <ol className="si-rows">
            {films.map((film, i) => (
              <li key={film.film_id} className="si-row catalogue-row">
                <span className="si-label si-num">({String(i + 1).padStart(2, "0")})</span>
                <span className="si-history__what">{film.title}</span>
                <span className="si-label si-num">{fpsText(film.fps)}</span>
                <span className="si-tc si-tc--s" style={{ textAlign: "right" }}>{clockText(film.duration_s)}</span>
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  );
}
