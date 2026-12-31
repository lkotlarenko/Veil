/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Changing the homepage right where it is. This is loaded when somebody presses "Arrange".

import { button, h, icon } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { arrangeTools } from './home-tools.js';
import { createChanger, LAYOUTS } from './home-choices.js';

/** Everything that can be changed right here. @param {import('./home-choices.js').Shell} shell @param {() => void} done */
export function arranging(shell, done) {
  const change = createChanger(shell, () => {});
  const { home } = shell.list();
  const tools = arrangeTools(shell);
  const element = h('section', { class: 'card arranging', 'aria-label': t('Arrange the homepage') },
    h('div', { class: 'row row-apart' }, h('h2', {}, t('Arrange the homepage')), button({ label: t('Done'), kind: 'primary', first: true, onClick: done })),
    choiceField({ label: t('Tools'), options: LAYOUTS, value: home.layout, onChange: layout => { void change({ layout }); } }),
    !shell.list().demo && switchField({ label: t('Group by category'), help: t('When off, all tools appear in one list in your own order.'), checked: home.grouped, onChange: grouped => { void change({ grouped }); } }).element,
    h('p', { class: 'soft small' }, t('Move the tools with the arrows, or drag them with a mouse. Tools with a pin come first.')), tools.element,
    h('div', {}, h('a', { class: 'button', href: '#/settings/navigation' }, icon('sliders-horizontal'), t('Greeting, summaries and more'))));
  return { element, draw: tools.draw };
}
