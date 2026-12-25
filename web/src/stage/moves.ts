// How one screen flows into the next. A move is a list of element animations that run together.
//
// The pictures: a page marks its big picture with data-top, and anything that opens a page marks its small one with
// data-pic. When both are on screen, the small picture grows into the big one, and back again.
import { GLIDE, LAND } from "../lib/motion.ts";

export type Step = [el: Element, frames: Keyframe[], options: KeyframeAnimationOptions];
export interface Move {
  steps: Step[];
  /** Runs once the move has ended, before the animations are taken off. */
  end?: () => void;
}

const FORWARD: KeyframeAnimationOptions = { duration: 520, easing: LAND };
const SEEN = { opacity: 1, transform: "none" };

/** Tabs slide the way you are going: 1 to the right, -1 to the left. */
export function slide(a: Element, b: Element, way: number): Move {
  return {
    steps: [
      [a, [SEEN, { opacity: 0.4, transform: `translateX(${-way * 100}%)` }], FORWARD],
      [b, [{ opacity: 0.4, transform: `translateX(${way * 100}%)` }, SEEN], FORWARD],
    ],
  };
}

/** A page that belongs beside another one, such as a playlist: it comes in from the right and goes back there. */
export function aside(a: Element, b: Element, back: boolean): Move {
  const [page, under] = back ? [a, b] : [b, a];
  const pageFrames = [{ transform: "translateX(100%)" }, { transform: "none" }];
  const underFrames = [SEEN, { opacity: 0.4, transform: "translateX(-23%)" }];
  const options: KeyframeAnimationOptions = { duration: 460, easing: GLIDE };
  return {
    steps: [
      [page, back ? pageFrames.reverse() : pageFrames, options],
      [under, back ? underFrames.reverse() : underFrames, options],
    ],
  };
}

export function deeper(a: Element, b: Element): Move {
  return {
    steps: [
      [a, [SEEN, { opacity: 0, transform: "scale(.95)" }], { duration: 220, easing: "ease" }],
      [b, [{ opacity: 0, transform: "translateY(44px)" }, SEEN], { duration: 480, delay: 120, easing: GLIDE }],
    ],
  };
}

export function nearer(a: Element, b: Element): Move {
  return {
    steps: [
      [a, [SEEN, { opacity: 0, transform: "translateY(44px)" }], { duration: 220, easing: "cubic-bezier(.4,0,.7,1)" }],
      [b, [{ opacity: 0, transform: "scale(.95)" }, SEEN], { duration: 440, delay: 110, easing: GLIDE }],
    ],
  };
}

/** With reduced motion every move is a short fade. */
export function fade(a: Element, b: Element): Move {
  return { steps: [[a, [{ opacity: 1 }, { opacity: 0 }], { duration: 140 }], [b, [{ opacity: 0 }, { opacity: 1 }], { duration: 140 }]] };
}

interface Box { x: number; y: number; w: number; h: number; r: number }

function boxOf(el: Element, root: Element): Box {
  const outer = root.getBoundingClientRect();
  const box = el.getBoundingClientRect();
  return { x: box.left - outer.left, y: box.top - outer.top, w: box.width, h: box.height, r: Number.parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0 };
}

interface Flight {
  copy: HTMLElement;
  small: HTMLElement;
  /** What lies over the big picture and should fade, such as the shade behind the clock. */
  over: Element[];
  near: Keyframe;
  far: Keyframe;
  land: () => void;
}

const px = (n: number) => `${n.toFixed(2)}px`;

