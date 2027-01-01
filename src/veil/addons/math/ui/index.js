/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Math.

import { t } from '../../kit/i18n.js';
import { createCustomize, createHome } from './home.js';
import { createDesk } from './parts.js';
import { TOOLS } from './tools.js';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon } = host;
  /** @type {import('./parts.js').Desk | null} */
  let desk = null;
  /** What was typed into a tool stays while the page is open. @type {Map<string, import('./parts.js').Tool>} */
  const views = new Map();
  let current = '';

  const title = h('h1', { tabIndex: -1, class: 'grow' }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => host.go('') });
  const place = h('div');
  fill(host.root, h('div', { class: 'stack fill mt-page' }, h('div', { class: 'row' }, back, title), place));

  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !current) return false;
    host.go('');
    return true;
  });
  host.onChange(() => {
    if (!desk || !host.root.isConnected) return;
    void desk.reload().then(() => { views.get(current)?.changed?.(); }).catch(() => {});
  });

  return {
    show: async next => {
      if (!desk) {
        host.showLoading(place);
        desk = createDesk(host, await host.api('state'));
      }
      const own = desk;
      const tool = TOOLS.find(item => item.id === next);
      const known = tool ? tool.id : next === 'customize' ? next : '';
      const before = current;
      current = known;
      back.hidden = !known;
      fill(title, tool ? tool.name : known ? t('Customize tools') : host.addon.name);
      let view = views.get(known);
      if (view) view.changed?.(); else { view = tool ? tool.start(own) : known ? createCustomize(own) : createHome(own); views.set(known, view); }
      const beside = tool?.beside ? host.pageOf('calendar', tool.beside) : null;
      if (view.element.parentElement !== place) fill(place, view.element, beside && h('p', { class: 'row' }, h('a', { class: 'button', href: beside.href }, icon(beside.icon), t`More for dates in ${beside.name}`)));
      if (known && known !== before) (/** @type {HTMLElement | null} */ (view.element.querySelector('[data-first]')) || title).focus();
      // Back on the first page, the focus is on the tool that was used.
      if (!known && before) /** @type {HTMLElement | null} */ (view.element.querySelector(before === 'customize' ? 'button' : `a[href$="/${before}"]`))?.focus();
    },
    settingsChanged: () => {},
  };
}
