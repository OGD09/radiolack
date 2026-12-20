// @ts-check
/*
 * The screens' palette (scoping.md, 2026-12-18): the colours and the font with which the canvases and the WebGL views
 * draw, the spectrum, the waterfall, the band plan strip, the overview bar, the maps, the sky plot, the timeline and
 * SSTV's tuning indicator. The screens keep this palette of their own whatever the chrome around them wears. Drawing
 * code reads no CSS, so the colours that style.css's tokens give the page too, and its font, are repeated here:
 * tests/test_style.py checks that they agree.
 */

export const SCREEN = Object.freeze({
  background: '#0a0c0f',  // style.css's --screen
  outside: '#060709',     // the spectrum beyond the span
  dark: '#030405',        // the spectrum far from the span
  text: '#d7dde5',        // --screen-text
  muted: '#8b95a3',       // the places on the maps, the sky plot's and the timeline's lesser words
  label: '#e6ebf0',       // --screen-label: the band plan strip's and the overview bar's words
  trace: '#d6dee8',       // the spectrum's trace
  blue: '#59a7ff',        // --vfo: the VFO, and the antenna and the selection on the maps
  green: '#3ccf9a',       // the peaks' markers, the time now on the timeline, SSTV's sync
  amber: '#f2b33d',       // the peak hold
  cream: '#efe7d4',       // --accent: the timeline's passes scheduled (the schedule, plugins.md, Scheduling)
  red: '#ee8279',         // --rec: the stroke over the timeline's passes skipped
  white: '#ffffff',       // --white: at an opacity, a faint highlight: the spectrum's grid, SSTV's tuning indicator
  black: '#000000',       // --black: the waterfall where it holds no line yet
});

/**
 * The waterfall's palettes, which Display chooses among: each from the weakest
 * level to the strongest.
 */
export const WATERFALL = Object.freeze({
  classic: ['#000000', '#00007a', '#0050ff', '#00d0ff', '#40ff80', '#ffff00', '#ff7000', '#ff0000'],
  viridis: ['#440154', '#414487', '#2a788e', '#22a884', '#7ad151', '#fde725'],
  amber: ['#000000', '#2a1200', '#7a3600', '#d97b00', '#ffc04d', '#fff4d6'],
  ice: ['#000000', '#06142e', '#12407a', '#2a86c8', '#7fd3f5', '#f2fbff'],
  gray: ['#000000', '#ffffff'],
});

/** --font: local fonts alone, none from the network. */
export const FONT_FAMILY = '"Nimbus Sans", "Liberation Sans", Helvetica, Arial, sans-serif';

/**
 * A canvas's font, the page's, at a size in pixels.
 * @param {number} px
 * @returns {string}
 */
export function font(px) {
  return `${px}px ${FONT_FAMILY}`;
}

/**
 * A colour's red, green and blue, 0 to 255.
 * @param {string} hex '#rrggbb'
 * @returns {[number, number, number]}
 */
export function channels(hex) {
  const value = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!value) throw new Error(`not a colour: ${hex}`);
  const number = Number.parseInt(value[1], 16);
  return [(number >> 16) & 0xff, (number >> 8) & 0xff, number & 0xff];
}

/**
 * A colour at an opacity, as a canvas takes it.
 * @param {string} hex
 * @param {number} alpha 0 to 1
 * @returns {string}
 */
export function rgba(hex, alpha) {
  return `rgba(${channels(hex).join(', ')}, ${alpha})`;
}

/**
 * A colour as a GLSL vec3 expression, for a shader's source, between brackets so that it stands anywhere in one.
 * @param {string} hex
 * @returns {string}
 */
export function vec3(hex) {
  return `(vec3(${channels(hex).map((each) => `${each}.0`).join(', ')}) / 255.0)`;
}

/**
 * A colour's components from 0 to 1 and an opacity, for a shader's vec4 uniform.
 * @param {string} hex
 * @param {number} alpha
 * @returns {[number, number, number, number]}
 */
export function unitRgba(hex, alpha) {
  const [red, green, blue] = channels(hex);
  return [red / 255, green / 255, blue / 255, alpha];
}

/** The halo under the screens' words and marks, so that what lies under them never hides them. */
export const HALO = rgba(SCREEN.background, 0.85);
