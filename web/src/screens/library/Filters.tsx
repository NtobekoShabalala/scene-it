// Genre, director and length. They work together, and an option shows only when it would find something.
import { useState, type ReactNode } from "react";
import { titleOf, type TitleId } from "../../catalogue/films.ts";
import { LENGTHS, fits, type Rule } from "../../lib/library.ts";
import { RoundButton } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Still } from "../../ui/Still.tsx";
import styles from "./Filters.module.css";

type Kind = keyof Rule;

const KINDS: { kind: Kind; name: string }[] = [
  { kind: "genre", name: "Genre" },
  { kind: "director", name: "Director" },
  { kind: "length", name: "Length" },
];

interface Option {
  value: string;
  films: TitleId[];
}

function optionsOf(kind: Kind, films: TitleId[], rule: Rule): Option[] {
  const titles = films.map(titleOf);
  const values =
    kind === "length" ? LENGTHS.map((l) => l.name) : [...new Set(titles.flatMap((t) => (kind === "genre" ? t.genres : t.directors)))].sort();
  return values
    .map((value) => ({ value, films: titles.filter((t) => fits(t, { ...rule, [kind]: value })).map((t) => t.id) }))
    .filter((option) => option.films.length > 0);
}

/** Two round pictures, one partly over the other. */
function Pair({ films }: { films: TitleId[] }) {
  return <span className={styles.pair}>{films.slice(0, 2).map((film) => <Still key={film} film={film} width={30} height={30} radius={15} />)}</span>;
}

function Strip({ on, side, children }: { on: boolean; side: "left" | "right"; children: ReactNode }) {
  return <div className={`sideways ${styles.strip}`} data-on={on || undefined} data-side={side} inert={!on}>{children}</div>;
}

interface Props {
  films: TitleId[];
  rule: Rule;
  onChange: (rule: Rule) => void;
}

export function Filters({ films, rule, onChange }: Props) {
  const [picking, setPicking] = useState<Kind | null>(null);
  const without = (kind: Kind): Rule => {
    const { [kind]: _gone, ...rest } = rule;
    return rest;
  };
  return (
    <div className={styles.filters}>
      <Strip on={picking === null} side="left">
        {KINDS.map(({ kind, name }, i) => {
          const chosen = rule[kind];
          return chosen ? (
            <button key={kind} type="button" className={`glass-pine ${styles.pill}`} aria-label={`Remove filter: ${chosen}`} onClick={() => onChange(without(kind))}>
              {chosen}<Icon name="close" size={18} weight={2.4} />
            </button>
          ) : (
            <button key={kind} type="button" className={`glass ${styles.pill}`} aria-label={`Filter by ${name.toLowerCase()}`} onClick={() => setPicking(kind)}>
              {kind === "length" ? <Icon name="clock" size={20} /> : <Pair films={i ? films : [...films].reverse()} />}
              {name}<Icon name="down" size={16} weight={2.4} color="var(--muted)" />
            </button>
          );
        })}
      </Strip>
      {KINDS.map(({ kind }) => (
        <Strip key={kind} on={picking === kind} side="right">
          <RoundButton icon="close" label="Back to all filters" onClick={() => setPicking(null)} />
          {optionsOf(kind, films, without(kind)).map((option) => (
            <button key={option.value} type="button" className={`glass ${styles.pill}`} onClick={() => { onChange({ ...rule, [kind]: option.value }); setPicking(null); }}>
              {kind === "director" && <Still film={option.films[0]} width={30} height={30} radius={15} />}
              {option.value}
              {kind !== "director" && <span className="muted w5">{option.films.length}</span>}
            </button>
          ))}
        </Strip>
      ))}
    </div>
  );
}
