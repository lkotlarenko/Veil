/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The picture of a sound: how loud it is over time, what of it is used, where a part begins and ends,
// and where the player is. It can be made longer to see more, and then it scrolls.

import { t } from '../../kit/i18n.js';
import { clamp, timeText } from './cuts.js';
import { levelOf } from './sound-look.js';

/**
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./sound-look.js').Wave} Wave
 */

const CLOSER = 2;
/** Seconds that are seen at least. */
const SMALLEST = 1;
const LARGEST = 4000;
/** A bar and the gap after it, in points of the screen. */
const BAR = 3;

/**
 * ``seek`` shows a time of the sound, ``trim`` moves the beginning or the end of the chosen part.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ seek: (at: number) => void, trim: (side: 'from' | 'to', at: number) => void, stepOf: (repeated: boolean) => number }} options
 */
export function createWave(host, { seek, trim, stepOf }) {
  const { h, button } = host;
  /** @type {{ wave: Wave | undefined, seconds: number, parts: Part[], part: Part | undefined, position: number }} */
  let now = { wave: undefined, seconds: 1, parts: [], part: undefined, position: 0 };
  let zoom = 1;

  const canvas = h('canvas', { class: 'private', width: 1, height: 1, 'aria-hidden': 'true' });
  /** @param {string} label @param {string} className */
  const slider = (label, className) => h('div', { class: className, role: 'slider', tabIndex: 0, 'aria-label': label, 'aria-valuemin': 0 });
  const handles = { from: slider(t('Beginning of this part'), 'ed-handle from'), to: slider(t('End of this part'), 'ed-handle to') };
  const head = slider(t('Position in the sound'), 'ed-head-mark');
  const track = h('div', { class: 'ed-track' }, handles.from, handles.to, head);
  const scroller = h('div', { class: 'ed-wave-scroll', tabIndex: -1 }, h('div', { class: 'ed-wave-long' }, track));
  const status = h('div', { class: 'ed-status', role: 'status' });
  const element = h('div', { class: 'ed-wave', role: 'group', 'aria-label': t('Sound') }, canvas, scroller, status);
  const closer = button({ label: t('Show less, but larger'), icon: 'zoom-in', iconOnly: true, onClick: () => zoomTo(zoom * CLOSER) });
  const wider = button({ label: t('Show more'), icon: 'zoom-out', iconOnly: true, onClick: () => zoomTo(zoom / CLOSER) });

  // --- Drawing ---

  let waiting = 0;
  const later = () => { if (!waiting) waiting = requestAnimationFrame(() => { waiting = 0; draw(); }); };
  const draw = () => {
    const [width, height] = [element.clientWidth, scroller.clientHeight];
    const context = canvas.getContext('2d');
    if (!context || !width || !height) return;
    const scale = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) { canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale); }
    canvas.style.height = `${height}px`;
    context.setTransform(scale, 0, 0, scale, 0, 0);
    context.clearRect(0, 0, width, height);
    const { wave, seconds, parts, part } = now;
    if (!wave) return;
    const style = getComputedStyle(element);
    const [chosen, used] = ['--accent', '--text-soft'].map(name => style.getPropertyValue(name).trim());
    const long = track.clientWidth;
    const begin = track.getBoundingClientRect().left - element.getBoundingClientRect().left;
    const each = (BAR / long) * seconds;
    // Bars belong to places of the sound, so they stay the same while it scrolls.
    const first = Math.max(0, Math.floor(-begin / BAR));
    const last = Math.min(Math.ceil(long / BAR), first + Math.ceil(width / BAR) + 1);
    // The parts of this sound in the order of their time, so that going through them is quick.
    const kept = parts.map(({ from, to }) => [from, to]).sort((a, b) => a[0] - b[0]);
    let next = 0;
    let reach = -1;
    for (let bar = first; bar < last; bar += 1) {
      const at = bar * each;
      const [low, high] = [Math.floor(at / wave.step), Math.max(Math.floor(at / wave.step) + 1, Math.floor((at + each) / wave.step))];
      let point = 0;
      for (let index = low; index < high && index < wave.points.length; index += 1) if (wave.points[index] > point) point = wave.points[index];
      while (next < kept.length && kept[next][0] <= at + each / 2) { reach = Math.max(reach, kept[next][1]); next += 1; }
      const middle = at + each / 2;
      const mine = part && middle >= part.from && middle < part.to;
      context.fillStyle = mine ? chosen : used;
      context.globalAlpha = mine || middle < reach ? 1 : 0.35; // What was cut out stays visible, but steps back.
      const tall = Math.max(2, (point ? 10 ** (levelOf(point) / 32) : 0) * (height - 8));
      context.fillRect(begin + bar * BAR, (height - tall) / 2, BAR - 1, tall);
    }
  };

  // --- Where everything is ---

  /** @param {HTMLElement} item @param {number} at */
  const place = (item, at) => {
    item.style.left = `${(clamp(at, 0, now.seconds) / now.seconds) * 100}%`;
    item.setAttribute('aria-valuemax', now.seconds.toFixed(1));
    item.setAttribute('aria-valuenow', at.toFixed(1));
    item.setAttribute('aria-valuetext', t`${timeText(at)} of ${timeText(now.seconds)}`);
  };
  /** Scroll as little as needed to see a time. @param {number} at @param {boolean} [middle] */
  const reveal = (at, middle = false) => {
    if (zoom === 1) return;
    const x = (at / now.seconds) * track.clientWidth;
    const room = scroller.clientWidth;
    const edge = room / 8;
    if (middle || x < scroller.scrollLeft + edge || x > scroller.scrollLeft + room - edge) scroller.scrollLeft = x - (middle || x > scroller.scrollLeft ? room / 2 : room - 2 * edge);
  };
  const most = () => clamp(now.seconds / SMALLEST, 1, LARGEST);
  const showZoom = () => {
    /** @type {HTMLElement} */ (track.parentElement).style.width = `${zoom * 100}%`;
    wider.disabled = zoom <= 1;
    closer.disabled = zoom >= most();
  };
  /** Change the size. The place at ``x`` stays where it is. @param {number} next @param {number} [x] */
  const zoomTo = (next, x) => {
    const value = clamp(next, 1, most());
    if (value === zoom) return;
    const left = scroller.getBoundingClientRect().left;
    const at = x === undefined ? now.position : timeAt(x);
    zoom = value;
    showZoom();
    if (x === undefined) reveal(at, true); else scroller.scrollLeft += track.getBoundingClientRect().left + (at / now.seconds) * track.clientWidth - left - (x - left);
    // A button that cannot be used any more must not keep the focus.
    if (document.activeElement === wider && wider.disabled) host.focusElement(closer); else if (document.activeElement === closer && closer.disabled) host.focusElement(wider);
    draw();
  };
  /** @param {number} x on the screen */
  const timeAt = x => { const box = track.getBoundingClientRect(); return clamp(((x - box.left) / box.width) * now.seconds, 0, now.seconds); };

  scroller.addEventListener('scroll', later, { passive: true });
  new ResizeObserver(later).observe(element);
  // Other colours are needed as soon as the design changes.
  const design = new MutationObserver(later);
  design.observe(document.documentElement, { attributes: true });
  host.signal.addEventListener('abort', () => design.disconnect(), { once: true });
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', later, { signal: host.signal });
  scroller.addEventListener('wheel', event => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    zoomTo(zoom * 1.0015 ** -event.deltaY, event.clientX);
  }, { passive: false });

  // --- Fingers and mouse: a handle moves its end, everything else moves the position. Two fingers zoom. ---

  /** @type {Map<number, number>} */
  const fingers = new Map();
  const apart = () => { const [a, b] = [...fingers.values()]; return Math.max(20, Math.abs(a - b)); };
  /** @type {((event: PointerEvent) => void) | null} */
  let go = null;
  let pinch = { apart: 1, zoom: 1 };
  track.addEventListener('pointerdown', event => {
    if (event.button || !now.part) return;
    event.preventDefault();
    fingers.set(event.pointerId, event.clientX);
    track.setPointerCapture(event.pointerId);
    if (fingers.size === 2) { go = null; pinch = { apart: apart(), zoom }; return; }
    if (fingers.size > 2) return;
    const side = event.target === handles.from ? 'from' : event.target === handles.to ? 'to' : null;
    const off = side ? now.part[side] - timeAt(event.clientX) : 0;
    go = event_ => { const at = timeAt(event_.clientX) + off; if (side) trim(side, at); else seek(at); };
    (side ? handles[side] : head).focus({ preventScroll: true });
    if (!side) go(event);
  });
  track.addEventListener('pointermove', event => {
    if (!fingers.has(event.pointerId)) return;
    fingers.set(event.pointerId, event.clientX);
    if (fingers.size === 2) { const [a, b] = [...fingers.values()]; zoomTo((pinch.zoom * apart()) / pinch.apart, (a + b) / 2); } else go?.(event);
  });
  track.addEventListener('lostpointercapture', event => { fingers.delete(event.pointerId); if (!fingers.size) go = null; });

  // --- Keys and gamepad ---

  for (const [item, change] of /** @type {[HTMLElement, (step: number) => void][]} */ ([
    [handles.from, step => { if (now.part) trim('from', now.part.from + step); }],
    [handles.to, step => { if (now.part) trim('to', now.part.to + step); }],
    [head, step => seek(now.position + step)],
  ])) {
    host.onAction(item, ({ action, repeated }) => {
      // Left and right move the handle, so a press goes on to the next one.
      if (action === 'confirm') { const all = /** @type {HTMLElement[]} */ ([handles.from, handles.to, head]); host.focusElement(all[(all.indexOf(item) + 1) % all.length]); return true; }
      if (action !== 'left' && action !== 'right') return false;
      change(stepOf(repeated) * (action === 'left' ? -1 : 1));
      return true;
    });
  }
  host.showPrompts(track, [[['south'], t('Next handle')], [['east'], t('Back')], [['l1', 'r1'], t('Next cut')], [['l2', 'r2'], t('Go back or forward')], [['west'], t('Before')], [['north'], t('Undo')]]);

  return {
    element, closer, wider, status,
    /** Show a sound. ``parts`` are those of this file only. @param {typeof now} next */
    update: next => {
      const other = next.seconds !== now.seconds;
      now = next;
      if (other) { zoom = 1; }
      showZoom();
      if (!now.part) return;
      place(handles.from, now.part.from);
      place(handles.to, now.part.to);
      place(head, now.position);
      reveal(now.position);
      later();
    },
    /** Only the position has changed. @param {number} at */
    move: at => { now.position = at; place(head, at); reveal(at); },
  };
}
