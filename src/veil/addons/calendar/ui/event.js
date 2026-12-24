/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything about one event.

import { colourOf, describeReminder, describeRule, titleOf, whenText } from './parts.js';

/** Ask which repeats of an event are meant. @param {import('./parts.js').Host} host @param {string} title @param {boolean} [one] whether a single one can be meant */
export const askScope = (host, title, one = true) => host.choose(title, [
  ...(one ? [{ value: 'one', label: 'Only this one' }] : []), { value: 'later', label: 'This and all later ones' }, { value: 'all', label: 'All of them' }]);

/** @param {import('./parts.js').Host} host @param {() => void} leave */
export function createEvent(host, leave) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  let id = 0;
  let moment = '';
  /** @param {string} sign @param {...import('../../../web/static/kit/dom.js').Child} content */
  const line = (sign, ...content) => h('li', {}, icon(sign), h('div', { class: 'grow any-name' }, ...content));

  /** @param {import('./parts.js').Detail} event */
  const remove = async event => {
    let scope = event.single ? 'one' : 'all';
    if (event.repeats && !event.single) {
      const chosen = await askScope(host, `Delete “${titleOf(event)}”`);
      if (!chosen) return;
      scope = chosen;
    } else if (!await host.ask({ title: 'Delete this event?', text: `“${titleOf(event)}” cannot be brought back.`, confirm: 'Delete' })) return;
    if (await host.attempt(() => host.api('remove', { id: event.id, moment: event.moment, scope }))) { host.toast('Deleted.'); leave(); }
  };
  // Not kept up to date: after a deletion on another device, there is nothing to ask for any more.
  const load = async () => {
    const [{ event }, { calendars }] = await Promise.all([host.api(`event/${id}?at=${encodeURIComponent(moment)}`), host.api('state')]);
    draw(event, calendars);
  };
  /** @param {import('./parts.js').Detail} event @param {import('./parts.js').Calendar[]} calendars */
  const draw = (event, calendars) => {
    const calendar = calendars.find(item => item.id === event.calendar);
    const change = button({ label: 'Change', icon: 'pencil', kind: 'primary', first: true, onClick: () => host.go(`edit/${event.id}${event.moment ? `/${event.moment}` : ''}`) });
    fill(element, h('section', { class: 'card stack fill' },
      h('h2', { class: `row any-name tag-${colourOf(event, calendars)}` }, h('span', { class: 'dot' }), h('span', { class: 'any-name' }, titleOf(event))),
      h('ul', { class: 'list' }, line('clock', whenText(host, event), event.zone && h('p', { class: 'soft small' }, `This is the time here. The event belongs to the time of ${event.zone}.`)),
        event.repeats && line('repeat', event.rule ? describeRule(host, event.rule, event.start) : event.single ? 'One of several repeats, changed on its own' : 'On several days'),
        event.place && line('map-pin', h('p', {}, host.linked(event.place))), event.reminders.length > 0 && line('bell', ...event.reminders.map(minutes => h('p', {}, describeReminder(host, minutes, event.all_day))), calendar && !calendar.remind && h('p', { class: 'soft small' }, 'Reminders of this calendar are switched off.')),
        line('calendar-days', calendar?.name, calendar && !calendar.writable && h('p', { class: 'soft small' }, 'This calendar can only be read here.'))),
      event.note && h('p', { class: 'ca-note any-name' }, host.linked(event.note)),
      h('div', { class: 'row' }, calendar?.writable && change, button({ label: 'Save as file', icon: 'download', onClick: () => host.attempt(async () => {
        const file = await host.api(`export?event=${event.id}`);
        await host.shareFile({ name: file.name, kind: 'calendar', content: new Blob([file.text], { type: 'text/calendar' }) });
      }) }), calendar?.writable && button({ label: 'Delete', icon: 'trash', kind: 'danger', onClick: () => { void remove(event); } }))));
  };
  return {
    element,
    /** @param {string} rest */
    show: async rest => {
      const [first = '', ...more] = rest.split('/');
      id = Number(first) || 0;
      moment = more.join('/');
      host.showLoading(element);
      try { await load(); } catch (error) { fill(element, host.emptyState({ icon: 'calendar-days', title: 'This event cannot be opened', text: host.explain(error), action: { label: 'Back', run: leave } })); }
    },
  };
}
