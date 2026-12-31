/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Finances. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createAccount, createCategories } from './accounts.js';
import { createEntries } from './entries.js';
import { createEntry } from './entry.js';
import { createImport } from './exchange.js';
import { createInsights } from './insights.js';
import { createOverview } from './overview.js';
import { createPlans } from './plans.js';

/** @type {[string, string][]} */
const TABS = [['overview', t('Overview')], ['entries', t('Entries')], ['plans', t('Plans')], ['insights', t('Insights')]];
/** The pages behind a tab, with their title and the tab to go back to. @type {Record<string, [string, string]>} */
const INNER = { new: [t('New entry'), 'entries'], entry: [t('Entry'), 'entries'], account: [t('Account'), 'overview'], categories: [t('Categories'), 'entries'], import: [t('Import entries'), 'entries'] };

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  let path = '';
  /** Where somebody was before the present page. */
  let from = '';
  const leave = () => host.go(from || INNER[current]?.[1] || 'overview');
  const importer = createImport(host);
  const entry = createEntry(host, leave);

  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const made = name === 'entries' ? createEntries(host) : name === 'plans' ? createPlans(host) : name === 'insights' ? createInsights(host) : name === 'account' ? createAccount(host) : name === 'categories' ? createCategories(host)
      : name === 'import' ? importer : name === 'new' || name === 'entry' ? entry : createOverview(host);
    views.set(name, made);
    return made;
  };
  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Parts of Finances') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  fill(host.root, h('div', { class: 'tool fn-page' }, h('div', { class: 'row' }, back, title), tabs, place));
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !INNER[current]) return false;
    leave();
    return true;
  });
  host.onChange(() => { if (host.root.isConnected) views.get(current)?.changed?.(); });

  return { canClose: () => !['new', 'entry', 'import'].includes(current), show: async next => {
    const [first = '', ...rest] = next.split('/');
    const name = INNER[first] || TABS.some(([key]) => key === first) ? first : 'overview';
    if (INNER[name] && !INNER[current]) from = path || 'overview';
    else if (INNER[name] && current === 'account') from = path;
    else if (name === 'account' && current !== 'account') from = 'overview';
    current = name;
    path = next;
    const now = view(name);
    fill(title, INNER[name] ? INNER[name][0] : host.addon.name);
    back.hidden = !INNER[name];
    tabs.hidden = !!INNER[name];
    [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === name) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    if (now.element.parentElement !== place) fill(place, now.element);
    await now.show(name === 'new' ? `new/${rest.join('/')}` : rest.join('/'));
  }, receive: async files => {
    const table = files.find(file => file.kind === 'table');
    if (table) { host.go('import'); importer.take(table); return; }
    if (files.length > 1) host.toast(t('An entry has one receipt. This is the first photo.'));
    entry.takeReceipt(files[0]);
    if (current === 'new' || current === 'entry') return;
    host.go('new/out');
  } };
}
