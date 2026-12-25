// Lets rows open when they join a list and close when they leave it, instead of appearing and vanishing.
import { useLayoutEffect, useState } from "react";
import { calm } from "../../lib/motion.ts";

const FOLD_MS = 460;

export interface Folding<T> {
  item: T;
  open: boolean;
}

/** The new list with the rows that left it still in their place, shut. */
export function withLeaving<T>(was: T[], now: T[]): T[] {
  const all = [...now];
  was.forEach((item, i) => {
    if (now.includes(item)) return;
    const before = was.slice(0, i).reverse().find((x) => all.includes(x));
    all.splice(before === undefined ? 0 : all.indexOf(before) + 1, 0, item);
  });
  return all;
}

export function useFolding<T extends string>(items: T[]): Folding<T>[] {
  const settled = () => items.map((item) => ({ item, open: true }));
  const [rows, setRows] = useState<Folding<T>[]>(settled);
  const key = items.join(" ");
  useLayoutEffect(() => {
    if (calm()) {
      setRows(settled());
      return;
    }
    setRows((was) => {
      const here = was.filter((row) => row.open).map((row) => row.item);
      if (here.join(" ") === key) return was;
      return withLeaving(here, items).map((item) => ({ item, open: here.includes(item) }));
    });
    // Two frames, so the browser has drawn a new row shut before it opens.
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => setRows((was) => was.map((row) => ({ ...row, open: items.includes(row.item) }))));
    });
    const tidy = window.setTimeout(() => setRows(settled()), FOLD_MS);
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(tidy);
    };
    // The list is compared by what is in it, not by which array it came in.
  }, [key]);
  return rows;
}
