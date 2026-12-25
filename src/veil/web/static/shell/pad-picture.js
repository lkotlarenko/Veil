/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A drawing of a gamepad that shows what is pressed.

import { NAMES, PLACES } from '../input/pad.js';
import { h, svg } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/** Where the middle of each button is, and its size. @type {Record<string, [number, number, number, number]>} */
const SPOTS = {
  l2: [76, 14, 50, 20], r2: [244, 14, 50, 20], l1: [76, 38, 60, 20], r1: [244, 38, 60, 20],
  select: [132, 76, 26, 20], start: [188, 76, 26, 20], home: [160, 106, 24, 24],
  north: [244, 72, 26, 26], south: [244, 124, 26, 26], west: [217, 98, 26, 26], east: [271, 98, 26, 26],
  up: [76, 76, 20, 22], down: [76, 120, 20, 22], left: [54, 98, 22, 20], right: [98, 98, 22, 20],
};
const STICKS = /** @type {const} */ ([['l3', 118, 158], ['r3', 202, 158]]);
const REACH = 12;
const RADIUS = 24;

export function padPicture() {
  const picture = svg('svg', { viewBox: '0 0 320 226', class: 'pad-picture', role: 'img', 'aria-label': t('A drawing of a gamepad. What you press lights up.') });
  picture.append(svg('path', { class: 'pad-body', d: 'M84 54h152c34 0 54 18 62 52l12 66c5 28-6 44-24 44-15 0-24-9-34-26l-8-12H76l-8 12c-10 17-19 26-34 26-18 0-29-16-24-44l12-66c8-34 28-52 62-52z' }));
  /** @type {Map<string, SVGElement>} */
  const shapes = new Map();
  /** @type {Map<string, SVGElement>} */
  const texts = new Map();
  for (const [name, [x, y, wide, high]] of Object.entries(SPOTS)) {
    const shape = svg('rect', { x: `${x - wide / 2}`, y: `${y - high / 2}`, width: `${wide}`, height: `${high}`, rx: `${Math.min(wide, high) / 2}`, class: 'pad-part' });
    const text = svg('text', { x: `${x}`, y: `${y}`, class: 'pad-text' });
    shapes.set(name, shape);
    texts.set(name, text);
    picture.append(shape, text);
  }
  const sticks = STICKS.map(([name, x, y]) => {
    const zone = svg('circle', { cx: `${x}`, cy: `${y}`, class: 'pad-zone' });
    const knob = svg('circle', { cx: `${x}`, cy: `${y}`, r: '14', class: 'pad-part' });
    picture.append(svg('circle', { cx: `${x}`, cy: `${y}`, r: `${RADIUS}`, class: 'pad-ring' }), knob, zone);
    shapes.set(name, knob);
    return { x, y, zone, knob };
  });
  let shown = '';
  return {
    element: h('div', { class: 'pad-frame' }, picture),
    /** @param {keyof typeof NAMES} family */
    name: family => texts.forEach((text, name) => { const label = NAMES[family][name] || ''; text.textContent = label.length > 3 ? '' : label; }),
    /** @param {Gamepad | null} pad @param {number} zone in percent */
    show: (pad, zone) => {
      const down = PLACES.map((_, index) => { const item = pad?.buttons[index]; return item ? (item.pressed ? 1 : Math.round(item.value * 10) / 10) : 0; });
      const axes = [0, 1, 2, 3].map(index => Math.round((pad?.axes[index] || 0) * 50) / 50);
      const now = [!!pad, down, axes, zone].join();
      if (now === shown) return; // Drawing costs more than looking.
      shown = now;
      picture.classList.toggle('off', !pad);
      PLACES.forEach((name, index) => shapes.get(name)?.classList.toggle('on', down[index] > 0.2));
      sticks.forEach(({ x, y, zone: ring, knob }, index) => {
        const [left, top] = [axes[index * 2], axes[index * 2 + 1]];
        knob.setAttribute('cx', `${x + left * REACH}`);
        knob.setAttribute('cy', `${y + top * REACH}`);
        ring.setAttribute('r', `${REACH * zone / 100}`);
        ring.classList.toggle('on', Math.hypot(left, top) > zone / 100);
      });
    },
  };
}
