import { test } from "node:test";
import assert from "node:assert/strict";
import { aacFile, openMp4 } from "./mp4.ts";

// A tiny MP4 made here, box by box: two sideways pictures with a third that is shown between them, and three pieces of sound.
const bytes = (...values: number[]) => Uint8Array.from(values);
const longs = (...values: number[]) => bytes(...values.flatMap((v) => [(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255]));
const joined = (...parts: Uint8Array[]) => bytes(...parts.flatMap((part) => [...part]));
const letters = (text: string) => bytes(...[...text].map((letter) => letter.charCodeAt(0)));
const box = (name: string, ...content: Uint8Array[]) => joined(longs(8 + content.reduce((n, part) => n + part.length, 0)), letters(name), ...content);
const table = (name: string, ...rows: number[][]) => box(name, longs(0, rows.length, ...rows.flat()));

const MEDIA = box("mdat", bytes(1, 1, 1, 1, 2, 2, 3, 3, 3), bytes(7, 8, 8, 9, 9, 9));
const ONE = 0x10000;
const SIDEWAYS = [0, ONE, 0, -ONE, 0, 0, 0, 0, 0x40000000];

function track(kind: string, second: number, entry: Uint8Array, stbl: Uint8Array[], extra: Uint8Array[] = []) {
  return box("trak", box("tkhd", longs(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, ...SIDEWAYS, 0, 0)), ...extra,
    box("mdia", box("mdhd", longs(0, 0, 0, second, 0, 0)), box("hdlr", longs(0, 0), letters(kind)),
      box("minf", box("stbl", box("stsd", longs(0, 1), entry), ...stbl))));
}

const AVC = joined(bytes(1, 0x64, 0, 0x1f), bytes(9, 9));
const HEVC = bytes(1, 0x01, 0x60, 0, 0, 0, 0xb0, 0, 0, 0, 0, 0, 93);
const pictures = (codec: string, settings: Uint8Array, at = 8) => track("vide", 100, box(codec, new Uint8Array(78), box(codec === "avc1" ? "avcC" : "hvcC", settings)), [
  table("stts", [3, 20]), table("ctts", [1, 20], [1, 40], [1, 0]), table("stss", [1]),
  box("stsz", longs(0, 0, 3, 4, 2, 3)), table("stsc", [1, 3, 1]), table("stco", [at]),
], [box("edts", table("elst", [60, 20, ONE]))]);

// The settings say: AAC-LC, 44.1 kHz, two channels.
const ESDS = box("esds", longs(0), bytes(3, 0x80, 0x80, 0x80, 25, 0, 2, 0), bytes(4, 17, 0x40, 0x15, ...new Array(11).fill(0)), bytes(5, 2, 0x12, 0x10));
const sound = track("soun", 44_100, box("mp4a", new Uint8Array(28), ESDS), [
  table("stts", [3, 1024]), box("stsz", longs(0, 0, 3, 1, 2, 3)), table("stsc", [1, 1, 1], [2, 2, 1]), table("stco", [17], [18]),
], [box("edts", table("elst", [60, 1024, ONE]))]);

const file = (...tracks: Uint8Array[]) => joined(MEDIA, box("moov", box("mvhd", longs(0, 0, 0, 1000, 600)), ...tracks));

test("pictures come with their place, the time they are shown and the way up", () => {
  const clip = openMp4(file(sound, pictures("avc1", AVC)))!;
  assert.equal(clip.seconds, 0.6);
  assert.equal(clip.pictures?.codec, "avc1.64001f");
  assert.deepEqual(clip.pictures.settings, AVC);
  assert.equal(clip.pictures.turns, 1);
  assert.deepEqual(clip.pictures.pieces, [
    { at: 8, size: 4, time: 0, whole: true }, { at: 12, size: 2, time: 0.4, whole: false }, { at: 14, size: 3, time: 0.2, whole: false },
  ]);
});

test("an iPhone's own compression gets the name browsers know it by", () => {
  assert.equal(openMp4(file(pictures("hvc1", HEVC)))?.pictures?.codec, "hvc1.1.6.L93.b0");
});

test("the sound becomes a file of its own, with a header before each piece", () => {
  const whole = file(sound);
  const found = openMp4(whole)!.sound!;
  assert.deepEqual([found.rateIndex, found.channels], [4, 2]);
  assert.equal(found.pieces[0]?.time, -1024 / 44_100);
  const aac = aacFile(whole, found);
  assert.deepEqual([...aac.subarray(0, 8)], [0xff, 0xf1, 0x50, 0x80, 0x01, 0x1f, 0xfc, 7]);
  assert.deepEqual([...aac.subarray(15, 17)], [8, 8]);
  assert.deepEqual([...aac.subarray(24)], [9, 9, 9]);
});

test("a file that is no MP4, or that ends too early, is left to the browser", () => {
  const whole = file(pictures("avc1", AVC), sound);
  assert.equal(openMp4(new Uint8Array(40)), null);
  assert.equal(openMp4(letters("RIFF....AVI ")), null);
  for (let end = 0; end < whole.length; end += 7) assert.doesNotThrow(() => openMp4(whole.subarray(0, end)));
  assert.equal(openMp4(file(pictures("avc1", AVC, 5000))), null, "its pictures lie past the end");
});
