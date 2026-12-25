// Writes a small video file by hand: JPEG pictures and plain mono sound in an AVI, the simplest file a matcher can read.
// Pure; tested in avi.test.ts. The format: https://learn.microsoft.com/windows/win32/directshow/avi-riff-file-reference

export interface SmallClip {
  width: number;
  height: number;
  /** Pictures a second. */
  fps: number;
  /** One JPEG for each picture. */
  pictures: Uint8Array[];
  /** Sound from -1 to 1, or null for a silent clip. */
  sound: { rate: number; samples: Float32Array } | null;
}

const HAS_INDEX = 0x10;
const KEY_FRAME = 0x10;
const PLAIN_SOUND = 1;
const SAMPLE_BYTES = 2;
const SAMPLE_BITS = 16;
const PICTURE = "00dc";
const SOUND = "01wb";

type Part = Uint8Array<ArrayBuffer>;

const letters = (text: string): Part => Uint8Array.from(text, (letter) => letter.charCodeAt(0));

const joined = (parts: Uint8Array[]): Part => {
  const all = new Uint8Array(parts.reduce((size, part) => size + part.length, 0));
  let at = 0;
  for (const part of parts) {
    all.set(part, at);
    at += part.length;
  }
  return all;
};

/** Whole numbers of 32 bits, the lowest byte first. */
function longs(...values: number[]): Part {
  const view = new DataView(new ArrayBuffer(values.length * 4));
  values.forEach((value, i) => view.setUint32(i * 4, value, true));
  return new Uint8Array(view.buffer);
}

function shorts(...values: number[]): Part {
  const view = new DataView(new ArrayBuffer(values.length * 2));
  values.forEach((value, i) => view.setUint16(i * 2, value, true));
  return new Uint8Array(view.buffer);
}

/** A name, a size and the content, which always fills an even number of bytes. */
const chunk = (name: string, content: Uint8Array): Part =>
  joined([letters(name), longs(content.length), content, new Uint8Array(content.length % 2)]);

const list = (name: string, ...parts: Uint8Array[]): Part => chunk("LIST", joined([letters(name), ...parts]));

function sixteenBit(samples: Float32Array): Part {
  const view = new DataView(new ArrayBuffer(samples.length * SAMPLE_BYTES));
  samples.forEach((sample, i) => view.setInt16(i * SAMPLE_BYTES, Math.round(Math.max(-1, Math.min(1, sample)) * 32767), true));
  return new Uint8Array(view.buffer);
}

function streamHeader(kind: string, codec: Uint8Array, scale: number, rate: number, length: number, largest: number, sampleBytes: number): Part {
  return chunk("strh", joined([letters(kind), codec, longs(0, 0, 0, scale, rate, 0, length, largest, 0xffffffff, sampleBytes), shorts(0, 0, 0, 0)]));
}

export function aviFile({ width, height, fps, pictures, sound }: SmallClip): Part {
  const bytes = sound ? sixteenBit(sound.samples) : null;
  const soundEach = sound ? Math.round(sound.rate / fps) * SAMPLE_BYTES : 0;
  const largest = Math.max(...pictures.map((picture) => picture.length), soundEach);

  const pictureStream = list("strl",
    streamHeader("vids", letters("MJPG"), 1, fps, pictures.length, largest, 0),
    chunk("strf", joined([longs(40, width, height), shorts(1, 24), letters("MJPG"), longs(width * height * 3, 0, 0, 0, 0)])));
  const soundStream = sound && bytes && list("strl",
    streamHeader("auds", longs(0), 1, sound.rate, sound.samples.length, soundEach, SAMPLE_BYTES),
    chunk("strf", joined([shorts(PLAIN_SOUND, 1), longs(sound.rate, sound.rate * SAMPLE_BYTES), shorts(SAMPLE_BYTES, SAMPLE_BITS)])));
  const header = list("hdrl",
    chunk("avih", longs(Math.round(1e6 / fps), 0, 0, HAS_INDEX, pictures.length, 0, soundStream ? 2 : 1, largest, width, height, 0, 0, 0, 0)),
    pictureStream, ...(soundStream ? [soundStream] : []));

  // Each picture is followed by the sound that goes with it. Sound that runs on after the last picture goes last.
  const pieces: Uint8Array[] = [];
  const index: Uint8Array[] = [];
  let at = 4;
  const add = (name: string, content: Uint8Array) => {
    if (!content.length) return;
    const piece = chunk(name, content);
    pieces.push(piece);
    index.push(letters(name), longs(KEY_FRAME, at, content.length));
    at += piece.length;
  };
  pictures.forEach((picture, i) => {
    add(PICTURE, picture);
    if (bytes) add(SOUND, bytes.subarray(i * soundEach, (i + 1) * soundEach));
  });
  if (bytes) add(SOUND, bytes.subarray(pictures.length * soundEach));

  return chunk("RIFF", joined([letters("AVI "), header, list("movi", ...pieces), chunk("idx1", joined(index))]));
}
