/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the pages look. The direction belongs to the work, everything else to this device.

/**
 * @param {import('./parts.js').Host} host @param {import('./paged.js').Look} look
 * @param {{ mode: string, strip: boolean, changed: (pictures: boolean) => void, choose: (mode: string) => Promise<void> }} options
 */
export function displayPanel(host, look, { mode, strip, changed, choose }) {
  const { h } = host;
  const zoom = host.sliderField({ label: 'Width of the pages', min: 20, max: 300, step: 5, value: look.zoom, usual: 100, text: value => `${value} %`, changed: value => { look.zoom = value; changed(false); } });
  zoom.element.hidden = look.fit !== 'custom';
  const pages = h('div', { class: 'stack fill', hidden: strip },
    host.choiceField({ label: 'Pages side by side', options: [['auto', 'Automatic'], ['one', 'One'], ['two', 'Two']], value: look.spread, onChange: value => { look.spread = value; changed(true); } }),
    host.switchField({ label: 'The first page stands alone', help: 'Turn this off or on if two pages that belong together are not side by side.', checked: look.alone, onChange: on => { look.alone = on; changed(true); } }).element);
  return [
    host.choiceField({ label: 'Reading direction', options: [['', 'Automatic'], ['rtl', 'Right to left'], ['ltr', 'Left to right'], ['strip', 'Downwards']], value: mode, onChange: value => { void choose(value).then(() => { pages.hidden = document.querySelector('.fo-stage')?.getAttribute('data-mode') === 'strip'; }); } }),
    h('p', { class: 'soft small' }, 'Veil remembers the direction for this work, on all devices.'),
    pages,
    host.choiceField({ label: 'Size', options: [['page', strip ? 'Comfortable' : 'Whole page'], ['width', 'Full width'], ...(strip ? [] : [/** @type {[string, string]} */ (['height', 'Full height'])]), ['original', 'Original'], ['custom', 'Own']], value: look.fit, onChange: value => { look.fit = value; zoom.element.hidden = value !== 'custom'; changed(false); } }),
    zoom.element,
    host.choiceField({ label: 'Background', options: [['black', 'Black'], ['dark', 'Dark'], ['sepia', 'Sepia'], ['light', 'Light']], value: look.paper, onChange: value => { look.paper = value; changed(false); } }),
    host.switchField({ label: 'Always load original pictures', help: 'Sharper when you zoom in, but slower and with more data.', checked: look.original, onChange: on => { look.original = on; changed(true); } }).element,
  ];
}
