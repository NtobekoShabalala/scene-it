// Reads what the browser can learn about a clip before upload: its length and first frame.
// Browsers can't decode every format the matcher can (e.g. some MKV), so every field may be
// null and the upload goes ahead anyway: the matcher is the judge.

export interface ClipPreview {
  durationS: number | null;
  width: number | null;
  height: number | null;
  /** First frame as a small JPEG data URL, for the processing screen and history. */
  thumb: string | null;
}

const THUMB_WIDTH = 320;
const THUMB_QUALITY = 0.7;
const PREVIEW_TIMEOUT_MS = 4000;
/** Seek a little past 0: some files show a black first frame. */
const THUMB_TIME_S = 0.1;

export function isVideoFile(file: File): boolean {
  if (file.type) return file.type.startsWith("video/");
  return /\.(mp4|m4v|mov|webm|mkv|avi|mpg|mpeg|3gp|ts)$/i.test(file.name);
}

/** Resolves with what could be learned in time. It never fails. */
export function readClipPreview(file: File): Promise<ClipPreview> {
  const found: ClipPreview = { durationS: null, width: null, height: null, thumb: null };
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const video = document.createElement("video");
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      URL.revokeObjectURL(url);
      video.removeAttribute("src");
      video.load();
      resolve(found);
    };
    const timer = window.setTimeout(done, PREVIEW_TIMEOUT_MS);
    video.muted = true;
    video.preload = "auto";
    video.playsInline = true;
    video.onerror = done;
    video.onloadedmetadata = () => {
      const { duration, videoWidth, videoHeight } = video;
      const hasEnd = Number.isFinite(duration);
      Object.assign(found, { durationS: hasEnd ? duration : null, width: videoWidth || null, height: videoHeight || null });
      video.currentTime = Math.min(THUMB_TIME_S, hasEnd ? duration / 2 : 0);
    };
    video.onseeked = () => {
      found.thumb = drawThumb(video);
      done();
    };
    video.src = url;
    // An iPhone loads no picture before a video has been asked to play.
    video.play().then(() => video.pause(), () => undefined);
  });
}

function drawThumb(video: HTMLVideoElement): string | null {
  if (!video.videoWidth || !video.videoHeight) return null;
  const scale = Math.min(1, THUMB_WIDTH / video.videoWidth);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const context = canvas.getContext("2d");
  if (!context) return null;
  try {
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", THUMB_QUALITY);
  } catch {
    return null;
  }
}
