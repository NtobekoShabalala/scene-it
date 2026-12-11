import type { MatcherError } from "../api/types.ts";
import { PrimaryAction } from "../components/parts.tsx";
import { errorCopy, type ClipFacts } from "../lib/errors.ts";

interface Props {
  error: MatcherError;
  fileName: string | null;
  facts: ClipFacts;
  onChoose: () => void;
  onRetry: () => void;
}

export function ErrorScreen({ error, fileName, facts, onChoose, onRetry }: Props) {
  const copy = errorCopy(error, facts);
  return (
    <div className="error-page" role="alert">
      <span className="si-label si-label--ink si-status">
        <span className="si-dot si-dot--attention" aria-hidden="true" />
        {copy.label}
      </span>
      <h1 className="si-d si-d--l" style={{ fontSize: "clamp(48px, 8vw, 104px)" }}>{copy.title}</h1>
      <p className="si-body">{copy.text}</p>
      {copy.command && <p className="si-code">{copy.command}</p>}
      {fileName && <span className="si-label si-num">{fileName}</span>}
      <div className="si-actions">
        {copy.action === "retry" ? (
          <>
            <PrimaryAction label="Try again" onClick={onRetry} />
            <button type="button" className="si-pill" onClick={onChoose}>Choose another clip</button>
          </>
        ) : (
          <PrimaryAction label="Choose another clip" onClick={onChoose} />
        )}
      </div>
    </div>
  );
}
