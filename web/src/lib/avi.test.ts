import { test } from "node:test";
import assert from "node:assert/strict";
import { aviFile } from "./avi.ts";

const picture = (size: number, byte: number) => new Uint8Array(size).fill(byte);
const text = (file: Uint8Array, at: number) => String.fromCharCode(...file.subarray(at, at + 4));

/** Every chunk in the file, with where its content is: [name, at, size]. */
function chunks(file: Uint8Array, at = 12, end = file.length): [string, number, number][] {
  const view = new DataView(file.buffer);
  const found: [string, number, number][] = [];
  while (at < end) {
    const [name, size] = [text(file, at), view.getUint32(at + 4, true)];
    if (name === "LIST") found.push([text(file, at + 8), at + 12, size - 4], ...chunks(file, at + 12, at + 8 + size));
    else found.push([name, at + 8, size]);
    at += 8 + size + (size % 2);
  }
  assert.equal(at, end, "the sizes add up");
  return found;
}

const five = { width: 32, height: 18, fps: 5, pictures: [picture(9, 1), picture(12, 2), picture(7, 3)] };

test("pictures and sound go into the file in turn, and the index knows where each of them is", () => {
  const samples = new Float32Array(16_000 * 0.7).fill(0.5);
  const file = aviFile({ ...five, sound: { rate: 16_000, samples } });
  const view = new DataView(file.buffer);
  assert.equal(text(file, 0), "RIFF");
  assert.equal(view.getUint32(4, true), file.length - 8);
  assert.equal(text(file, 8), "AVI ");
  const all = chunks(file);
  const pieces = all.filter(([name]) => name === "00dc" || name === "01wb");
  assert.deepEqual(pieces.map(([name, , size]) => [name, size]), [["00dc", 9], ["01wb", 6400], ["00dc", 12], ["01wb", 6400], ["00dc", 7], ["01wb", 6400], ["01wb", 3200]]);
  const movi = all.find(([name]) => name === "movi")![1] - 4;
  const index = all.find(([name]) => name === "idx1")![1];
  pieces.forEach(([name, at, size], i) => {
    assert.equal(text(file, index + i * 16), name);
    assert.equal(view.getUint32(index + i * 16 + 8, true), at - 8 - movi);
    assert.equal(view.getUint32(index + i * 16 + 12, true), size);
  });
});

test("the sound is kept as 16-bit numbers, and what is too loud is cut off", () => {
  const file = aviFile({ ...five, sound: { rate: 16_000, samples: Float32Array.of(0, 1, -1, 2, -2, 0.5) } });
  const [, at] = chunks(file).find(([name]) => name === "01wb")!;
  assert.deepEqual([...new Int16Array(file.slice(at, at + 12).buffer)], [0, 32767, -32767, 32767, -32767, 16384]);
});

test("a silent clip has one stream", () => {
  const file = aviFile({ ...five, sound: null });
  const all = chunks(file);
  assert.equal(all.filter(([name]) => name === "strh").length, 1);
  assert.equal(all.filter(([name]) => name === "01wb").length, 0);
  assert.equal(new DataView(file.buffer).getUint32(all.find(([name]) => name === "avih")![1] + 24, true), 1);
});
