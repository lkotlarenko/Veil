/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How one file looks in the grid: as a wide card with its name, or as a square.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { filmOf } from './films.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */
/** @typedef {import('./parts.js').Host} Host */

/** The quiet line below the name of a card. @param {Host} host @param {GalleryItem} item */
const aboutItem = (host, { modified, size, web, place }) => [new Date(modified * 1000).toLocaleDateString(LOCALE, { day: 'numeric', month: 'short', year: 'numeric' }), web ? place : host.sizeText(size)].filter(Boolean).join(' · ');

/** @param {Host} host @param {GalleryItem} item @param {{ moving?: string, chosen?: boolean, choosing: boolean }} now @returns {import('../../../web/static/kit/grid.js').Tile} */
export const tileOf = (host, item, { moving, chosen, choosing }) => ({
  name: item.name, thumb: item.thumb, kind: item.kind, mark: item.motion || '', markLabel: t('moving picture'), moving, film: filmOf(host, item), about: aboutItem(host, item),
  length: item.seconds ? host.clockText(item.seconds) : '', saved: item.saved, selected: chosen,
  note: !choosing && item.stars ? `${item.stars} ★` : '', noteLabel: item.stars ? many(item.stars, '{n} star', '{n} stars') : '',
});

/** The button that changes between cards and squares. The choice is a setting, so it is the same on every device. @param {Host} host @param {import('../../../web/static/kit/grid.js').Grid} grid */
export function createShape(host, grid) {
  const { h, fill, icon } = host;
  const isWide = () => host.addon.values.cards !== 'Squares';
  const button = h('button', { type: 'button', class: 'button gallery-slim', on: { click: () => { void host.attempt(async () => { await host.saveSettings({ cards: isWide() ? 'Squares' : 'Wide cards' }); draw(); }); } } });
  const draw = () => {
    const wide = isWide();
    const label = wide ? t('Show squares') : t('Show wide cards');
    button.title = label;
    button.setAttribute('aria-label', label);
    fill(button, icon(wide ? 'layout-grid' : 'gallery-vertical'), h('span', {}, wide ? t('Squares') : t('Wide cards')));
    grid.setShape(wide ? { ratio: 9 / 16, titled: true, wide, gap: 16 } : { ratio: 1, titled: false, wide });
  };
  draw();
  return { button, draw };
}
