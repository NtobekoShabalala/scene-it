// Makes a large clip small enough to send, in the browser. The matcher only looks at five small pictures a second and
// listens in mono, so that is all that is kept: 30 seconds from a phone can be 100 MB, and become 2 or 3.
import { aviFile } from "./avi.ts";
import { aacFile, openMp4, type Mp4, type Pictures } from "./mp4.ts";

/** What the matcher works with (sceneit/media.py, VIDEO_FPS and SAMPLE_RATE_HZ). */
const FPS = 5;
const SOUND_RATE = 16_000;
/** The matcher makes the pictures 72 pixels high. Three times that keeps them as sharp as it sees them. The other one is
 * for a long clip full of detail that is still too large. */
const PICTURE_HEIGHTS = [216, 144];
const PICTURE_QUALITY = 0.8;
/** 30 seconds. A clip may run 0.1 s longer, but one picture more would make it longer still. */
const MOST_PICTURES = 30 * FPS;
/** For each moment the matcher's own reader takes the last picture before the middle between that moment and the next. */
const LOOK_AT = 0.5;
const JUST_BEFORE_S = 0.001;
/** How many compressed pictures may wait to be read: enough to keep going, few enough for a phone's memory. */
const MOST_WAITING = 12;
const PATIENCE_MS = 10_000;
const ALL_PATIENCE_MS = 90_000;

/** This browser can't open the clip, or can't draw it. */
export class CannotShrink extends Error {}

const pictureCount = (seconds: number): number => Math.max(1, Math.min(MOST_PICTURES, Math.round(seconds * FPS)));

/** Small copies of the pictures, all of one size, as JPEGs. */
class Album {
  readonly width: number;
  readonly height: number;
  private readonly turns: number;
  private readonly context: CanvasRenderingContext2D;
  private readonly pictures: Promise<Uint8Array>[] = [];

  constructor(width: number, height: number, mostHeight: number, turns = 0) {
    const [across, down] = turns % 2 ? [height, width] : [width, height];
    const scale = Math.min(1, mostHeight / down);
    const canvas = document.createElement("canvas");
    canvas.width = this.width = Math.max(2, Math.round((across * scale) / 2) * 2);
    canvas.height = this.height = Math.max(2, Math.round((down * scale) / 2) * 2);
    const context = canvas.getContext("2d");
    if (!context) throw new CannotShrink("no canvas");
    context.imageSmoothingQuality = "high";
    this.turns = turns;
    this.context = context;
  }

  get size(): number {
    return this.pictures.length;
  }

  add(picture: CanvasImageSource): void {
    const { context, width, height, turns } = this;
    const [across, down] = turns % 2 ? [height, width] : [width, height];
    context.setTransform(1, 0, 0, 1, width / 2, height / 2);
    context.rotate((turns * Math.PI) / 2);
    context.drawImage(picture, -across / 2, -down / 2, across, down);
    this.pictures.push(new Promise((resolve, reject) => {
      context.canvas.toBlob((blob) => {
        if (blob) blob.arrayBuffer().then((bytes) => resolve(new Uint8Array(bytes)), reject);
        else reject(new CannotShrink("no picture"));
      }, "image/jpeg", PICTURE_QUALITY);
    }));
  }

  finished(): Promise<Uint8Array[]> {
    return Promise.all(this.pictures);
  }
}

/** Does something to the video and waits for what comes of it, but not for ever. */
function until(video: HTMLVideoElement, event: string, signal: AbortSignal, begin: () => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const over = new AbortController();
    const end = (then: () => void) => () => {
      window.clearTimeout(timer);
      over.abort();
      then();
    };
    const failed = end(() => reject(new CannotShrink(`no "${event}"`)));
    const timer = window.setTimeout(failed, PATIENCE_MS);
    video.addEventListener(event, end(resolve), { signal: over.signal });
    video.addEventListener("error", failed, { signal: over.signal });
    signal.addEventListener("abort", end(() => reject(signal.reason)), { signal: over.signal });
    begin();
  });
}

