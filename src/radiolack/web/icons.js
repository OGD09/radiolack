// @ts-check
/**
 * The interface's icons that its modules build (AGENTS.md, Conventions,
 * Visual direction): a path on a 24-unit grid, stroked in the text's colour
 * by the `ico` class, as the menu's icons in index.html. No character stands
 * for an icon.
 */

const SVG_NS = 'http://www.w3.org/2000/svg';

/** A close button's cross, the menu's. */
const CLOSE = 'M6.5 6.5l11 11M17.5 6.5l-11 11';

/** A back button's chevron, the menu's. */
const BACK = 'M14.5 6l-6 6 6 6';

/** The arrows of a column sorted up or down, its heading's aria-sort saying which. */
const SORTED = { ascending: 'M12 19V5M6 11l6-6 6 6', descending: 'M12 5v14M6 13l6 6 6-6' };

/** An arrow to the left or to the right, towards what lies beyond the view's edge. */
const POINTING = { left: 'M19 12H5M11 6l-6 6 6 6', right: 'M5 12h14M13 6l6 6-6 6' };

/**
 * Each decoder's icon in Decode's menu, by its plugin's id (scoping.md,
 * 2026-12-19): what it receives, an aircraft, a position, a satellite, an
 * image, a thermometer, a ship, a pager, for NAVTEX a coast station's mast,
 * for Meteor-M a cloud, and, for the weather fax, a chart; a path
 * stroked and one filled.
 * @type {Record<string, {path: string, fill: string}>}
 */
const DECODERS = {
  adsb: { path: 'M12 2.8c.9 0 1.4.9 1.4 2v4.6l6.8 4.1v1.9l-6.8-2v4.1l2.2 1.7v1.5L12 20l-3.6.7v-1.5l2.2-1.7v-4.1l-6.8 2'
    + 'v-1.9l6.8-4.1V4.8c0-1.1.5-2 1.4-2z', fill: '' },
  aprs: { path: 'M12 21s-6-5.6-6-10.5a6 6 0 0 1 12 0C18 15.4 12 21 12 21z'
    + 'M14.2 10.5a2.2 2.2 0 1 1-4.4 0 2.2 2.2 0 1 1 4.4 0z', fill: '' },
  // The satellite of panels and body turned by 35 degrees.
  satellites: { path: 'M8.76 9.99l2.46-1.72a1 1 0 0 1 1.39.25l2.87 4.09a1 1 0 0 1-.24 1.4l-2.46 1.72a1 1 0 0 1-1.39-.25'
    + 'l-2.87-4.09a1 1 0 0 1 .24-1.4zM3.28 15.06l3.11-2.18a.6.6 0 0 1 .83.14l2.18 3.12a.6.6 0 0 1-.14.83l-3.12 2.18'
    + 'a.6.6 0 0 1-.83-.14l-2.18-3.12a.6.6 0 0 1 .15-.83zM14.74 7.03l3.12-2.18a.6.6 0 0 1 .83.14l2.18 3.12a.6.6 0 0 1'
    + '-.15.83l-3.11 2.18a.6.6 0 0 1-.83-.14l-2.18-3.12a.6.6 0 0 1 .14-.83zM8.31 14.58l1.64-1.15M14.05 10.57l1.64-1.15'
    + 'M4.83 13.97l2.87 4.09M16.3 5.94l2.87 4.09M9.99 9.13L8.56 7.09',
  fill: 'M8.96 5.94a1.2 1.2 0 1 1-2.4 0 1.2 1.2 0 1 1 2.4 0z' },
  sstv: { path: 'M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3.5 17.5l5-5.5 4.5 4.5 2.5-2.5'
    + ' 5 4.5M17.4 9.4a1.6 1.6 0 1 1-3.2 0 1.6 1.6 0 1 1 3.2 0z', fill: '' },
  ism: { path: 'M10 14.3V5a2 2 0 0 1 4 0v9.3a4 4 0 1 1-4 0zM12 15.5V8.5',
    fill: 'M13.7 17.6a1.7 1.7 0 1 1-3.4 0 1.7 1.7 0 1 1 3.4 0z' },
  ais: { path: 'M12 2.5c2.6 2.2 4 5 4 8.5v8.5a1.5 1.5 0 0 1-1.5 1.5h-5A1.5 1.5 0 0 1 8 19.5V11c0-3.5 1.4-6.3 4-8.5z'
    + 'M10.6 12h2.8a.6.6 0 0 1 .6.6v2.3a.6.6 0 0 1-.6.6h-2.8a.6.6 0 0 1-.6-.6v-2.3a.6.6 0 0 1 .6-.6z', fill: '' },
  pagers: { path: 'M5.5 6h13A2.5 2.5 0 0 1 21 8.5v7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 15.5v-7'
    + 'A2.5 2.5 0 0 1 5.5 6z'
    + 'M6.3 8.5h11.4a.8.8 0 0 1 .8.8v2.4a.8.8 0 0 1-.8.8H6.3a.8.8 0 0 1-.8-.8V9.3a.8.8 0 0 1 .8-.8zM7.5 10.5h6',
  fill: 'M8.9 15.3a.9.9 0 1 1-1.8 0 .9.9 0 1 1 1.8 0zM12.9 15.3a.9.9 0 1 1-1.8 0 .9.9 0 1 1 1.8 0zM16.9 15.3a.9.9 0 1 1'
    + '-1.8 0 .9.9 0 1 1 1.8 0z' },
  // A lattice mast and its waves.
  navtex: { path: 'M9 21L10.3 9.5h3.4L15 21M7 21h10M10 9.5V6.6L12 5l2 1.6v2.9M8.8 9.5h6.4M9.7 15h4.6M6.6 7.6L3.4 6.6'
    + 'M17.4 7.6l3.2-1', fill: '' },
  // A sheet and two lines of pressure across it.
  fax: { path: 'M5 3.5h14v17H5zM5 9.5c3.5-.5 4 3 7 3s3.5-3.5 7-3M5 14.5c3.5-.5 4 3 7 3s3.5-3.5 7-3', fill: '' },
  // A message, and an aircraft in it.
  acars: { path: 'M4 4h16v11.5H11L6.5 20v-4.5H4zM12 6.3v7M7.8 10.6l4.2-2 4.2 2M10.3 13.1l1.7-.9 1.7.9', fill: '' },
  meteor: { path: 'M7 18.5h10.5a4 4 0 0 0 .3-8A5.6 5.6 0 0 0 7.1 10.6 4 4 0 0 0 7 18.5z', fill: '' },
};

