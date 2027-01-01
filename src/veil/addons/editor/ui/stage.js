/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The large picture: preview, zoom, before and after, the frame for cropping, and what lies on top of it.

import { t } from '../../kit/i18n.js';
import { PLAIN } from './edits.js';
import { createFrame } from './frame.js';
import { createShown } from './shown.js';

/**
 * ``frame`` is only given for a moving picture. ``Cover`` lies exactly on the whole picture, for example the places to hide.
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Frame} Frame
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ ref: string, name: string, recipe: Recipe, format: string, frame?: number }} Shown
 * @typedef {{ layer: HTMLElement, place: (width: number, height: number, scale: number) => void, release: () => void }} Cover
 */

const EDGES = [800, 1600, 2400];
const KEPT = 6;
const KEPT_BEFORE = 2;

/**
 * @param {Host} host
 * @param {{ cropped: (frame: Frame) => void, path?: string }} options
 */
export function createStage(host, { cropped, path }) {
  const { h, icon } = host;
  const canvas = h('canvas', { class: 'private', hidden: true, width: 1, height: 1 });
  const original = h('canvas', { class: 'private unseen', hidden: true, width: 1, height: 1, 'aria-hidden': 'true' });
  const badge = h('p', { class: 'ed-badge', hidden: true }, t('Before'));
  const status = h('div', { class: 'ed-status', role: 'status' });
  const picture = h('div', { class: 'ed-picture' }, canvas, h('div', { class: 'ed-original' }, original));
  const element = h('div', { class: 'ed-stage', tabIndex: 0, role: 'group', 'aria-label': t('Preview') }, picture, badge, status);
  let tapped = 0;
  const zoom = host.createZoom({ area: element, target: () => picture, changed: () => refresh(), placed: () => { split.draw(); showFrame(); }, lifted: (event, { moved }) => {
    if (moved || event.timeStamp - tapped > 300) { tapped = moved ? 0 : event.timeStamp; return; }
    tapped = 0;
    if (zoom.scale() > 1) zoom.zoom(0); else zoom.zoom(2.5, event.clientX, event.clientY);
  } });
  const split = host.createSplit({ area: element, picture: original });
  element.append(split.element);
  /** @type {Shown | null} */
  let shown = null;
  let before = false;
  let splitting = false;
  /** Shown whole: to crop it, or to choose places in it. @type {'' | 'crop' | 'cover' | 'notes'} */
  let mode = '';
  /** What lies on top of it, by the mode in which it is used. @type {Map<string, Cover>} */
  const covers = new Map();

  const result = createShown(host, {
    canvas, most: KEPT, path, painted: () => { host.fill(status); showFrame(); split.draw(); },
    slow: () => host.fill(status, icon('loader-circle', 'spinner')),
    failed: error => host.fill(status, icon('triangle-exclamation-point'), h('p', {}, host.explain(error))),
  });
  // If this one fails, the result has told the reason already.
  const start = createShown(host, { canvas: original, most: KEPT_BEFORE, painted: () => split.draw() });

  const refresh = () => {
    if (!shown || !element.clientWidth) return;
    const { ref, recipe, format } = shown;
    const { turn, mirror, angle, crop, ratio } = recipe;
    // The size changes nothing that can be seen here.
    const seen = before ? PLAIN : { ...recipe, size: PLAIN.size, ...(mode ? { crop: null, ratio: null } : {}), ...(mode === 'cover' || mode === 'notes' ? { angle: 0 } : {}) };
    const need = Math.max(element.clientWidth, element.clientHeight) * devicePixelRatio * Math.min(zoom.scale(), 3);
    const edge = EDGES.find(size => size >= need) || EDGES[EDGES.length - 1];
    result.ask({ file: ref, recipe: seen, edge, format, ...(shown.frame !== undefined && { first: shown.frame }) });
    // The same part of the picture as in the result, so that both lie exactly on each other.
    if (showsSplit()) start.ask({ file: ref, recipe: { ...PLAIN, turn, mirror, angle, crop, ratio }, edge, format });
  };
  const showsSplit = () => splitting && !before && !mode;

  const frame = createFrame(host, { cropped, aspect: () => canvas.width / canvas.height });
  picture.append(frame.element);
  const showFrame = () => {
    if (!shown || !mode || !picture.clientWidth) return;
    const scale = Math.min(picture.clientWidth / canvas.width, picture.clientHeight / canvas.height);
    const [width, height] = [canvas.width * scale, canvas.height * scale];
    const cover = covers.get(mode);
    if (cover) { cover.place(width, height, zoom.scale()); return; }
    frame.place(width, height);
    frame.show(shown.recipe);
  };
  const release = () => { frame.release(); for (const cover of covers.values()) cover.release(); };
  const arrange = () => {
    badge.hidden = !before;
    frame.element.hidden = before || mode !== 'crop';
    for (const [name, { layer }] of covers) layer.hidden = before || mode !== name;
    split.show(showsSplit());
    refresh();
    showFrame();
  };

  new ResizeObserver(() => { showFrame(); refresh(); split.draw(); }).observe(element);

  return {
    element, zoom,
    /** Show another canvas in the same place, for example while a picture moves. @param {HTMLCanvasElement | null} next */
    instead: next => { canvas.classList.toggle('unseen', !!next); if (next) picture.append(next); else picture.querySelector(':scope > .ed-moving')?.remove(); },
    /** Put something on top of the whole picture. @param {'cover' | 'notes'} name @param {Cover} next */
    cover: (name, next) => { covers.set(name, next); picture.append(next.layer); },
    /** @param {Shown} next */
    show: next => {
      if (next.ref !== shown?.ref) { zoom.reset(); result.clear(); start.clear(); release(); }
      shown = next;
      canvas.setAttribute('aria-label', next.name);
      refresh();
      showFrame();
    },
    /** Show the original, or the result again. @param {boolean} on */
    compare: on => { before = on; arrange(); },
    /** Show both, with a line between them. @param {boolean} on */
    split: on => { splitting = on; arrange(); if (on && showsSplit()) split.line.focus({ preventScroll: true }); },
    /** @param {typeof mode} next */
    whole: next => {
      if (next === mode) return;
      mode = next;
      zoom.enable(next !== 'crop');
      release();
      arrange();
    },
    /** What can be seen of the whole picture now. @returns {Frame} */
    visible: () => {
      const [inner, outer] = [(covers.get(mode)?.layer || picture).getBoundingClientRect(), element.getBoundingClientRect()];
      if (!inner.width || !inner.height) return [0, 0, 1, 1];
      const [left, top] = [Math.max(0, (outer.left - inner.left) / inner.width), Math.max(0, (outer.top - inner.top) / inner.height)];
      return [left, top, Math.min(1, (outer.right - inner.left) / inner.width) - left, Math.min(1, (outer.bottom - inner.top) / inner.height) - top];
    },
  };
}
