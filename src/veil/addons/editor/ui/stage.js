/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The large picture: preview, zoom, before and after, and the frame for cropping.

import { PLAIN } from './edits.js';
import { createFrame } from './frame.js';

/**
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Frame} Frame
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ ref: string, name: string, recipe: Recipe, format: string }} Shown
 */

const EDGES = [800, 1600, 2400];
const KEPT = 6;
const SLOW = 250;

/**
 * @param {Host} host
 * @param {{ cropped: (frame: Frame) => void }} options
 */
export function createStage(host, { cropped }) {
  const { h, icon } = host;
  const canvas = h('canvas', { class: 'private', hidden: true, width: 1, height: 1 });
  const badge = h('p', { class: 'ed-badge', hidden: true }, 'Before');
  const status = h('div', { class: 'ed-status', role: 'status' });
  const picture = h('div', { class: 'ed-picture' }, canvas);
  const element = h('div', { class: 'ed-stage', tabIndex: 0, role: 'group', 'aria-label': 'Preview' }, picture, badge, status);
  let tapped = 0;
  const zoom = host.createZoom({ area: element, target: () => picture, changed: () => refresh(), lifted: (event, { moved }) => {
    if (moved || event.timeStamp - tapped > 300) { tapped = moved ? 0 : event.timeStamp; return; }
    tapped = 0;
    if (zoom.scale() > 1) zoom.zoom(0); else zoom.zoom(2.5, event.clientX, event.clientY);
  } });
  /** @type {Shown | null} */
  let shown = null;
  let before = false;
  let cropping = false;

  // --- Pictures ---

  /** The newest pictures, so that switching between before and after is instant. @type {Map<string, ImageBitmap>} */
  const kept = new Map();
  let drawn = '';
  let wanted = '';
  let asking = false;

  const question = () => {
    if (!shown) return null;
    const { ref, recipe, format } = shown;
    // The size changes nothing that can be seen here.
    const seen = before ? PLAIN : { ...recipe, size: PLAIN.size, ...(cropping ? { crop: null, ratio: null } : {}) };
    const need = Math.max(element.clientWidth, element.clientHeight) * devicePixelRatio * Math.min(zoom.scale(), 3);
    return { file: ref, recipe: seen, edge: EDGES.find(edge => edge >= need) || EDGES[EDGES.length - 1], format };
  };

  /** @param {string} key @param {ImageBitmap} bitmap */
  const paint = (key, bitmap) => {
    drawn = key;
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0);
    canvas.hidden = false;
    host.fill(status);
    showFrame();
  };

  const load = async () => {
    asking = true;
    while (wanted && wanted !== drawn) {
      const key = wanted;
      const slow = setTimeout(() => host.fill(status, icon('loader-circle', 'spinner')), SLOW);
      try {
        const bitmap = await host.picture('preview', JSON.parse(key));
        kept.set(key, bitmap);
        for (const [old, item] of kept) { if (kept.size <= KEPT) break; item.close(); kept.delete(old); }
        // A picture on the way is better than none, unless it belongs to another file.
        if (key === wanted || JSON.parse(key).file === JSON.parse(wanted).file) paint(key, bitmap);
      } catch (error) {
        if (key !== wanted) continue;
        canvas.hidden = true;
        drawn = '';
        host.fill(status, icon('triangle-exclamation-point'), h('p', {}, host.explain(error)));
        break;
      } finally { clearTimeout(slow); }
    }
    asking = false;
  };

  const refresh = () => {
    const next = question();
    if (!next || !element.clientWidth) return;
    wanted = JSON.stringify(next);
    if (wanted === drawn) return;
    const ready = kept.get(wanted);
    if (ready) paint(wanted, ready);
    else if (!asking) void load();
  };

  const frame = createFrame(host, { cropped, aspect: () => canvas.width / canvas.height });
  picture.append(frame.element);
  const showFrame = () => {
    if (!shown || !cropping) return;
    const scale = Math.min(picture.clientWidth / canvas.width, picture.clientHeight / canvas.height);
    frame.place(canvas.width * scale, canvas.height * scale);
    frame.show(shown.recipe);
  };

  new ResizeObserver(() => { showFrame(); refresh(); }).observe(element);

  return {
    element, zoom,
    /** @param {Shown} next */
    show: next => {
      if (next.ref !== shown?.ref) { zoom.reset(); canvas.hidden = true; drawn = ''; frame.release(); }
      shown = next;
      canvas.setAttribute('aria-label', next.name);
      refresh();
      showFrame();
    },
    /** Show the original, or the result again. @param {boolean} on */
    compare: on => { before = on; badge.hidden = !on; frame.element.hidden = on || !cropping; refresh(); showFrame(); },
    /** @param {boolean} on */
    crop: on => { if (on === cropping) return; cropping = on; frame.element.hidden = before || !on; zoom.enable(!on); frame.release(); refresh(); showFrame(); },
  };
}