/** Decode's own icon, the menu's, for a decoder without one of its own. */
const DECODER = {
  path: 'M3 8.5c1.5-3.6 3-3.6 4.5 0s3 3.6 4.5 0 3-3.6 4.5 0 3 3.6 4.5 0M4.8 14.5h2.4a.8.8 0 0 1 .8.8v2.4a.8.8 0 0 1-.8.8'
    + 'H4.8a.8.8 0 0 1-.8-.8v-2.4a.8.8 0 0 1 .8-.8z'
    + 'M16.8 14.5h2.4a.8.8 0 0 1 .8.8v2.4a.8.8 0 0 1-.8.8h-2.4a.8.8 0 0 1-.8-.8'
    + 'v-2.4a.8.8 0 0 1 .8-.8z',
  fill: 'M10.8 14.5h2.4a.8.8 0 0 1 .8.8v2.4a.8.8 0 0 1-.8.8h-2.4a.8.8 0 0 1-.8-.8v-2.4a.8.8 0 0 1 .8-.8z',
};

/**
 * An icon of one path, and one filled, hidden from assistive technologies:
 * its button says what it does through its text or its label.
 * @param {string} path
 * @param {string} [fill]  drawn filled in the text's colour
 * @returns {SVGSVGElement}
 */
function icon(path, fill = '') {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const shape = document.createElementNS(SVG_NS, 'path');
  shape.setAttribute('d', path);
  svg.append(shape);
  if (fill) {
    const filled = document.createElementNS(SVG_NS, 'path');
    filled.setAttribute('class', 'fill');
    filled.setAttribute('d', fill);
    svg.append(filled);
  }
  return svg;
}

/**
 * A close button: the cross, its label saying what it closes.
 * @param {string} label
 * @param {string} [className]
 * @returns {HTMLButtonElement}
 */
export function closeButton(label, className = 'close') {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = className;
  button.setAttribute('aria-label', label);
  button.append(icon(CLOSE));
  return button;
}

/**
 * A back button: the chevron before its text, its label saying where it goes.
 * @param {string} text
 * @param {string} label
 * @param {string} className
 * @returns {HTMLButtonElement}
 */
export function backButton(text, label, className) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = `${className} has-ico`;
  button.setAttribute('aria-label', label);
  button.append(icon(BACK), text);
  return button;
}

/**
 * The arrow after a sorted column's heading.
 * @param {boolean} ascending
 * @returns {SVGSVGElement}
 */
export function sortArrow(ascending) {
  return icon(ascending ? SORTED.ascending : SORTED.descending);
}

/**
 * An arrow pointing to one side.
 * @param {'left' | 'right'} side
 * @returns {SVGSVGElement}
 */
export function sideArrow(side) {
  return icon(POINTING[side]);
}

/**
 * A decoder's icon, Decode's own for one without its own.
 * @param {string} id  the plugin's
 * @returns {SVGSVGElement}
 */
export function decoderIcon(id) {
  const one = Object.hasOwn(DECODERS, id) ? DECODERS[id] : DECODER;
  return icon(one.path, one.fill);
}
