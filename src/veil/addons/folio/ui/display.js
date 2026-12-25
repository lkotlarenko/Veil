/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the pages look. The direction belongs to the work, everything else to this device.

import { t } from '../../kit/i18n.js';

/**
 * @param {import('./parts.js').Host} host @param {import('./paged.js').Look} look
 * @param {{ mode: string, strip: boolean, changed: (pictures: boolean) => void, choose: (mode: string) => Promise<void> }} options
 */
export function displayPanel(host, look, { mode, strip, changed, choose }) {
  const { h } = host;
  const zoom = host.sliderField({ label: t('Width of the pages'), min: 20, max: 300, step: 5, value: look.zoom, usual: 100, text: value => `${value} %`, changed: value => { look.zoom = value; changed(false); } });
  zoom.element.hidden = look.fit !== 'custom';
  const pages = h('div', { class: 'stack fill', hidden: strip },
    host.choiceField({ label: t('Pages side by side'), options: [['auto', t('Automatic')], ['one', t('One')], ['two', t('Two')]], value: look.spread, onChange: value => { look.spread = value; changed(true); } }),
    host.switchField({ label: t('The first page stands alone'), help: t('Turn this off or on if two pages that belong together are not side by side.'), checked: look.alone, onChange: on => { look.alone = on; changed(true); } }).element);
  return [
    host.choiceField({ label: t('Reading direction'), options: [['', t('Automatic')], ['rtl', t('Right to left')], ['ltr', t('Left to right')], ['strip', t('Downwards')]], value: mode, onChange: value => { void choose(value).then(() => { pages.hidden = document.querySelector('.fo-stage')?.getAttribute('data-mode') === 'strip'; }); } }),
    h('p', { class: 'soft small' }, t('Veil remembers the direction for this work, on all devices.')),
    pages,
    host.choiceField({ label: t('Size'), options: [['page', strip ? t('Comfortable') : t('Whole page')], ['width', t('Full width')], ...(strip ? [] : [/** @type {[string, string]} */ (['height', t('Full height')])]), ['original', t('Original')], ['custom', t('Own')]], value: look.fit, onChange: value => { look.fit = value; zoom.element.hidden = value !== 'custom'; changed(false); } }),
    zoom.element,
    host.choiceField({ label: t('Background'), options: [['black', t('Black')], ['dark', t('Dark')], ['sepia', t('Sepia')], ['light', t('Light')]], value: look.paper, onChange: value => { look.paper = value; changed(false); } }),
    host.switchField({ label: t('Always load original pictures'), help: t('Sharper when you zoom in, but slower and with more data.'), checked: look.original, onChange: on => { look.original = on; changed(true); } }).element,
  ];
}