/** A copy of the big picture cropped to the small one. It carries both, so one turns into the other on the way. */
function takeOff(pic: HTMLElement | null, page: Element, sky: HTMLElement): Flight | null {
  const hero = page.querySelector<HTMLElement>("[data-top]");
  if (!pic?.isConnected || !pic.offsetWidth || !hero) return null;
  const big = boxOf(hero, sky);
  const tile = boxOf(pic, sky);
  const [w, h] = [sky.clientWidth, sky.clientHeight];
  const outOfSight = tile.y > h - 14 || tile.y + tile.h < 40 || tile.x > w - 6 || tile.x + tile.w < 6 || big.y + big.h < 90;
  if (outOfSight) return null;

  const scale = Math.max(tile.w / big.w, tile.h / big.h);
  const crop = { w: tile.w / scale, h: tile.h / scale };
  const [x, y] = [(big.w - crop.w) / 2, (big.h - crop.h) / 2];
  const copy = document.createElement("div");
  const large = hero.cloneNode(true) as HTMLElement;
  const small = pic.cloneNode(true) as HTMLElement;
  Object.assign(copy.style, {
    position: "absolute", left: px(big.x), top: px(big.y), width: px(big.w), height: px(big.h), transformOrigin: "0 0", willChange: "transform, clip-path",
  });
  Object.assign(large.style, { position: "absolute", inset: "0", margin: "0" });
  Object.assign(small.style, {
    position: "absolute", left: px(x), top: px(y), width: px(crop.w), height: px(crop.h), maxWidth: "none", margin: "0", borderRadius: "0", display: "block",
  });
  copy.append(large, small);
  sky.append(copy);
  pic.style.visibility = "hidden";
  hero.style.opacity = "0";
  return {
    copy,
    small,
    over: [...large.querySelectorAll("[data-over]")],
    near: {
      transform: `translate(${px(tile.x - big.x - scale * x)}, ${px(tile.y - big.y - scale * y)}) scale(${scale.toFixed(4)})`,
      clipPath: `inset(${px(y)} ${px(x)} ${px(y)} ${px(x)} round ${px(tile.r / scale)})`,
    },
    far: { transform: "translate(0px, 0px) scale(1)", clipPath: `inset(0px 0px 0px 0px round ${px(big.r)})` },
    land: () => {
      copy.remove();
      pic.style.visibility = "";
      hero.style.opacity = "";
    },
  };
}

/** The small picture grows into the page, and the page's words follow in steps. Null when it can't be seen. */
export function grow(a: Element, b: Element, pic: HTMLElement | null, sky: HTMLElement): Move | null {
  const flight = takeOff(pic, b, sky);
  if (!flight) return null;
  const words = [...(b.querySelector("[data-words]")?.children ?? [])];
  return {
    steps: [
      [flight.copy, [flight.near, flight.far], { duration: 600, easing: LAND }],
      [flight.small, [{ opacity: 1 }, { opacity: 0 }], { duration: 260, delay: 60, easing: "ease" }],
      ...flight.over.map((el): Step => [el, [{ opacity: 0 }, { opacity: 1 }], { duration: 300, delay: 240 }]),
      [a, [SEEN, { opacity: 0, transform: "scale(.94)" }], { duration: 300, easing: "ease" }],
      ...words.map((el, i): Step => {
        const late = Math.min(i, 8);
        return [el, [{ opacity: 0, transform: `translateY(${26 + late * 5}px)` }, SEEN], { duration: 500, delay: 130 + late * 34, easing: GLIDE }];
      }),
      ...[...b.querySelectorAll("[data-control]")].map((el): Step => [el, [{ opacity: 0 }, { opacity: 1 }], { duration: 260, delay: 340 }]),
    ],
    end: flight.land,
  };
}

/** The same the other way round: the page's picture goes back into the small one it came from. */
export function shrink(a: Element, b: Element, pic: HTMLElement | null, sky: HTMLElement): Move | null {
  const flight = takeOff(pic, a, sky);
  if (!flight) return null;
  return {
    steps: [
      [flight.copy, [flight.far, flight.near], { duration: 540, easing: LAND }],
      [flight.small, [{ opacity: 0 }, { opacity: 1 }], { duration: 240, delay: 200, easing: "ease" }],
      ...flight.over.map((el): Step => [el, [{ opacity: 1 }, { opacity: 0 }], { duration: 160 }]),
      [a, [{ opacity: 1 }, { opacity: 0 }], { duration: 150, easing: "linear" }],
      [b, [{ opacity: 0, transform: "scale(.94)" }, SEEN], { duration: 440, delay: 90, easing: GLIDE }],
    ],
    end: flight.land,
  };
}
