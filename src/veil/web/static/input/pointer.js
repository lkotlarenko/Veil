/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Does with the page what a mouse would do: move over it, click, drag and scroll. The browser gives events of this kind
// no effects of their own on sliders, text fields and lists, so those are done here.

import { currentScope } from '../kit/dialog.js';
import { t } from '../kit/i18n.js';
import { openFor, perform } from './actions.js';

/**
 * ``x`` and ``y`` are places in the window, or the way to scroll in pixels with ``at``.
 * @typedef {{ do: 'move' | 'press' | 'release' | 'context' | 'leave' | 'scroll', x: number, y: number, at?: [number, number] }} Gesture
 */

const ID = 86_345; // No real pointer of a browser has such a high number.
const FAR = 6; // Pixels until pressing becomes dragging.
const TWICE = 400;
const PRESSABLE = t('button, a[href], summary, label, input, select, textarea, [tabindex], [draggable="true"], [role="button"]');
/** Pages in a frame of their own get what happens above them. @type {Map<Element, (gesture: Gesture) => void>} */
export const frames = new Map();

/** @type {Element | null} */
let captured = null;
let prepared = false;
/** Pages ask the browser to send them everything from a pointer until it is released. It does not know this one. */
function prepare() {
  if (prepared) return;
  prepared = true;
  const { setPointerCapture: set, releasePointerCapture: release, hasPointerCapture: has } = Element.prototype;
  Element.prototype.setPointerCapture = function capture(id) { if (id === ID) captured = this; else set.call(this, id); };
  Element.prototype.releasePointerCapture = function free(id) { if (id !== ID) release.call(this, id); else if (captured === this) captured = null; };
  Element.prototype.hasPointerCapture = function holds(id) { return id === ID ? captured === this : has.call(this, id); };
}

let x = 0;
let y = 0;
/** @type {Element | null} */
let over = null;
/** @type {{ target: Element, x: number, y: number, slider: HTMLInputElement | null, before: string, source: HTMLElement | null, drag: DataTransfer | null, moved: boolean } | null} */
let down = null;
let last = { time: 0, target: /** @type {Element | null} */ (null) };

/** @param {Element} target @param {string} type @param {MouseEventInit} [more] @returns {boolean} whether the usual thing should happen */
function fire(target, type, more = {}) {
  /** @type {PointerEventInit} */
  const init = { bubbles: true, cancelable: true, composed: true, view: window, clientX: x, clientY: y, screenX: x, screenY: y, button: 0, buttons: down ? 1 : 0, ...more };
  if (!type.startsWith('pointer')) return target.dispatchEvent(new MouseEvent(type, init));
  const pointer = { ...init, pointerId: ID, pointerType: 'mouse', isPrimary: true, width: 1, height: 1, pressure: down ? 0.5 : 0 };
  return target.dispatchEvent(new PointerEvent(type, type === 'pointermove' ? { ...pointer, coalescedEvents: [new PointerEvent(type, pointer)] } : pointer));
}
/** @param {string} type @param {Element} target @param {DataTransfer} dataTransfer */
const fireDrag = (type, target, dataTransfer) => target.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, composed: true, view: window, clientX: x, clientY: y, dataTransfer }));

/** Tell the page that the pointer went from one element to another. @param {Element | null} next */
function cross(next) {
  if (next === over) return;
  const before = over;
  over = next;
  if (before?.isConnected) {
    for (const kind of ['pointer', 'mouse']) {
      fire(before, `${kind}out`, { relatedTarget: next });
      for (let item = /** @type {Element | null} */ (before); item && !item.contains(next); item = item.parentElement) fire(item, `${kind}leave`, { bubbles: false, cancelable: false, relatedTarget: next });
    }
    frames.get(before)?.({ do: 'leave', x: 0, y: 0 });
  }
  if (next) {
    /** @type {Element[]} */
    const entered = [];
    for (let item = /** @type {Element | null} */ (next); item && !item.contains(before); item = item.parentElement) entered.unshift(item);
    for (const kind of ['pointer', 'mouse']) {
      fire(next, `${kind}over`, { relatedTarget: before });
      for (const item of entered) fire(item, `${kind}enter`, { bubbles: false, cancelable: false, relatedTarget: before });
    }
  }
}

/** Put a slider where the pointer is. @param {HTMLInputElement} slider */
function slide(slider) {
  const box = slider.getBoundingClientRect();
  const upright = box.height > box.width;
  const part = Math.min(1, Math.max(0, upright ? (box.bottom - y) / box.height : (x - box.left) / box.width));
  const [low, high] = [Number(slider.min || 0), Number(slider.max || 100)];
  const before = slider.value;
  slider.value = String(low + (getComputedStyle(slider).direction === 'rtl' ? 1 - part : part) * (high - low));
  if (slider.value !== before) slider.dispatchEvent(new Event('input', { bubbles: true }));
}

/** What lies below a point. @param {number} left @param {number} top */
const below = (left, top) => document.elementFromPoint(left, top);
/** Whether something happens if somebody presses there. @param {number} left @param {number} top */
export function isPressableAt(left, top) {
  const element = below(left, top)?.closest(PRESSABLE);
  return !!element && !frames.has(element) && !element.closest(':disabled') && element.getAttribute('tabindex') !== '-1';
}
/** Send something into a page in a frame. @param {Element | null} frame @param {Gesture} gesture */
function pass(frame, gesture) {
  const send = frame && frames.get(frame);
  if (!frame || !send) return false;
  const box = frame.getBoundingClientRect();
  send({ ...gesture, x: gesture.do === 'scroll' ? gesture.x : gesture.x - box.left, y: gesture.do === 'scroll' ? gesture.y : gesture.y - box.top, ...(gesture.at ? { at: [gesture.at[0] - box.left, gesture.at[1] - box.top] } : {}) });
  return true;
}

