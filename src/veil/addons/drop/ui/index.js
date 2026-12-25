/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Drop. If the owner wants it, there is a second Drop for everybody who uses this Veil.

import { t } from '../../kit/i18n.js';
import { createShelf } from './shelf.js';

const SHARED = 'everybody';
/** How the address was before 1.8.0. */
const EARLIER = 'household';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  const [ownTab, sharedTab] = [h('a', { href: `#/${host.addon.id}` }, t('Only you')), h('a', { href: `#/${host.addon.id}/${SHARED}` }, t('Everybody'))];
  const tabs = h('nav', { class: 'choice', 'aria-label': t('Which Drop'), hidden: true }, ownTab, sharedTab);
  const place = h('div', { class: 'fill' });
  const settings = button({ label: t('Drop settings'), icon: 'settings', iconOnly: true, kind: 'quiet', onClick: () => { void host.openSettings().then(saved => (saved ? own.load() : undefined)).catch(() => {}); } });
  const own = createShelf(host, { together: false, learned: ({ household }) => { tabs.hidden = !household; } });
  /** @type {ReturnType<typeof createShelf> | null} */
  let shared = null;
  /** @type {ReturnType<typeof createShelf> | null} */
  let open = null;
  const isThere = async () => (await host.api('files')).household;
  // The owner may switch the shared Drop off while somebody looks at it.
  host.onChange(() => { if (shared && open === shared) isThere().then(there => { if (!there && open === shared) host.go(''); }).catch(() => {}); });
  fill(host.root, h('div', { class: 'tool' }, h('div', { class: 'row row-apart' }, h('div', { class: 'grow stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), settings), tabs, place));

  return {
    show: async path => {
      const wanted = [SHARED, EARLIER].includes(path.split('/')[0]) && await isThere();
      if (wanted) tabs.hidden = false;
      const next = wanted ? shared ||= createShelf(host, { together: true }) : own;
      if (next !== open) {
        open?.hide();
        open = next;
        fill(place, next.element);
        settings.hidden = next === shared; // How the shared one works is part of the settings for users.
        for (const [tab, here] of /** @type {[HTMLElement, boolean][]} */ ([[ownTab, next === own], [sharedTab, next === shared]])) if (here) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current');
      }
      await next.show();
    },
    canClose: () => !own.busy() && !shared?.busy(),
    hide: () => open?.hide(),
    settingsChanged: () => {}, // Files may be on their way. The next visit loads everything again.
  };
}
