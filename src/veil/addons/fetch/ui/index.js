/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Fetch: links go in at the top, and the list below loads them.

import { t } from '../../kit/i18n.js';
import { createLinks } from './links.js';
import { createQueue } from './queue.js';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  const queue = createQueue(host);
  const links = createLinks(host, () => { void queue.load().then(() => { host.focusElement(/** @type {HTMLElement} */ (queue.element.querySelector('button:not([hidden])'))); }); });
  fill(host.root, h('div', { class: 'tool' },
    h('div', { class: 'row row-apart' }, h('div', { class: 'grow stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)),
      button({ label: t('Settings of Fetch'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings(); } })),
    links.element, queue.element));
  return {
    show: () => { links.resume(); return queue.load(); },
    receive: files => { links.look(files[0].ref); },
    settingsChanged: () => { void queue.load(); },
  };
}
