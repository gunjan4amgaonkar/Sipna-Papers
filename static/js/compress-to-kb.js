/**
 * compress-to-kb — shrink an image in the browser until it fits a KB limit.
 *
 * Zero dependencies. Uses createImageBitmap + canvas (OffscreenCanvas when
 * available) and the browser's own JPEG/WebP encoder. Nothing is uploaded.
 *
 * MIT License, (c) 2026 teasoup90
 */

/** Bytes per KB. Most upload forms mean 1000; some mean 1024. */
export const KB_DECIMAL = 1000;
export const KB_BINARY = 1024;

const DEFAULTS = {
  maxKB: 100,
  minKB: 0,
  type: 'image/jpeg',
  unit: KB_DECIMAL,
  minQuality: 0.3,
  maxQuality: 0.95,
  qualitySteps: 7,
  maxScaleRounds: 6,
  minSide: 64,
  maxUpscale: 2,
  background: '#ffffff',
};

/** Convert a KB number to bytes. `unit` is 1000 (default) or 1024. */
export function kbToBytes(kb, unit = KB_DECIMAL) {
  assertUnit(unit);
  if (!Number.isFinite(kb) || kb < 0) throw new RangeError('kb must be a non-negative number');
  return Math.floor(kb * unit);
}

/**
 * Convert between B, KB, MB and GB.
 * convertSize(2, 'MB', 'KB')        -> 2000   (decimal, 1 MB = 1000 KB)
 * convertSize(2, 'MB', 'KB', 1024)  -> 2048   (binary, 1 MiB = 1024 KiB)
 */
export function convertSize(value, from, to, base = KB_DECIMAL) {
  assertUnit(base);
  const pow = { B: 0, KB: 1, MB: 2, GB: 3 };
  const f = pow[String(from).toUpperCase()];
  const t = pow[String(to).toUpperCase()];
  if (f === undefined || t === undefined) throw new RangeError('units must be B, KB, MB or GB');
  if (!Number.isFinite(value)) throw new RangeError('value must be a number');
  return value * Math.pow(base, f - t);
}

/** Human-readable size, e.g. formatBytes(51234) -> "51.2 KB". */
export function formatBytes(bytes, unit = KB_DECIMAL, digits = 1) {
  assertUnit(unit);
  if (!Number.isFinite(bytes) || bytes < 0) return '';
  if (bytes < unit) return `${bytes} B`;
  const names = ['KB', 'MB', 'GB'];
  let v = bytes / unit;
  let i = 0;
  while (v >= unit && i < names.length - 1) { v /= unit; i++; }
  return `${v.toFixed(digits)} ${names[i]}`;
}

function assertUnit(unit) {
  if (unit !== KB_DECIMAL && unit !== KB_BINARY) throw new RangeError('unit must be 1000 or 1024');
}

/**
 * Core search, independent of the DOM so it can be unit-tested.
 *
 * `encode(width, height, quality)` must return a Promise<Blob-like> with a
 * numeric `size`. The search:
 *   1. binary-searches quality in [minQuality, maxQuality] for the largest
 *      quality whose output is <= maxBytes, at full size;
 *   2. if even minQuality is too big, scales the image down (by the square
 *      root of the size ratio, with a margin) and repeats, keeping the short
 *      side >= minSide;
 *   3. if minBytes is set and the result is too small, raises quality first,
 *      then scales up (at most maxUpscale x the original).
 * Returns { blob, width, height, quality, bytes, hit, attempts }.
 */