function move() {
  const next = below(x, y);
  // What is held keeps the pointer, also a page in a frame.
  if (!captured && !(down && frames.has(down.target))) cross(next);
  const target = captured || next;
  if (!target || pass(down ? down.target : target, { do: 'move', x, y })) return;
  fire(target, 'pointermove');
  fire(target, 'mousemove');
  if (!down) return;
  if (!down.moved && Math.hypot(x - down.x, y - down.y) > FAR) {
    down.moved = true;
    if (down.source && !captured) {
      const drag = new DataTransfer();
      if (fireDrag('dragstart', down.target, drag)) down.drag = drag;
    }
  }
  if (down.slider) slide(down.slider);
  if (down.drag && next) fireDrag('dragover', next, down.drag);
}

function press() {
  const target = below(x, y);
  if (!target || down) return;
  prepare();
  const slider = target.closest('input[type="range"]:not(:disabled)');
  down = { target, x, y, slider: slider instanceof HTMLInputElement ? slider : null, before: slider instanceof HTMLInputElement ? slider.value : '', source: /** @type {HTMLElement | null} */ (target.closest('[draggable="true"]')), drag: null, moved: false };
  if (frames.has(target)) { if (target instanceof HTMLElement) target.focus({ preventScroll: true }); pass(target, { do: 'press', x, y }); return; }
  const usual = [fire(target, 'pointerdown'), fire(target, 'mousedown')].every(Boolean);
  const field = /** @type {HTMLElement | null} */ (target.closest('button, a[href], summary, input, select, textarea, [tabindex]'));
  if (usual && field && currentScope().contains(field) && !field.closest(':disabled')) field.focus({ preventScroll: true });
  if (down.slider) slide(down.slider);
}

function release() {
  if (!down) return;
  const { target, slider, before, drag } = down;
  const holder = captured;
  const next = below(x, y);
  const end = holder || next || target;
  if (pass(target, { do: 'release', x, y })) { down = null; return; }
  down = null;
  fire(end, 'pointerup');
  fire(end, 'mouseup');
  if (holder) { captured = null; fire(holder, 'lostpointercapture', { bubbles: true, cancelable: false }); }
  if (slider) { if (slider.value !== before) slider.dispatchEvent(new Event('change', { bubbles: true })); return; }
  if (drag) {
    if (next) fireDrag('drop', next, drag);
    fireDrag('dragend', target, drag);
    return;
  }
  if (!target.isConnected) return;
  let place = /** @type {Element | null} */ (holder || target);
  while (place && !place.contains(end)) place = place.parentElement;
  if (!place || place.closest(':disabled')) return;
  const time = performance.now();
  const twice = last.target === place && time - last.time < TWICE;
  last = { time: twice ? 0 : time, target: place };
  if (fire(place, 'click', { detail: twice ? 2 : 1, buttons: 0 })) openFor(place);
  if (twice) fire(place, 'dblclick', { detail: 2 });
}

/** What a right click does, or else what the button for more does. */
function context() {
  const target = below(x, y);
  if (!target || down || pass(target, { do: 'context', x, y })) return;
  if (!fire(target, 'contextmenu', { button: 2 })) return;
  const field = /** @type {HTMLElement | null} */ (target.closest('button, a[href], summary, input, select, textarea, [tabindex]'));
  if (field && currentScope().contains(field)) { field.focus({ preventScroll: true }); perform('extra'); }
}

/** Scroll what lies below the pointer, or the next larger part that can. @param {number} left @param {number} top @param {[number, number]} at */
function scroll(left, top, at) {
  const target = below(...at);
  if (pass(target, { do: 'scroll', x: left, y: top, at })) return;
  const can = (/** @type {Element} */ item, /** @type {'x' | 'y'} */ way) => ['auto', 'scroll'].includes(getComputedStyle(item)[way === 'x' ? 'overflowX' : 'overflowY']) && (way === 'x' ? item.scrollWidth > item.clientWidth + 1 : item.scrollHeight > item.clientHeight + 1);
  for (const [way, by] of /** @type {const} */ ([['x', left], ['y', top]])) {
    if (!by) continue;
    let item = target;
    while (item && !can(item, way)) item = item.parentElement;
    const place = item || (currentScope() === document.body ? document.scrollingElement : null);
    place?.scrollBy({ [way === 'x' ? 'left' : 'top']: by, behavior: 'instant' });
  }
}

/** @param {Gesture} gesture */
export function gesture({ do: kind, x: left, y: top, at }) {
  if (kind === 'scroll') { scroll(left, top, at || [x, y]); return; }
  if (kind !== 'leave') { x = left; y = top; }
  if (kind === 'move') move(); else if (kind === 'press') press(); else if (kind === 'release') release(); else if (kind === 'context') context(); else leave();
}

/** The pointer is gone. Whatever it held ends without a click. */
function leave() {
  if (down) {
    const { target, drag, slider } = down;
    if (pass(target, { do: 'leave', x, y })) { down = null; cross(null); return; }
    const holder = captured;
    down = null;
    fire(holder || target, 'pointercancel', { cancelable: false });
    if (holder) { captured = null; fire(holder, 'lostpointercapture', { cancelable: false }); }
    if (drag) fireDrag('dragend', target, drag);
    if (slider) slider.dispatchEvent(new Event('change', { bubbles: true }));
  }
  cross(null);
}
