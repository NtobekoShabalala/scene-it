// Finds the pictures and the sound inside an MP4 or MOV file, so they can be read piece by piece. Pure; tested in
// mp4.test.ts. The parts of the file are described in ISO/IEC 14496-12, -14 and -15.

/** One piece of a track: a compressed picture, or a few hundredths of a second of sound. */
export interface Piece {
  at: number;
  size: number;
  /** When it is shown, in seconds from the start of the clip. */
  time: number;
  /** It can be read without the pieces before it. */
  whole: boolean;
}

export interface Pictures {
  /** The name of the compression as browsers know it, such as "avc1.64001f". */
  codec: string;
  settings: Uint8Array;
  /** Quarter turns to the right that set the picture upright: phones film on their side. */
  turns: number;
  pieces: Piece[];
}

export interface Sound {
  rateIndex: number;
  channels: number;
  pieces: Piece[];
}

export interface Mp4 {
  seconds: number;
  /** Null when the compression is none of those this file knows about. */
  pictures: Pictures | null;
  sound: Sound | null;
}

interface Box {
  name: string;
  /** Where its content starts and ends. */
  start: number;
  end: number;
}

const HEADER_BYTES = 8;
const LONG_HEADER_BYTES = 16;
/** In the list of compressions: what comes before the settings of a picture track. */
const PICTURE_ENTRY_BYTES = 78;
/** AAC-LC, and the two that add to it: a reader finds those by itself. */
const LOW_COMPLEXITY = 2;
const BUILT_ON_IT = [5, 29];

class Reader {
  readonly view: DataView;

  constructor(file: Uint8Array) {
    this.view = new DataView(file.buffer, file.byteOffset, file.byteLength);
  }

  byte = (at: number): number => this.view.getUint8(at);
  short = (at: number): number => this.view.getUint16(at);
  long = (at: number): number => this.view.getUint32(at);
  signed = (at: number): number => this.view.getInt32(at);
  /** A number that takes twice the room in the newer version of a box. */
  number = (at: number, wide: boolean): number => (wide ? Number(this.view.getBigInt64(at)) : this.long(at));
  name = (at: number): string => String.fromCharCode(this.byte(at), this.byte(at + 1), this.byte(at + 2), this.byte(at + 3));

  boxes(start: number, end: number): Box[] {
    const found: Box[] = [];
    let at = start;
    while (at + HEADER_BYTES <= end) {
      const long = this.long(at) === 1 && at + LONG_HEADER_BYTES <= end;
      const size = long ? this.number(at + HEADER_BYTES, true) : this.long(at) || end - at;
      const header = long ? LONG_HEADER_BYTES : HEADER_BYTES;
      if (size < header || at + size > end) break;
      found.push({ name: this.name(at + 4), start: at + header, end: at + size });
      at += size;
    }
    return found;
  }

  /** Follows a path of names down into the file. */
  inside(box: Box, ...path: string[]): Box | null {
    return path.reduce<Box | null>((at, name) => at && (this.boxes(at.start, at.end).find((b) => b.name === name) ?? null), box);
  }

  /** A table that says "so many pieces with this value" becomes one value for each piece. */
  each(box: Box | null, count: number, otherwise: number): number[] {
    const values: number[] = [];
    const rows = box ? this.long(box.start + 4) : 0;
    for (let row = 0; box && row < rows && values.length < count; row += 1) {
      const at = box.start + 8 + row * 8;
      for (let n = Math.min(this.long(at), count - values.length); n > 0; n -= 1) values.push(this.signed(at + 4));
    }
    while (values.length < count) values.push(otherwise);
    return values;
  }
}

