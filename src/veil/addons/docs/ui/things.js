/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Draws what lies on a page: texts, pictures, drawings, marks and shapes. One point is one pixel here; the page around it is scaled.

import { curve } from './geometry.js';

/** @typedef {import('./geometry.js').Item} Item */

const FACES = /** @type {Record<string, string>} */ ({ sans: 'var(--font)', serif: 'var(--font-serif)', mono: 'var(--font-mono)' });

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createThings(host) {
  const { h, svg } = host;
  /** @param {string} name @param {Record<string, string | number>} attributes */
  const shape = (name, attributes) => svg(name, Object.fromEntries(Object.entries(attributes).map(([key, value]) => [key, String(value)])));
  /** @param {Item} item @param {Element[]} parts */
  const drawing = ({ w, h: high }, parts) => { const box = shape('svg', { viewBox: `0 0 ${w} ${high}`, preserveAspectRatio: 'none', 'aria-hidden': 'true' }); box.append(...parts); return box; };

  /** @param {Item} item @returns {Element} */
  const draw = item => {
    const { w, h: high, c = '000000', width = 0 } = item;
    if (item.k === 'text') {
      const element = h('div', { class: 'docs-words-on', dir: 'auto' }, item.text || ' ');
      Object.assign(element.style, { fontSize: `${item.size}px`, fontFamily: FACES[item.face || 'sans'], fontWeight: item.b ? '700' : '400', fontStyle: item.i ? 'italic' : 'normal', color: `#${c}`, textAlign: item.al || 'start', background: item.fill ? `#${item.fill}` : '' });
      return element;
    }
    if (item.k === 'image') return h('img', { src: host.url(`picture/${item.src}`), alt: '', draggable: false });
    if (item.k === 'ink') return drawing(item, (item.lines || []).map(line => shape('path', { d: curve(line, w, high), fill: 'none', stroke: `#${c}`, 'stroke-width': width, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })));
    if (item.k === 'mark') return drawing(item, [shape('rect', { width: w, height: high, fill: `#${c}` })]);
    const line = { stroke: width ? `#${c}` : 'none', 'stroke-width': width, fill: item.fill ? `#${item.fill}` : 'none' };
    if (item.f === 'rect') return drawing(item, [shape('rect', { width: w, height: high, ...line })]);
    if (item.f === 'oval') return drawing(item, [shape('ellipse', { cx: w / 2, cy: high / 2, rx: w / 2, ry: high / 2, ...line })]);
    const head = Math.max(6, width * 4);
    const arrow = item.f === 'arrow';
    return drawing(item, [shape('path', { d: `M0 ${high / 2}H${Math.max(0, w - (arrow ? width * 2 : 0))}`, ...line, 'stroke-linecap': arrow ? 'butt' : 'round' }), ...(arrow ? [shape('path', { d: `M${w} ${high / 2}l${-head} ${head * 0.45}v${-head * 0.9}z`, fill: `#${c}` })] : [])]);
  };
  /** Put an element where its thing is. @param {HTMLElement} element @param {Item} item */
  const lay = (element, { x, y, w, h: high, r = 0, k }) => {
    Object.assign(element.style, { left: `${x}px`, top: `${y}px`, width: `${w}px`, transform: r ? `rotate(${r}deg)` : '' });
    element.style[k === 'text' ? 'minHeight' : 'height'] = `${high}px`;
  };
  return { draw, lay };
}
