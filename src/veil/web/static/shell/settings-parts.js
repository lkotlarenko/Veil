/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small pieces that all parts of the settings share.

import { h, icon } from '../kit/dom.js';
import { slug } from './settings-map.js';

export { attempt } from '../kit/attempt.js';

/**
 * One card. Addresses can lead to it by its title.
 * @param {string} title
 * @param {string} name of the icon
 * @param {...(import('../kit/dom.js').Child | import('../kit/dom.js').Child[])} content
 */
export function section(title, name, ...content) {
  return h('section', { class: 'card', data: { card: slug(title) } }, h('h2', { class: 'row' }, icon(name), title), ...content);
}