/** Where each piece lies in the file. The file keeps them in groups. */
function places(read: Reader, stbl: Box): { at: number; size: number }[] {
  const [sizes, groups, short, long] = ["stsz", "stsc", "stco", "co64"].map((name) => read.inside(stbl, name));
  const offsets = short ?? long;
  if (!sizes || !groups || !offsets) return [];
  const same = read.long(sizes.start + 4);
  const count = read.long(sizes.start + 8);
  const found: { at: number; size: number }[] = [];
  const chunks = read.long(offsets.start + 4);
  const rows = read.long(groups.start + 4);
  const firstChunk = (row: number) => (row < rows ? read.long(groups.start + 8 + row * 12) - 1 : chunks);
  for (let row = 0; row < rows; row += 1) {
    const each = read.long(groups.start + 12 + row * 12);
    for (let chunk = firstChunk(row); chunk < firstChunk(row + 1); chunk += 1) {
      let at = read.number(offsets.start + 8 + chunk * (short ? 4 : 8), !short);
      for (let n = 0; n < each && found.length < count; n += 1) {
        const size = same || read.long(sizes.start + 12 + found.length * 4);
        found.push({ at, size });
        at += size;
      }
    }
  }
  return found;
}

/** Where in the track the clip starts: its first moments may be there only to get a reader going. */
function skipped(read: Reader, trak: Box): number {
  const edits = read.inside(trak, "edts", "elst");
  if (!edits) return 0;
  const wide = read.byte(edits.start) === 1;
  const row = wide ? 20 : 12;
  for (let n = 0; n < read.long(edits.start + 4); n += 1) {
    const at = edits.start + 8 + n * row + (wide ? 8 : 4);
    const from = wide ? read.number(at, true) : read.signed(at);
    if (from >= 0) return from;
  }
  return 0;
}

function piecesOf(read: Reader, trak: Box, stbl: Box): Piece[] {
  const mdhd = read.inside(trak, "mdia", "mdhd");
  if (!mdhd) return [];
  const second = read.long(mdhd.start + (read.byte(mdhd.start) === 1 ? 20 : 12));
  const where = places(read, stbl);
  const lengths = read.each(read.inside(stbl, "stts"), where.length, 0);
  const delays = read.each(read.inside(stbl, "ctts"), where.length, 0);
  const wholes = read.inside(stbl, "stss");
  const whole = wholes && new Set(Array.from({ length: read.long(wholes.start + 4) }, (_, n) => read.long(wholes.start + 8 + n * 4) - 1));
  let at = -skipped(read, trak);
  return where.map((place, i) => {
    const time = (at + delays[i]!) / second;
    at += lengths[i]!;
    return { ...place, time, whole: whole ? whole.has(i) : true };
  });
}

const hex = (value: number, digits = 2): string => value.toString(16).padStart(digits, "0");

/** The names browsers want: RFC 6381 for H.264, ISO/IEC 14496-15 annex E for H.265. */
function codecName(entry: string, settings: Uint8Array): string {
  const [, one = 0, two = 0, three = 0] = settings;
  if (entry.startsWith("avc")) return `${entry}.${hex(one)}${hex(two)}${hex(three)}`;
  const space = ["", "A", "B", "C"][one >> 6];
  let compatible = 0;
  for (let bit = 0; bit < 32; bit += 1) if (settings[2 + (bit >> 3)]! & (0x80 >> (bit & 7))) compatible += 2 ** bit;
  const limits = [...settings.subarray(6, 12)];
  while (limits.at(-1) === 0) limits.pop();
  return [entry, `${space}${one & 31}`, compatible.toString(16), `${one & 32 ? "H" : "L"}${settings[12]}`, ...limits.map((byte) => byte.toString(16))].join(".");
}

const SETTINGS_BOX: Record<string, string> = { avc1: "avcC", avc3: "avcC", hvc1: "hvcC", hev1: "hvcC" };

