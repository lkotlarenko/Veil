/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Zooms and moves a picture inside an area, with fingers, mouse, keys and gamepad.

const MAX_ZOOM = 8;
/** A finger that moved less than this was a tap. */
const TAP = 10;

/**
 * ``placed`` is called whenever the picture was moved or zoomed, ``changed`` only after zooming.
 * ``lifted`` is called when the last finger leaves, with the way it went.
 * With ``exact``, the picture can be larger than the area even without zoom, and then it can be moved, too.
 * @typedef {{ dx: number, dy: number, time: number, moved: boolean }} Gesture
 * @param {{ area: HTMLElement, exact?: boolean, target: () => HTMLElement | null, changed?: () => void, placed?: () => void, lifted?: (event: PointerEvent, gesture: Gesture) => void }} options
 */
export function createZoom({ area, target, exact = false, changed = () => {}, placed = () => {}, lifted = () => {} }) {
  const view = { scale: 1, x: 0, y: 0 };
  /** How many quarters of a turn the picture was turned to the right. */
  let quarters = 0;
  let enabled = true;

  /** How far the picture can go to each side. */
  const limits = () => {
    const element = exact ? target() : null;
    const beyond = (/** @type {number} */ size, /** @type {number} */ room) => Math.max(0, (view.scale * size - room) / 2);
    const size = [element?.offsetWidth || area.clientWidth, element?.offsetHeight || area.clientHeight];
    if (element && quarters % 2) size.reverse();
    return [beyond(size[0], area.clientWidth), beyond(size[1], area.clientHeight)];
  };
  /** Whether there is more of the picture than the area shows. */
  const movable = () => limits().some(limit => limit > 1);
  const place = () => {
    const [limitX, limitY] = limits();
    view.x = Math.max(-limitX, Math.min(limitX, view.x));
    view.y = Math.max(-limitY, Math.min(limitY, view.y));
    const element = target();
    if (element) element.style.transform = view.scale === 1 && !view.x && !view.y && !quarters ? '' : `translate(${view.x}px, ${view.y}px) scale(${view.scale})${quarters ? ` rotate(${quarters * 90}deg)` : ''}`;
    placed();
  };
  /** Zoom around a point. 0 goes back to the whole picture. @param {number} factor @param {number} [clientX] @param {number} [clientY] */
  const zoom = (factor, clientX, clientY) => {
    if (!enabled) return;
    const box = area.getBoundingClientRect();
    const x = clientX === undefined ? 0 : clientX - box.left - box.width / 2;
    const y = clientY === undefined ? 0 : clientY - box.top - box.height / 2;
    const scale = Math.max(1, Math.min(MAX_ZOOM, view.scale * factor));
    const real = scale / view.scale;
    view.x = x - (x - view.x) * real;
    view.y = y - (y - view.y) * real;
    view.scale = scale < 1.02 ? 1 : scale;
    place();
    changed();
  };
  /** @param {number} x @param {number} y */
  const pan = (x, y) => { view.x += x; view.y += y; place(); };
  const reset = () => { Object.assign(view, { scale: 1, x: 0, y: 0 }); place(); };

  /** @type {Map<number, { x: number, y: number }>} */
  const fingers = new Map();
  let start = { x: 0, y: 0, time: 0 };
  let moved = false;
  const spread = () => {
    const [a, b] = [...fingers.values()];
    return { distance: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  };
  area.addEventListener('pointerdown', event => {
    if (event.button || !enabled) return;
    area.setPointerCapture(event.pointerId);
    fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (fingers.size === 1) { start = { x: event.clientX, y: event.clientY, time: event.timeStamp }; moved = false; }
  });
  area.addEventListener('pointermove', event => {
    const finger = fingers.get(event.pointerId);
    if (!finger) return;
    const before = fingers.size === 2 ? spread() : null;
    const dx = event.clientX - finger.x;
    const dy = event.clientY - finger.y;
    fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > TAP) moved = true;
    if (before) {
      const now = spread();
      moved = true;
      view.x += now.x - before.x;
      view.y += now.y - before.y;
      zoom(now.distance / Math.max(1, before.distance), now.x, now.y);
    } else if (movable()) pan(dx, dy);
  });
  /** @param {PointerEvent} event */
  const lift = event => {
    if (!fingers.delete(event.pointerId) || fingers.size || event.type === 'pointercancel') return;
    lifted(event, { dx: event.clientX - start.x, dy: event.clientY - start.y, time: event.timeStamp - start.time, moved });
  };
  area.addEventListener('pointerup', lift);
  area.addEventListener('pointercancel', lift);
  area.addEventListener('wheel', event => { if (!enabled) return; event.preventDefault(); zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX, event.clientY); }, { passive: false });

  /** @param {boolean} on */
  const enable = on => { enabled = on; if (!on) { fingers.clear(); reset(); } };

  /** Put the picture where another one is. The place counts in parts of the area. @param {{ scale: number, x: number, y: number }} other */
  const follow = other => { Object.assign(view, { scale: other.scale, x: other.x * area.clientWidth, y: other.y * area.clientHeight }); place(); };
  const where = () => ({ scale: view.scale, x: view.x / (area.clientWidth || 1), y: view.y / (area.clientHeight || 1) });
  /** Turn the picture. Only what the screen shows changes. @param {number} next */
  const turn = next => { quarters = ((next % 4) + 4) % 4; place(); };

  return { zoom, pan, reset, place, enable, movable, follow, where, turn, quarters: () => quarters, scale: () => view.scale };
}
