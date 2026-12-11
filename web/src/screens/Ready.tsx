import { PrimaryAction, Row } from "../components/parts.tsx";

export function Ready({ onChoose, filmCount }: { onChoose: () => void; filmCount: number | null }) {
  return (
    <>
      <h1 className="si-d si-d--xl">
        Drop a clip.
        <br />
        Find the film.
      </h1>
      <div className="grid">
        <div className="ready__intro">
          <p className="si-body">
            Scene-It tells you which film a clip comes from, where in it the clip starts, and how fast it plays. If it
            isn't sure, it says so.
          </p>
          <div className="si-actions">
            <PrimaryAction label="Choose a clip" onClick={onChoose} />
            <a className="si-link" href="#/catalogue">
              {filmCount ? `See the ${filmCount} films` : "See the catalogue"}
            </a>
          </div>
        </div>
        <section className="ready__drop si-drop" aria-label="Drop target">
          <span className="si-label" style={{ lineHeight: "20px" }}>
            Drop a clip anywhere on this page
            <br />
            or paste a file
          </span>
        </section>
      </div>
      <ol className="si-rows">
        <Row n={1} label="Length">3 to 30 seconds</Row>
        <Row n={2} label="Formats">MP4, MOV or WebM</Row>
        <Row n={3} label="Edits it handles">Portrait crops, colour grades, new music, speed-ups</Row>
      </ol>
    </>
  );
}