function picturesOf(read: Reader, file: Uint8Array, trak: Box, stbl: Box, entry: Box): Pictures | null {
  const tkhd = read.inside(trak, "tkhd");
  const box = read.boxes(entry.start + PICTURE_ENTRY_BYTES, entry.end).find(({ name }) => name === SETTINGS_BOX[entry.name]);
  if (!tkhd || !box) return null;
  const matrix = tkhd.start + (read.byte(tkhd.start) === 1 ? 52 : 40);
  const turns = Math.round(Math.atan2(read.signed(matrix + 4), read.signed(matrix)) / (Math.PI / 2));
  const settings = file.slice(box.start, box.end);
  return { codec: codecName(entry.name, settings), settings, turns: (turns + 4) % 4, pieces: piecesOf(read, trak, stbl) };
}

/** How the sound was made, from the "esds" part, which MOV files keep somewhere else than MP4 files. */
function soundOf(read: Reader, trak: Box, stbl: Box, entry: Box): Sound | null {
  let at = entry.start;
  while (at + 4 <= entry.end && read.name(at) !== "esds") at += 1;
  at += 8;
  while (at + 2 < entry.end) {
    const tag = read.byte(at);
    at += 1;
    while (read.byte(at) & 0x80) at += 1;
    at += 1;
    if (tag === 3) at += 3;
    else if (tag === 4) at += 13;
    else if (tag === 5) {
      const bits = read.short(at);
      const [kind, rateIndex, channels] = [bits >> 11, (bits >> 7) & 15, (bits >> 3) & 15];
      const known = kind === LOW_COMPLEXITY || BUILT_ON_IT.includes(kind);
      return known && rateIndex < 13 && channels > 0 && channels < 8 ? { rateIndex, channels, pieces: piecesOf(read, trak, stbl) } : null;
    } else return null;
  }
  return null;
}

/** The clip's length, and its first picture and AAC sound track. Null if this is no such file, or a broken one. */
export function openMp4(file: Uint8Array): Mp4 | null {
  const read = new Reader(file);
  try {
    const moov = read.boxes(0, file.length).find(({ name }) => name === "moov");
    const mvhd = moov && read.inside(moov, "mvhd");
    if (!moov || !mvhd) return null;
    const wide = read.byte(mvhd.start) === 1;
    const clip: Mp4 = { seconds: read.number(mvhd.start + (wide ? 24 : 16), wide) / read.long(mvhd.start + (wide ? 20 : 12)), pictures: null, sound: null };
    for (const trak of read.boxes(moov.start, moov.end).filter(({ name }) => name === "trak")) {
      const stbl = read.inside(trak, "mdia", "minf", "stbl");
      const stsd = stbl && read.inside(stbl, "stsd");
      const entry = stsd && read.boxes(stsd.start + 8, stsd.end)[0];
      if (!entry) continue;
      if (entry.name in SETTINGS_BOX) clip.pictures ??= picturesOf(read, file, trak, stbl, entry);
      else if (entry.name === "mp4a") clip.sound ??= soundOf(read, trak, stbl, entry);
    }
    const complete = [clip.pictures, clip.sound].every((track) => !track || (track.pieces.length > 0 && track.pieces.every(({ at, size }) => at + size <= file.length)));
    return complete && clip.seconds > 0 ? clip : null;
  } catch (error) {
    if (error instanceof RangeError) return null;
    throw error;
  }
}

const ADTS_BYTES = 7;

/** The sound as a plain AAC file (ADTS): a short header before each piece. */
export function aacFile(file: Uint8Array, { pieces, rateIndex, channels }: Sound): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(pieces.reduce((all, { size }) => all + size + ADTS_BYTES, 0));
  let to = 0;
  for (const { at, size } of pieces) {
    const length = size + ADTS_BYTES;
    out.set([0xff, 0xf1, ((LOW_COMPLEXITY - 1) << 6) | (rateIndex << 2) | (channels >> 2),
      ((channels & 3) << 6) | (length >> 11), (length >> 3) & 0xff, ((length & 7) << 5) | 0x1f, 0xfc], to);
    out.set(file.subarray(at, at + size), to + ADTS_BYTES);
    to += length;
  }
  return out;
}
