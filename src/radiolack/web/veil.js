/*
 * The readout's backdrop (scoping.md, 2026-12-07): behind the frequency, the
 * line under it and the S-meter, the spectrum darkened and blurred within a
 * soft silhouette that follows each line, so that the signals passing behind
 * them do not get in the way. Where its shapes lie, from the boxes that the
 * readout's lines draw; main.js draws them.
 */

/** @typedef {{ x: number, y: number, w: number, h: number }} Box */

/** Margins around each line, CSS px: across, then along. */
export const VEIL_PAD_X = 14;
export const VEIL_PAD_Y = 4;
/** The shapes' corner radius, CSS px. */
export const VEIL_RADIUS = 10;
/** The blur, CSS px: of the shapes' edges and of the spectrum behind them. */
export const VEIL_BLUR = 8;
/** How dark the backdrop is at its densest: the owner's choice, 0.65 times 1.1. */
export const VEIL_DARKNESS = 0.715;
/** How far the blurred spectrum reaches past a shape, CSS px: its edge fades in over twice this, as a blurred edge does. */
export const VEIL_FEATHER = 2 * VEIL_BLUR;
/** Boxes whose middles lie this close, CSS px, make one line. */
const SAME_LINE_PX = 6;

/**
 * The readout's lines from the boxes that its content draws, top to bottom:
 * the boxes whose middles lie within 6 px of a line's first box join it, as
 * wide and as tall as they reach. Empty boxes, those of hidden elements,
 * count for nothing.
 * @param {Box[]} boxes
 * @returns {Box[]}
 */
export function veilLines(boxes) {
  /** @type {{ mid: number, x0: number, y0: number, x1: number, y1: number }[]} */
  const lines = [];
  const drawn = boxes.filter((b) => b.w > 0 && b.h > 0 && [b.x, b.y, b.w, b.h].every(Number.isFinite));
  for (const b of [...drawn].sort((p, q) => p.y + p.h / 2 - (q.y + q.h / 2))) {
    const mid = b.y + b.h / 2;
    const line = lines.find((l) => Math.abs(l.mid - mid) <= SAME_LINE_PX);
    if (line) {
      line.x0 = Math.min(line.x0, b.x); line.y0 = Math.min(line.y0, b.y);
      line.x1 = Math.max(line.x1, b.x + b.w); line.y1 = Math.max(line.y1, b.y + b.h);
    } else {
      lines.push({ mid, x0: b.x, y0: b.y, x1: b.x + b.w, y1: b.y + b.h });
    }
  }
  return lines.map((l) => ({ x: l.x0, y: l.y0, w: l.x1 - l.x0, h: l.y1 - l.y0 }));
}

/**
 * Each line's shape: the line with its margins, in whole px.
 * @param {Box[]} lines
 * @returns {Box[]}
 */
export function veilShapes(lines) {
  return lines.map((l) => {
    const x0 = Math.floor(l.x - VEIL_PAD_X), y0 = Math.floor(l.y - VEIL_PAD_Y);
    const x1 = Math.ceil(l.x + l.w + VEIL_PAD_X), y1 = Math.ceil(l.y + l.h + VEIL_PAD_Y);
    return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  });
}

/**
 * The box that holds every shape and its blurred edge, which the dark layer
 * takes, so that its blur stays the size of the readout; null without shapes.
 * @param {Box[]} shapes
 * @returns {Box | null}
 */
export function veilBounds(shapes) {
  if (!shapes.length) return null;
  const reach = 3 * VEIL_BLUR;      // a blur fades out within three times its deviation
  const x0 = Math.min(...shapes.map((s) => s.x)) - reach, y0 = Math.min(...shapes.map((s) => s.y)) - reach;
  const x1 = Math.max(...shapes.map((s) => s.x + s.w)) + reach, y1 = Math.max(...shapes.map((s) => s.y + s.h)) + reach;
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/**
 * A key that changes when the shapes do, so that the page is written only then.
 * @param {Box[]} shapes
 * @returns {string}
 */
export function veilKey(shapes) {
  return shapes.map((s) => `${s.x},${s.y},${s.w},${s.h}`).join(' ');
}
