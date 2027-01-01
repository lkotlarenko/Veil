/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Two pictures side by side. Both show the same part, however somebody zooms and moves one of them.

import { LOCALE, t } from '../../kit/i18n.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

/** @param {import('./parts.js').Host} host @param {GalleryItem[]} items two pictures */
export async function openCompare(host, items) {
  if (items.length !== 2) return;
  const { h, button, fill } = host;
  let together = true;
  let active = 0;
  /** One picture moves the other one, and that must not move the first one again. */
  let busy = false;

  const sides = items.map((item, index) => {
    const image = h('img', { class: 'private', alt: item.name, src: item.url, draggable: false });
    const area = h('div', { class: 'gallery-compare-area', tabIndex: 0, role: 'group', 'aria-label': t`Picture ${index + 1}: ${item.name}`, data: index ? {} : { first: '' }, on: { focus: () => { active = index; } } }, image);
    const facts = h('span', { class: 'soft small' }, host.sizeText(item.size));
    image.addEventListener('load', () => fill(facts, `${image.naturalWidth.toLocaleString(LOCALE)} × ${image.naturalHeight.toLocaleString(LOCALE)} · ${host.sizeText(item.size)}`));
    image.addEventListener('error', () => fill(facts, t('This file cannot be shown here.')));
    const zoom = host.createZoom({ area, target: () => image, placed: () => {
      if (!together || busy) return;
      busy = true;
      sides[1 - index]?.zoom.follow(zoom.where());
      busy = false;
    }, lifted: (event, { moved }) => { active = index; if (!moved && event.pointerType === 'mouse' && event.detail === 2) zoom.zoom(2); } });
    return { zoom, element: h('figure', { class: 'gallery-compare-side' }, area, h('figcaption', {}, h('span', { class: 'cut' }, item.name), facts)) };
  });
  /** @param {number} factor */
  const zoomBy = factor => sides[active].zoom.zoom(factor);
  const whole = () => { for (const { zoom } of sides) zoom.reset(); };
  const link = host.switchField({ label: t('Move both together'), checked: together, onChange: on => { together = on; if (on) sides[1 - active].zoom.follow(sides[active].zoom.where()); } });
  const pair = h('div', { class: 'gallery-compare' }, sides.map(({ element }) => element));
  const swap = () => { pair.append(/** @type {Element} */ (pair.firstElementChild)); };
  const dialog = host.openDialog({ title: t('Compare'), className: 'gallery-compare-dialog', content: [pair], foot: [
    link.element, button({ label: t('Zoom out'), icon: 'zoom-out', iconOnly: true, onClick: () => zoomBy(1 / 1.4) }), button({ label: t('Zoom in'), icon: 'zoom-in', iconOnly: true, onClick: () => zoomBy(1.4) }),
    button({ label: t('Show everything'), icon: 'maximize', iconOnly: true, onClick: whole }), button({ label: t('Swap'), icon: 'arrow-left-right', iconOnly: true, onClick: swap })] });
  host.onAction(dialog.element, ({ action, x, y }) => {
    const inside = document.activeElement?.classList.contains('gallery-compare-area');
    if (action === 'zoomIn' || action === 'zoomOut') { zoomBy(action === 'zoomIn' ? 1.25 : 0.8); return true; }
    if (action === 'pan') { sides[active].zoom.pan(x * -18, y * -18); return true; }
    if (action === 'confirm' && inside) { if (sides[active].zoom.scale() > 1) whole(); else zoomBy(2.5); return true; }
    return false;
  });
  /** @type {HTMLElement | null} */ (pair.querySelector('[data-first]'))?.focus();
  await dialog.closed;
}