export async function searchTarget(encode, width, height, options = {}) {
  const o = { ...DEFAULTS, ...options };
  const maxBytes = o.maxBytes;
  const minBytes = o.minBytes || 0;
  if (!(maxBytes > 0)) throw new RangeError('maxBytes must be > 0');
  if (minBytes > maxBytes) throw new RangeError('minimum must not be larger than maximum');

  let attempts = 0;
  const enc = async (w, h, q) => {
    attempts++;
    const blob = await encode(w, h, q);
    return { blob, width: w, height: h, quality: q, bytes: blob.size };
  };

  // Largest quality <= maxBytes at a given size (null if minQuality is too big).
  const bestUnder = async (w, h) => {
    let lo = o.minQuality;
    let hi = o.maxQuality;
    const top = await enc(w, h, hi);
    if (top.bytes <= maxBytes) return top;
    const bottom = await enc(w, h, lo);
    if (bottom.bytes > maxBytes) return { tooBig: bottom };
    let best = bottom;
    for (let i = 0; i < o.qualitySteps; i++) {
      const mid = (lo + hi) / 2;
      const r = await enc(w, h, mid);
      if (r.bytes <= maxBytes) { best = r; lo = mid; } else { hi = mid; }
    }
    return best;
  };

  let w = width;
  let h = height;
  let result = await bestUnder(w, h);
  let rounds = 0;
  while (result.tooBig && rounds < o.maxScaleRounds) {
    const ratio = Math.sqrt(maxBytes / result.tooBig.bytes) * 0.95;
    const shortSide = Math.min(w, h);
    let scale = Math.min(0.9, ratio);
    if (shortSide * scale < o.minSide) scale = o.minSide / shortSide;
    if (scale >= 1) break; // cannot shrink further
    w = Math.max(1, Math.round(w * scale));
    h = Math.max(1, Math.round(h * scale));
    result = await bestUnder(w, h);
    rounds++;
  }
  if (result.tooBig) {
    return { ...result.tooBig, hit: false, reason: 'too-big', attempts };
  }

  if (minBytes > 0 && result.bytes < minBytes) {
    // Quality is already the largest that fits; try growing the pixel size.
    let up = result;
    const limitW = Math.round(width * o.maxUpscale);
    for (let i = 0; i < o.maxScaleRounds && up.bytes < minBytes && w < limitW; i++) {
      const grow = Math.min(Math.sqrt(minBytes / Math.max(up.bytes, 1)) * 1.05, limitW / w);
      if (grow <= 1.001) break;
      const nw = Math.round(w * grow);
      const nh = Math.round(h * grow);
      const r = await bestUnderAt(nw, nh);
      if (!r) break;
      up = r; w = nw; h = nh;
    }
    result = up;
    async function bestUnderAt(nw, nh) {
      const r = await bestUnder(nw, nh);
      return r.tooBig ? null : r;
    }
  }

  const hit = result.bytes <= maxBytes && result.bytes >= minBytes;
  return { ...result, hit, reason: hit ? 'ok' : 'too-small', attempts };
}

/**
 * Compress a File/Blob image so it fits maxKB (and optionally >= minKB).
 *
 *   const out = await compressToKB(file, { maxKB: 50, minKB: 20 });
 *   out.blob, out.bytes, out.width, out.height, out.quality, out.hit
 *
 * Options: maxKB, minKB, type ('image/jpeg' | 'image/webp'), unit (1000|1024),
 * background (fill colour for transparent pixels when encoding JPEG).
 */
export async function compressToKB(file, options = {}) {
  const o = { ...DEFAULTS, ...options };
  const maxBytes = kbToBytes(o.maxKB, o.unit);
  const minBytes = o.minKB ? kbToBytes(o.minKB, o.unit) : 0;
  if (o.type !== 'image/jpeg' && o.type !== 'image/webp') {
    throw new RangeError('type must be image/jpeg or image/webp');
  }

  // If the file already fits, keep it untouched (same format only).
  if (file.type === o.type && file.size <= maxBytes && file.size >= minBytes) {
    const bmp0 = await createImageBitmap(file);
    const res = { blob: file, width: bmp0.width, height: bmp0.height, quality: null,
      bytes: file.size, hit: true, reason: 'already-fits', attempts: 0 };
    bmp0.close?.();
    return res;
  }

  const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
  try {
    const encode = (w, h, q) => encodeBitmap(bitmap, w, h, q, o.type, o.background);
    const r = await searchTarget(encode, bitmap.width, bitmap.height, { ...o, maxBytes, minBytes });
    return r;
  } finally {
    bitmap.close?.();
  }
}

function encodeBitmap(bitmap, w, h, quality, type, background) {
  if (typeof OffscreenCanvas !== 'undefined') {
    const c = new OffscreenCanvas(w, h);
    draw(c.getContext('2d'));
    return c.convertToBlob({ type, quality });
  }
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'));
  return new Promise((resolve, reject) => {
    c.toBlob((b) => (b ? resolve(b) : reject(new Error('encoding failed'))), type, quality);
  });

  function draw(ctx) {
    if (type === 'image/jpeg') { ctx.fillStyle = background; ctx.fillRect(0, 0, w, h); }
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(bitmap, 0, 0, w, h);
  }
}
