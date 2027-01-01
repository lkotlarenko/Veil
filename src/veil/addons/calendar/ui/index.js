/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Calendar. Its parts are only made when somebody opens them.

import { t } from '../../kit/i18n.js';
import { createAgenda } from './agenda.js';
import { createCalendars } from './calendars.js';
import { createConnect } from './connect.js';
import { createDates } from './dates.js';
import { createEdit } from './edit.js';
import { createEvent } from './event.js';
import { createMonth } from './month.js';
import { createHours } from './week.js';

/** @type {[string, string][]} */
const VIEWS = [['month', t('Month')], ['week', t('Week')], ['day', t('Day')], ['agenda', t('Agenda')]];
/** The pages behind, with their titles. @type {Record<string, string>} */
const INNER = { event: t('Event'), edit: t('Change event'), new: t('New event'), calendars: t('Calendars'), connect: t('Connect a calendar'), dates: t('Date calculators') };
const LAST = 'veil.calendar.view';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, days } = host;
  let shown = 'month'; // The way in which time is shown.
  try { const last = host.memory.getItem(LAST); if (VIEWS.some(([name]) => name === last)) shown = last || shown; } catch { /* Then it is the month. */ }
  let current = '';
  let path = '';
  /** Where to go back from an inner page. */
  let from = '';
  /** Where to go back from a page behind an inner one. */
  let before = '';
  const wall = new Date();
  let today = days.addDays(`${wall.getFullYear()}-01-01`, Math.round((Date.UTC(wall.getFullYear(), wall.getMonth(), wall.getDate()) - Date.UTC(wall.getFullYear(), 0, 1)) / 86400000));
  const leave = () => {
    const goal = before || from;
    before = '';
    host.go(goal || shown);
  };
  /** @type {import('./parts.js').Shared} */
  const shared = {
    day: today,
    choose: (day, view) => {
      shared.day = day;
      if (view && view !== shown) host.go(view); else void live.reload();
    },
    add: (day, time) => host.go(`new/${day}${time ? `/${time}` : ''}`),
  };

  /** @type {Map<string, import('./parts.js').Period>} */
  const periods = new Map();
  /** @param {string} name */
  const period = name => {
    const known = periods.get(name);
    if (known) return known;
    const made = name === 'week' ? createHours(host, shared, 7) : name === 'day' ? createHours(host, shared, 1) : name === 'agenda' ? createAgenda(host, shared, () => { void live.reload(); }) : createMonth(host, shared);
    periods.set(name, made);
    return made;
  };
  /** @typedef {{ element: HTMLElement, show: (rest: string) => unknown, hide?: () => void, importFile?: (files: import('../../../web/static/components/send-to.js').InputFile[]) => Promise<void> }} Inner */
  /** @type {Map<string, Inner>} */
  const pages = new Map();
  /** @param {string} name @returns {Inner} */
  const page = name => {
    const key = name === 'new' ? 'edit' : name;
    const known = pages.get(key);
    if (known) return known;
    const made = key === 'event' ? createEvent(host, leave) : key === 'edit' ? createEdit(host, leave, day => { shared.day = day; before = ''; leave(); }) : key === 'connect' ? createConnect(host, leave) : key === 'dates' ? createDates(host) : createCalendars(host);
    pages.set(key, made);
    return made;
  };

  const title = h('h1', { tabIndex: -1 }, host.addon.name);
  const back = button({ label: t('Back'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave });
  const calendars = button({ label: t('Calendars'), icon: 'sliders-horizontal', onClick: () => host.go('calendars') });
  const dates = button({ label: t('Date calculators'), icon: 'calculator', onClick: () => host.go('dates') });
  const add = button({ label: t('New event'), icon: 'plus', kind: 'primary', onClick: () => shared.add(shared.day) });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('How to show it') }, VIEWS.map(([name, label]) => h('button', { type: 'button', on: { click: () => host.go(name) } }, label)));
  const name = h('h2', { class: 'ca-period', 'aria-live': 'polite' });
  /** @param {number} count */
  const turn = count => { shared.day = period(shown).step(shared.day, count); void live.reload(); };
  const now = button({ label: t('Today'), onClick: () => { shared.day = today; void live.reload(); } });
  const bar = h('div', { class: 'ca-bar-row' }, h('div', { class: 'row ca-turn' }, button({ label: t('Earlier'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', onClick: () => turn(-1) }), name, button({ label: t('Later'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => turn(1) })), now, tabs);
  const notice = h('p', { class: 'soft small', role: 'status' });
  const place = h('div');
  const actions = h('div', { class: 'row' }, dates, calendars, add);
  fill(host.root, h('div', { class: 'tool ca-page' }, h('div', { class: 'row row-apart' }, h('div', { class: 'row' }, back, title), actions), bar, place, notice));

  const live = host.live(async () => {
    const [view, day] = [shown, shared.day];
    const [first, last] = period(view).range(day);
    return { view, day, data: /** @type {import('./parts.js').Range} */ (await host.api(`range?first=${first}&last=${last}`)) };
  }, ({ view, day, data }) => {
    today = data.today;
    if (view !== shown || day !== shared.day) return;
    fill(name, period(view).title(day));
    period(view).draw(data, day);
    fill(notice, data.more && t('There is more than Veil can show at once. Choose a shorter time.'), data.failed.length > 0 && t`The dates of ${data.failed.join(', ')} cannot be shown at the moment.`);
  });
  host.onAction(host.root, ({ action }) => {
    if (INNER[current]) { if (action !== 'back') return false; leave(); return true; }
    if (action === 'prevTab' || action === 'nextTab') { turn(action === 'prevTab' ? -1 : 1); return true; }
    return false;
  });
  host.showPrompts(bar, [[['prevTab', 'nextTab'], t('Earlier or later')]]);

  /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
  let waiting = [];
  return {
    show: async next => {
      let wanted = next;
      try { wanted = decodeURIComponent(next); } catch { /* It stays as it is. */ }
      const [first = '', ...rest] = wanted.split('/');
      const inner = !!INNER[first];
      const view = inner ? first : VIEWS.some(([item]) => item === first) ? first : shown;
      if (inner) {
        // From an event to its form and back again, and from there to the days.
        if (!INNER[current]) from = shown; else if (first === 'edit' && current === 'event') before = path; else if (first === 'connect' && current === 'calendars') before = 'calendars';
      }
      if (current === 'connect' && first !== 'connect') pages.get('connect')?.hide?.();
      current = view;
      path = wanted;
      back.hidden = !inner;
      bar.hidden = notice.hidden = actions.hidden = inner;
      fill(title, inner ? INNER[view] : host.addon.name);
      if (inner) {
        const inside = page(view);
        if (inside.element.parentElement !== place) fill(place, inside.element);
        await inside.show(view === 'new' ? ['new', ...rest].join('/') : rest.join('/'));
        if (waiting.length && view === 'calendars') { const files = waiting; waiting = []; void inside.importFile?.(files); }
        return;
      }
      if (days.isDay(rest[0] || '')) shared.day = rest[0];
      shown = view;
      try { host.memory.setItem(LAST, view); } catch { /* It is only more pleasant. */ }
      [...tabs.children].forEach((tab, index) => { if (VIEWS[index][0] === view) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
      fill(name, period(view).title(shared.day));
      if (period(view).element.parentElement !== place) fill(place, period(view).element);
      await live.reload();
    },
    canClose: () => !['new', 'edit', 'connect'].includes(current),
    hide: () => { pages.get(current)?.hide?.(); },
    receive: files => { waiting = files; if (current === 'calendars') { waiting = []; void page('calendars').importFile?.(files); } else host.go('calendars'); },
    settingsChanged: () => {},
  };
}
