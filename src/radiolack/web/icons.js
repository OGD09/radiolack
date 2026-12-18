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
 * An icon of one path, hidden from assistive technologies: its button says
 * what it does through its text or its label.
 * @param {string} path
 * @returns {SVGSVGElement}
 */
function icon(path) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const shape = document.createElementNS(SVG_NS, 'path');
  shape.setAttribute('d', path);
  svg.append(shape);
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
