/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Health. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createBody } from './body.js';
import { createExchange } from './exchange.js';
import { createHabit, createHabits } from './habits.js';
import { createTips } from './tips.js';
import { createToday } from './today.js';
import { createTrends } from './trends.js';

/** @type {[string, string][]} */
const TABS = [['today', t('Today')], ['body', t('Body')], ['habits', t('Habits')], ['trends', t('Trends')]];
/** Pages behind a tab: their title, and the tab they belong to. @type {Record<string, [string, string]>} */
const INNER = { habit: [t('Habit'), 'habits'], import: [t('Import or export data'), 'body'], tips: [t('Tips for you'), 'today'] };

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Map<string, import('./parts.js').View>} */
  const views = new Map();
  let current = '';
  let from = '';
  const leave = () => host.go(from || INNER[current]?.[1] || 'today');
  /** @param {string} name */
  const view = name => {
    const known = views.get(name);
    if (known) return known;
    const make = { today: createToday, body: createBody, habits: createHabits, trends: createTrends, habit: createHabit, import: createExchange, tips: createTips }[name] || createToday;
    const made = make(host);
    views.set(name, made);
    return made;
  };
  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('Parts of Health') }, TABS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const place = h('div');
  fill(host.root, h('div', { class: 'tool hl-page' }, h('div', { class: 'row' }, back, title), tabs, place));
  host.onAction(host.root, ({ action }) => {
    if (action !== 'back' || !INNER[current]) return false;
    leave();
    return true;
  });
  return { canClose: () => current !== 'import', show: async next => {
    const [first = '', ...rest] = next.split('/');
    const name = first === 'day' ? 'today' : INNER[first] || TABS.some(([key]) => key === first) ? first : 'today';
    if (INNER[name] && current && !INNER[current]) from = current;
    else if (!INNER[name]) from = '';
    current = name;
    const now = view(name);
    fill(title, INNER[name] ? INNER[name][0] : host.addon.name);
    back.hidden = !INNER[name];
    tabs.hidden = !!INNER[name];
    [...tabs.children].forEach((tab, index) => { if (TABS[index][0] === name) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    if (now.element.parentElement !== place) fill(place, now.element);
    await now.show(rest.join('/'));
  } };
}
