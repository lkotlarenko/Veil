/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Drawing a signature or a stamp, and using one again.

import { t } from '../../kit/i18n.js';
import { inked, thinned } from './geometry.js';
import { createThings } from './things.js';

/** @typedef {import('./geometry.js').Item} Item @typedef {import('./geometry.js').Point} Point */

const BLACK = '1c1f1e';
const BLUE = '1f4fa3';
const WIDE = 600;
const HIGH = 220;

/** @param {import('../../../web/static/shell/host.js').Host} host @returns {Promise<Item | null>} */
export async function askSignature(host) {
  const { h, fill, button, svg } = host;
  /** @type {Item | null} */
  let chosen = null;
  /** @type {Point[][]} */
  let strokes = [];
  let ink = BLACK;
  let width = 5;
  let keep = true;
  const things = createThings(host);
  const paths = svg('svg', { viewBox: `0 0 ${WIDE} ${HIGH}`, 'aria-hidden': 'true' });
  const pad = h('div', { class: 'docs-pad', tabIndex: 0, role: 'img', 'aria-label': t('Draw here') }, paths);
  const draw = () => {
    paths.replaceChildren(...strokes.map(stroke => svg('path', { d: stroke.length > 1 ? `M${stroke.map(point => point.map(value => value.toFixed(1)).join(' ')).join('L')}` : `M${stroke[0]}l0.01 0`, fill: 'none', stroke: `#${ink}`, 'stroke-width': String(width), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })));
    back.disabled = go.disabled = !strokes.length;
  };
  const place = (/** @type {PointerEvent} */ event) => { const box = pad.getBoundingClientRect(); return /** @type {Point} */ ([(event.clientX - box.left) / box.width * WIDE, (event.clientY - box.top) / box.height * HIGH]); };
  pad.addEventListener('pointerdown', event => {
    if (event.button) return;
    event.preventDefault();
    /** @type {Point[]} */
    const stroke = [place(event)];
    strokes = [...strokes, stroke];
    pad.setPointerCapture(event.pointerId);
    const slide = (/** @type {PointerEvent} */ now) => { const all = now.getCoalescedEvents?.() || []; for (const one of all.length ? all : [now]) stroke.push(place(one)); draw(); };
    pad.addEventListener('pointermove', slide);
    pad.addEventListener('lostpointercapture', () => pad.removeEventListener('pointermove', slide), { once: true });
    draw();
  });
  const back = button({ label: t('Undo'), icon: 'undo-2', disabled: true, onClick: () => { strokes = strokes.slice(0, -1); draw(); if (!strokes.length) pad.focus(); } });
  const go = button({ label: t('Use it'), kind: 'primary', disabled: true, onClick: async () => {
    const item = inked(strokes.map(stroke => thinned(stroke, 1.5)), ink, width);
    if (!item) return;
    if (keep && !(await host.attempt(() => host.api('signatures/keep', { lines: item.lines, w: item.w, h: item.h, c: item.c, width: item.width })))) return;
    chosen = item;
    dialog.close();
  } });
  const known = h('div', { class: 'docs-signatures' });
  /** @param {(Item & { id: number })[]} list */
  const show = list => fill(known, list.map((item, at) => {
    const look = h('button', { type: 'button', class: 'docs-signature', 'aria-label': t`Use signature ${at + 1}`, on: { click: () => { const { id: _, ...rest } = item; chosen = { ...rest, k: 'ink', x: 0, y: 0 }; dialog.close(); } } }, things.draw({ ...item, k: 'ink' }));
    return h('div', { class: 'row' }, look, button({ label: t`Delete signature ${at + 1}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => {
      if (await host.ask({ title: t('Delete this signature?'), text: t('It stays on the pages where you put it.'), confirm: t('Delete') })) show((await host.api('signatures/remove', { id: item.id })).signatures);
    }) }));
  }));
  const dialog = host.openDialog({ title: t('Signature or stamp'), className: 'wide', content: [known,
    h('p', { class: 'soft' }, t('Draw with a finger, a pen, a mouse or the pointer of a gamepad.')), pad,
    h('div', { class: 'row' }, back, host.choiceField({ label: t('Ink'), value: ink, options: [[BLACK, t('Black')], [BLUE, t('Blue')]], onChange: value => { ink = value; draw(); } }),
      host.choiceField({ label: t('Pen'), value: String(width), options: [['3', t('Thin')], ['5', t('Normal')], ['9', t('Thick')]], onChange: value => { width = Number(value); draw(); } })),
    host.switchField({ label: t('Keep it for the next time'), help: t('Only you can see it.'), checked: keep, onChange: on => { keep = on; } }).element,
    h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  host.api('signatures').then(({ signatures }) => show(signatures)).catch(() => {}); // Without the old ones, somebody can still draw.
  await dialog.closed;
  return chosen;
}