/** The quick way: reads the pictures from the file one after the other, as fast as this device can. */
async function readThrough(file: Uint8Array, { codec, settings, turns, pieces }: Pictures, seconds: number, height: number, signal: AbortSignal): Promise<Album> {
  const config = { codec, description: settings };
  if (!(await VideoDecoder.isConfigSupported(config)).supported) throw new CannotShrink(`no reader for ${codec}`);
  const count = pictureCount(seconds);
  let album: Album | null = null;
  let shown: VideoFrame | null = null;
  let trouble: unknown = null;
  /** The picture on screen is the right one for every moment before the next picture comes. */
  const takeUntil = (time: number) => {
    if (!shown) return;
    album ??= new Album(shown.displayWidth, shown.displayHeight, height, turns);
    while (album.size < count && (album.size + LOOK_AT) / FPS <= time) album.add(shown);
  };
  const decoder = new VideoDecoder({
    output: (frame) => {
      try {
        takeUntil(frame.timestamp / 1e6);
      } catch (error) {
        trouble ??= error;
      }
      shown?.close();
      shown = frame;
    },
    error: (error) => {
      trouble ??= error;
    },
  });
  const enough = () => album !== null && album.size >= count;
  try {
    decoder.configure(config);
    for (const { at, size, time, whole } of pieces) {
      signal.throwIfAborted();
      if (trouble) throw trouble;
      if (enough()) break;
      decoder.decode(new EncodedVideoChunk({ type: whole ? "key" : "delta", timestamp: Math.round(time * 1e6), data: file.subarray(at, at + size) }));
      while (decoder.decodeQueueSize > MOST_WAITING && !trouble) {
        signal.throwIfAborted();
        await new Promise((resolve) => window.setTimeout(resolve, 2));
      }
    }
    if (!enough()) await decoder.flush();
    if (trouble) throw trouble;
    takeUntil(Infinity);
    if (!album) throw new CannotShrink("no pictures");
    return album;
  } finally {
    (shown as VideoFrame | null)?.close();
    if (decoder.state !== "closed") decoder.close();
  }
}

/** The way every browser knows: goes to each moment in turn. Slower, because it starts reading again every time. */
async function lookAtEach(file: File, height: number, signal: AbortSignal): Promise<{ album: Album; seconds: number }> {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  try {
    await until(video, "loadeddata", signal, () => {
      video.src = url;
      // An iPhone loads no picture before a video has been asked to play.
      video.play().then(() => video.pause(), () => undefined);
    });
    video.pause();
    const seconds = video.duration;
    if (!video.videoHeight || !Number.isFinite(seconds)) throw new CannotShrink("no picture or no length");
    const album = new Album(video.videoWidth, video.videoHeight, height);
    while (album.size < pictureCount(seconds)) {
      const time = (album.size + LOOK_AT) / FPS - JUST_BEFORE_S;
      await until(video, "seeked", signal, () => {
        video.currentTime = Math.min(time, seconds);
      });
      album.add(video);
    }
    return { album, seconds };
  } finally {
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}

function mono(sound: AudioBuffer, from: number, seconds: number): Float32Array {
  const start = Math.max(0, Math.round(from * sound.sampleRate));
  const samples = new Float32Array(Math.max(0, Math.min(sound.length - start, Math.round(seconds * sound.sampleRate))));
  for (let channel = 0; channel < sound.numberOfChannels; channel += 1) {
    const data = sound.getChannelData(channel);
    for (let i = 0; i < samples.length; i += 1) samples[i]! += data[start + i]! / sound.numberOfChannels;
  }
  return samples;
}

/**
 * The clip's sound, or null for a silent clip and for sound this browser can't read: the pictures can do without it.
 * It is taken out of the file first, because Safari can't read the sound of a film recorded by an iPhone where it is
 * (https://bugs.webkit.org/show_bug.cgi?id=228971).
 */
async function soundOf(file: Uint8Array<ArrayBuffer>, mp4: Mp4 | null, seconds: number) {
  const context = new OfflineAudioContext(1, 1, SOUND_RATE);
  const sound = mp4?.sound;
  const [bytes, from] = sound ? [aacFile(file, sound), -sound.pieces[0]!.time] : [file.slice(), 0];
  try {
    const samples = mono(await context.decodeAudioData(bytes.buffer), from, seconds);
    return samples.length ? { rate: SOUND_RATE, samples } : null;
  } catch {
    return null;
  }
}

/** The same clip in at most so many bytes. Throws CannotShrink when this browser can't do that. */
export async function shrinkClip(file: File, mostBytes: number, cancelled: AbortSignal): Promise<File> {
  const stop = new AbortController();
  const signal = stop.signal;
  const timer = window.setTimeout(() => stop.abort(new CannotShrink("it takes too long")), ALL_PATIENCE_MS);
  cancelled.addEventListener("abort", () => stop.abort(cancelled.reason), { signal });
  try {
    cancelled.throwIfAborted();
    const bytes = new Uint8Array(await file.arrayBuffer());
    const mp4 = openMp4(bytes);
    for (const height of PICTURE_HEIGHTS) {
      const quick = mp4?.pictures && "VideoDecoder" in window ? await readThrough(bytes, mp4.pictures, mp4.seconds, height, signal).catch(() => null) : null;
      signal.throwIfAborted();
      const { album, seconds } = quick && mp4 ? { album: quick, seconds: mp4.seconds } : await lookAtEach(file, height, signal);
      const small = aviFile({
        width: album.width, height: album.height, fps: FPS, pictures: await album.finished(), sound: await soundOf(bytes, mp4, seconds),
      });
      if (small.length <= mostBytes) return new File([small], "clip.avi", { type: "video/x-msvideo" });
    }
    throw new CannotShrink("still too large");
  } catch (error) {
    if (cancelled.aborted || error instanceof CannotShrink) throw error;
    throw new CannotShrink(String(error));
  } finally {
    window.clearTimeout(timer);
    stop.abort();
  }
}
