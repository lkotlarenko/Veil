/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Moving the four corners of the paper: with a finger, a mouse, the arrow keys or a gamepad.

import { t } from '../../kit/i18n.js';
import { convex } from './find.js';

/** @typedef {import('./find.js').Corners} Corners */
/** @typedef {import('./find.js').Point} Point */

const NAMES = [t('Top left corner'), t('Top right corner'), t('Bottom right corner'), t('Bottom left corner')];
const STEP = 0.004;
const LOUPE = 3; // How much larger the loupe shows the photo.

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ changed: (corners: Corners) => void }} options
 */
export function createCorners(host, { changed }) {
  const { h, svg } = host;
  /** @type {Corners} */
  let corners = [[0, 0], [1, 0], [1, 1], [0, 1]];
  let held = -1;
  const image = h('img', { alt: t('The photo'), class: 'private', draggable: false });
  const line = svg('polygon', {});
  const drawing = svg('svg', { viewBox: '0 0 100 100', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  drawing.append(line);
  const loupe = h('div', { class: 'scan-loupe', 'aria-hidden': 'true', hidden: true });
  const points = NAMES.map(name => h('button', { type: 'button', class: 'scan-corner', 'aria-label': name, 'aria-pressed': 'false' }));
  const stage = h('div', { class: 'scan-stage', role: 'group', 'aria-label': t('Corners of the paper') }, image, drawing, points, loupe);

  const draw = () => {
    line.setAttribute('points', corners.map(([x, y]) => `${x * 100},${y * 100}`).join(' '));
    points.forEach((point, at) => { [point.style.left, point.style.top] = corners[at].map(part => `${part * 100}%`); });
  };
  /** Show what is under the finger, on the other side of the photo. @param {number} at */
  const look = at => {
    loupe.hidden = at < 0;
    if (at < 0) return;
    const [x, y] = corners[at];
    const { clientWidth, clientHeight } = image;
    loupe.classList.toggle('right', x < 0.5);
    loupe.style.backgroundImage = `url("${CSS.escape(image.src).replace(/\\(?=[:/?=&.\-])/g, '')}")`;
    loupe.style.backgroundSize = `${clientWidth * LOUPE}px ${clientHeight * LOUPE}px`;
    loupe.style.backgroundPosition = `${loupe.clientWidth / 2 - x * clientWidth * LOUPE}px ${loupe.clientHeight / 2 - y * clientHeight * LOUPE}px`;
  };
  /** @param {number} at @param {Point} place @returns {boolean} whether the corner may be there */
  const move = (at, place) => {
    const next = /** @type {Corners} */ (corners.map((corner, index) => (index === at ? place.map(part => Math.min(1, Math.max(0, part))) : corner)));
    if (!convex(next)) return false;
    corners = next;
    draw();
    look(at);
    return true;
  };
  /** @param {number} at */
  const hold = at => { held = at; look(at); points.forEach((point, index) => point.setAttribute('aria-pressed', String(index === at))); };

  points.forEach((point, at) => {
    point.addEventListener('pointerdown', event => {
      if (event.button) return;
      point.setPointerCapture(event.pointerId);
      const from = corners;
      const start = { x: event.clientX, y: event.clientY };
      look(at);
      const slide = (/** @type {PointerEvent} */ now) => move(at, [from[at][0] + (now.clientX - start.x) / image.clientWidth, from[at][1] + (now.clientY - start.y) / image.clientHeight]);
      point.addEventListener('pointermove', slide);
      point.addEventListener('lostpointercapture', () => { point.removeEventListener('pointermove', slide); look(-1); if (corners !== from) changed(corners); }, { once: true });
    });
    // A press of a key or a gamepad button takes the corner, another one lets it go.
    point.addEventListener('click', event => { if (!event.detail) hold(held === at ? -1 : at); });
    point.addEventListener('blur', () => { if (held === at) hold(-1); });
  });
  host.onAction(stage, ({ action, repeated }) => {
    if (held < 0) return false;
    const step = repeated ? STEP * 3 : STEP;
    const way = /** @type {Record<string, Point>} */ ({ left: [-step, 0], right: [step, 0], up: [0, -step], down: [0, step] })[action];
    if (way) { if (move(held, [corners[held][0] + way[0], corners[held][1] + way[1]])) changed(corners); return true; }
    if (action !== 'back') return false;
    hold(-1);
    return true;
  });
  host.showPrompts(stage, [[['south'], t('Pick up or drop')], [['east'], t('Back')]]);
  return {
    element: stage,
    /** @param {string} address */
    photo: address => { image.src = address; },
    /** @param {Corners} next */
    set: next => { corners = next; draw(); },
  };
}
