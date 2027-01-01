/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The calendars of the demo, like addons/calendar/book.py. They stay in this browser, and there are none from elsewhere.

import { VeilError } from '../kit/api.js';
import { addDays, daysBetween, isDay, weekday } from '../kit/days.js';
import { LANGUAGE, LOCALE, t } from '../kit/i18n.js';
import { billDates } from './finances.js';
import { healthDates } from './health.js';
import { medsDates } from './meds.js';
import { notesDates } from './notes.js';
import { repeats, wholeRule, withEnd } from './repeats.js';
import { keep, notHere } from './store.js';

/** @typedef {import('./repeats.js').Rule} Rule */
/** @typedef {{ id: number, name: string, colour: string, shown: boolean, remind: boolean }} Own */
/** ``series`` is the same for an event and the repeats that differ from it, and ``moment`` tells which one it replaces. */
/** @typedef {{ id: number, series: number, calendar: number, moment: string, title: string, place: string, note: string, all_day: boolean, start: string, finish: string, rule: Rule | null, skipped: string[], reminders: number[] }} Event */

const COLOURS = ['red', 'orange', 'yellow', 'green', 'teal', 'blue', 'purple', 'pink', 'gray'];
const MAX_CALENDARS = 20; // The browser gives a website little room.
const MAX_EVENTS = 1000;
const MAX_COUNTDOWNS = 50;
const MAX_SHOWN = 3000;
const MINUTE = 60_000;
const GONE = t('This event no longer exists.');

/** @param {string} text */
const problem = text => new VeilError(text, '');
const now = () => { const at = new Date(); return new Date(at.getTime() - at.getTimezoneOffset() * MINUTE).toISOString().slice(0, 16); };
const today = () => now().slice(0, 10);
/** @param {string} at */
const read = at => Date.parse(at.length > 10 ? `${at}:00Z` : `${at}T00:00:00Z`);
/** @param {string} at @param {number} time in milliseconds */
const moved = (at, time) => new Date(read(at) + time).toISOString().slice(0, at.length > 10 ? 16 : 10);

/** One week that looks like one. */
function fresh() {
  const monday = addDays(today(), 1 - (weekday(today()) || 7));
  /** @param {number} id @param {Partial<Event>} more @returns {Event} */
  const event = (id, more) => ({ id, series: id, calendar: 1, moment: '', title: '', place: '', note: '', all_day: false, start: '', finish: '', rule: null, skipped: [], reminders: [], ...more });
  return { last: 20, countdowns: [{ id: 14, name: t('Summer holidays'), day: addDays(today(), 41), yearly: false }], overlays: /** @type {Record<string, string>} */ ({ 'meds/doses': 'orange' }),
    calendars: /** @type {Own[]} */ ([{ id: 1, name: t('My calendar'), colour: 'teal', shown: true, remind: true }, { id: 2, name: t('Family'), colour: 'purple', shown: true, remind: true }]),
    events: [
      event(10, { title: t('Language course'), place: t('Library'), start: `${addDays(monday, 1)}T18:00`, finish: `${addDays(monday, 1)}T19:30`, rule: wholeRule({ freq: 'weekly', days: [[0, 2], [0, 4]] }), reminders: [30] }),
      event(11, { title: t('Dentist'), place: t('Main Street 4'), start: `${addDays(monday, 2)}T09:15`, finish: `${addDays(monday, 2)}T10:00`, reminders: [60] }),
      event(12, { calendar: 2, title: t('Trip to the lake'), note: t('Bring the red blanket.'), all_day: true, start: addDays(monday, 5), finish: addDays(monday, 6) }),
      event(13, { calendar: 2, title: t('Breakfast together'), start: `${addDays(monday, 6)}T10:00`, finish: `${addDays(monday, 6)}T11:30`, rule: wholeRule({ freq: 'weekly' }) })] };
}
const kept = keep('calendar', fresh);
/** @typedef {ReturnType<typeof fresh>} State */
/** @type {Promise<{ source: string, feed: string, name: string, icon: string, label: string, help: string }[]> | null} */
let feeds = null;
const offered = () => (feeds ??= fetch(`demo/addons.${LANGUAGE}.json`).then(reply => reply.json()).then(list => list.feeds));

/** @param {State} state @param {unknown} id */
function calendarOf(state, id) {
  const found = state.calendars.find(calendar => calendar.id === Number(id));
  if (!found) throw problem(t('This calendar no longer exists.'));
  return found;
}
/** @param {State} state @param {unknown} id */
function one(state, id) {
  const found = state.events.find(event => event.id === Number(id));
  if (!found) throw problem(GONE);
  return found;
}
/** @param {Event} event */
const length = event => read(event.finish) - read(event.start);

/** The starts between two days that were not left out. @param {Event} event @param {string} first @param {string} last @returns {string[]} */
function starts(event, first, last) {
  const day = event.start.slice(0, 10);
  const begin = addDays(first, -daysBetween(day, event.finish.slice(0, 10)) - 1);
  if (!event.rule) return day >= begin && day <= last ? [event.start] : [];
  return [...repeats(event.rule, day, begin, last)].map(at => at + event.start.slice(10)).filter(at => !event.skipped.includes(at));
}
/** Without those that another entry replaces. @param {State} state @param {Event} event @param {string} first @param {string} last */
const seen = (state, event, first, last) => {
  const replaced = event.rule ? state.events.filter(item => item.series === event.series && item.moment).map(item => item.moment) : [];
  return starts(event, first, last).filter(at => !replaced.includes(at));
};
/** @param {Event} event @param {string} at */
const shown = (event, at) => ({ id: event.id, moment: event.moment || (event.rule ? at : ''), calendar: event.calendar, title: event.title, place: event.place, all_day: event.all_day, start: at, finish: moved(at, length(event)), repeats: !!(event.rule || event.moment) });
/** @param {Own} calendar */
const open = calendar => ({ source: 0, kind: 'local', writable: true, ...calendar });

/** A repeat that a page named. @param {Event} event @param {string} at */
function repeatOf(event, at) {
  if (!starts(event, at.slice(0, 10), at.slice(0, 10)).includes(at)) throw problem(GONE);
  return at;
}

/** Everything between two days. @param {State} state @param {string} first @param {string} last */
const between = (state, first, last) => state.events.filter(event => calendarOf(state, event.calendar).shown).sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : a.id - b.id))
  .flatMap(event => seen(state, event, first, last).map(at => shown(event, at))).filter(item => item.finish.slice(0, 10) >= first && item.start.slice(0, 10) <= last);

/** @param {string} source @param {string} feed @param {string} first @param {string} last */
const dates = async (source, feed, first, last) => (await ({ finances: billDates, meds: medsDates, health: healthDates }[source] || notesDates)(feed, first, last)).sort((a, b) => (a.day + a.time < b.day + b.time ? -1 : 1));

// --- Changing ---

/** @param {any} data */
function checked(data) {
  const title = data.title.trim().replace(/\s+/g, ' ');
  if (!title) throw problem(t('Enter a title.'));
  const all_day = data.all_day === true;
  const [start, finish] = [data.start, data.finish].map(at => (all_day ? at.slice(0, 10) : at.slice(0, 16)));
  if (![start, finish].every(at => isDay(at.slice(0, 10)) && at >= '1902' && at < '2199')) throw problem(t('Choose a day between 1902 and 2198.'));
  if (finish < start) throw problem(t('It ends before it begins. Choose a later end.'));
  const rule = wholeRule(data.rule);
  if (rule?.until && rule.until < start.slice(0, 10)) throw problem(t('It stops repeating before it begins. Choose a later last day.'));
  return { title, all_day, start, finish, rule, place: data.place.trim(), note: data.note.trim(), reminders: [...new Set(/** @type {number[]} */ (data.reminders || []))].sort((a, b) => a - b) };
}
/** What a rule means, without the last day that was worked out from the number of repeats. @param {Rule | null} rule */
const rhythm = rule => JSON.stringify(rule && { ...rule, until: rule.count ? '' : rule.until });

/** Let a series end before one of its repeats. @param {State} state @param {Event} event @param {string} at */
function cut(state, event, at) {
  const until = addDays(at.slice(0, 10), -1);
  if (event.rule) event.rule = { ...event.rule, count: 0, until: event.rule.until && event.rule.until < until ? event.rule.until : until };
  state.events = state.events.filter(item => item.series !== event.series || !item.moment || item.moment < at);
}
/** Take one repeat away. @param {State} state @param {number} series @param {string} name */
function leaveOut(state, series, name) {
  state.events = state.events.filter(item => item.series !== series || item.moment !== name);
  for (const main of state.events) if (main.series === series && !main.moment) main.skipped = [...new Set([...main.skipped, name])];
}

/** @param {State} state @param {any} data @returns {Event} */
function save(state, data) {
  const given = checked(data);
  const calendar = calendarOf(state, data.calendar).id;
  /** @param {Partial<Event>} [more] @returns {Event} */
  const add = (more = {}) => {
    if (state.events.length >= MAX_EVENTS) throw problem(t`The demo has room for ${MAX_EVENTS} events.`);
    const id = state.last += 1;
    /** @type {Event} */
    const event = { ...given, id, series: id, calendar, moment: '', skipped: [], rule: withEnd(given.rule, given.start.slice(0, 10)), ...more };
    state.events.push(event);
    return event;
  };
  if (!data.id) return add();
  const old = one(state, data.id);
  if (old.moment || data.scope === 'one') {
    if (old.calendar !== calendar) throw problem(t('A single repeat stays in the calendar of the others.'));
    const name = old.moment || repeatOf(old, data.moment);
    const { series } = old;
    if (given.all_day === name.length > 10) { leaveOut(state, series, name); return add({ rule: null }); }
    if (old.moment) return Object.assign(old, given, { rule: null });
    return add({ series, moment: name, rule: null });
  }
  const at = data.moment ? repeatOf(old, data.moment) : old.start;
  if (data.scope === 'later' && seen(state, old, old.start.slice(0, 10), at.slice(0, 10)).some(start => start < at)) {
    let { rule } = given;
    if (rule?.count && rule.count === old.rule?.count) rule = { ...rule, count: Math.max(1, rule.count - starts({ ...old, skipped: [] }, old.start.slice(0, 10), at.slice(0, 10)).filter(start => start < at).length) };
    cut(state, old, at);
    return add({ rule: withEnd(rule, given.start.slice(0, 10)) });
  }
  const others = state.events.filter(item => item.series === old.series && item !== old);
  if (given.all_day === old.all_day && rhythm(given.rule) === rhythm(old.rule)) {
    // Whoever moves one repeat moves all of them by the same time.
    const shift = read(given.start) - read(at);
    const long = read(given.finish) - read(given.start);
    const start = moved(old.start, shift);
    Object.assign(old, given, { start, finish: moved(start, long), skipped: old.skipped.map(item => moved(item, shift)) });
    for (const item of others) Object.assign(item, { moment: moved(item.moment, shift), calendar });
  } else {
    state.events = state.events.filter(item => !others.includes(item));
    Object.assign(old, given, { skipped: [] });
  }
  old.calendar = calendar;
  old.rule = withEnd(old.rule, old.start.slice(0, 10));
  return old;
}

/** @param {State} state @param {any} data */
function remove(state, { id, moment = '', scope = 'all' }) {
  const event = one(state, id);
  if (event.moment || (scope === 'one' && moment)) leaveOut(state, event.series, event.moment || repeatOf(event, moment));
  else if (scope === 'later' && moment && seen(state, event, event.start.slice(0, 10), moment.slice(0, 10)).some(start => start < moment)) cut(state, event, repeatOf(event, moment));
  else state.events = state.events.filter(item => item.series !== event.series);
}

/** @param {any} data @param {Own} [old] */
function look(data, old) {
  const name = (data.name ?? old?.name ?? '').trim().replace(/\s+/g, ' ');
  if (!name || name.length > 100) throw problem(t('Enter a name with up to 100 letters.'));
  if (!COLOURS.includes(data.colour ?? old?.colour)) throw problem(t('Choose one of the colours.'));
  return { name, colour: data.colour ?? old?.colour, shown: data.shown ?? old?.shown ?? true, remind: data.remind ?? old?.remind ?? true };
}

// --- A file for other calendars ---

/** @param {string} text */
const escaped = text => text.replace(/[\\;,]/g, '\\$&').replaceAll('\n', '\\n');
/** Lines have up to 75 bytes. @param {string} line */
function folded(line) {
  const parts = [''];
  let size = 0;
  for (const letter of line) {
    const more = new TextEncoder().encode(letter).length;
    if (size + more > 74) { parts.push(''); size = 0; }
    parts[parts.length - 1] += letter;
    size += more;
  }
  return parts.join('\r\n ');
}
/** @param {Event[]} events @param {string} name */
function written(events, name) {
  const DAYS = ['', 'MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
  const plain = (/** @type {string} */ at) => at.replace(/[-:]/g, '') + (at.length > 10 ? '00' : '');
  /** @param {string} what @param {string} at */
  const timed = (what, at) => `${what}${at.length > 10 ? '' : ';VALUE=DATE'}:${plain(at)}`;
  const lines = events.flatMap(event => {
    const { rule } = event;
    return ['BEGIN:VEVENT', `UID:${event.series}@demo.veil`, `DTSTAMP:${new Date().toISOString().replace(/[-:]|\.\d+/g, '')}`, ...(event.moment ? [timed('RECURRENCE-ID', event.moment)] : []), timed('DTSTART', event.start), timed('DTEND', event.all_day ? addDays(event.finish, 1) : event.finish),
      `SUMMARY:${escaped(event.title)}`, ...(event.place ? [`LOCATION:${escaped(event.place)}`] : []), ...(event.note ? [`DESCRIPTION:${escaped(event.note)}`] : []),
      ...(rule ? [`RRULE:FREQ=${rule.freq.toUpperCase()}${rule.interval > 1 ? `;INTERVAL=${rule.interval}` : ''}${rule.count ? `;COUNT=${rule.count}` : rule.until ? `;UNTIL=${plain(rule.until)}${event.all_day ? '' : 'T235959'}` : ''}${rule.months.length ? `;BYMONTH=${rule.months}` : ''}${rule.month_days.length ? `;BYMONTHDAY=${rule.month_days}` : ''}${rule.days.length ? `;BYDAY=${rule.days.map(([place, day]) => `${place || ''}${DAYS[day]}`)}` : ''}${rule.positions.length ? `;BYSETPOS=${rule.positions}` : ''}`] : []),
      ...event.skipped.map(at => timed('EXDATE', at)), 'END:VEVENT'];
  });
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Veil//Demo//EN', `X-WR-CALNAME:${escaped(name)}`, ...lines, 'END:VCALENDAR'].map(line => `${folded(line)}\r\n`).join('');
}

// --- Answers ---

/** @type {Record<string, (state: State, query: URLSearchParams, data: any) => any>} */
const ANSWERS = {
  state: async state => ({ today: today(), now: now(), colours: COLOURS, connections: [],
    calendars: state.calendars.map(calendar => ({ ...open(calendar), count: state.events.filter(event => event.calendar === calendar.id && !event.moment).length })),
    overlays: (await offered()).map((/** @type {any} */ feed) => ({ ...feed, colour: state.overlays[`${feed.source}/${feed.feed}`] || '' })) }),
  range: async (state, query) => {
    const [first, last] = [query.get('first') || '', query.get('last') || ''];
    if (!isDay(first) || !isDay(last)) throw problem(t('There is no such day.'));
    /** @type {any[]} */
    const events = between(state, first, last);
    for (const { source, feed, name } of /** @type {any[]} */ (await offered())) {
      const colour = state.overlays[`${source}/${feed}`];
      if (colour) events.push(...(await dates(source, feed, first, last)).map((/** @type {any} */ { title, day, time, text, path, icon, done }) => { const start = time ? `${day}T${time}` : day; return { id: 0, moment: '', calendar: 0, title, place: text, all_day: !time, start, finish: start, repeats: false, colour, from: name, icon, href: `${source}/${path}`, done }; }));
    }
    return { events: events.slice(0, MAX_SHOWN), more: events.length > MAX_SHOWN, failed: [], today: today(), now: now(), calendars: state.calendars.map(open) };
  },
  countdowns: state => ({ today: today(), now: now(), countdowns: state.countdowns || [] }),
  countdown: (state, _, data) => {
    const all = state.countdowns ||= []; // Someone may have been here before there were any.
    const name = data.name.trim().replace(/\s+/g, ' ').slice(0, 100);
    if (!name) throw problem(t('Give the countdown a name.'));
    if (!isDay(data.day)) throw problem(t('Choose a day.'));
    const fields = { name, day: data.day, yearly: data.yearly === true };
    const old = all.find(item => item.id === data.id);
    if (data.id && !old) throw problem(t('This countdown is no longer there.'));
    if (old) Object.assign(old, fields); else if (all.length < MAX_COUNTDOWNS) all.push({ id: state.last += 1, ...fields }); else throw problem(t('There can be up to {most} countdowns.', { most: MAX_COUNTDOWNS }));
    return {};
  },
  'countdown/remove': (state, _, { id }) => { state.countdowns = (state.countdowns || []).filter(item => item.id !== id); return {}; },
  export: (state, query) => {
    if (query.get('calendar')) { const calendar = calendarOf(state, query.get('calendar')); return { name: `${calendar.name}.ics`, text: written(state.events.filter(event => event.calendar === calendar.id), calendar.name) }; }
    const event = one(state, query.get('event'));
    return { name: `${event.title}.ics`, text: written(state.events.filter(item => item.series === event.series), calendarOf(state, event.calendar).name) };
  },
  save: (state, _, data) => { const event = save(state, data); return { event: shown(event, event.start) }; },
  remove: (state, _, data) => { remove(state, data); return {}; },
  calendar: (state, _, data) => {
    if (data.id) { const old = calendarOf(state, data.id); return { calendar: open(Object.assign(old, look(data, old))) }; }
    if (state.calendars.length >= MAX_CALENDARS) throw problem(t`The demo keeps up to ${MAX_CALENDARS} calendars.`);
    const calendar = { id: state.last += 1, ...look(data) };
    state.calendars.push(calendar);
    return { calendar: open(calendar) };
  },
  'calendar/remove': (state, _, { id }) => { calendarOf(state, id); state.calendars = state.calendars.filter(calendar => calendar.id !== id); state.events = state.events.filter(event => event.calendar !== id); return {}; },
  overlay: (state, _, { source, feed, colour }) => { if (colour) state.overlays[`${source}/${feed}`] = colour; else delete state.overlays[`${source}/${feed}`]; return {}; },
};

/** @type {import('./api.js').Tool} */
export async function calendar(path, query, data) {
  const state = kept.read();
  const [, id] = /^event\/(\d+)$/.exec(path) || [];
  if (id) {
    const event = one(state, id);
    const at = query.get('at') || '';
    return { event: { ...shown(event, at && !event.moment ? repeatOf(event, at) : event.start), note: event.note, reminders: event.reminders, rule: event.moment ? null : event.rule, zone: '', single: !!event.moment } };
  }
  if (!Object.hasOwn(ANSWERS, path)) throw notHere(); // Calendars and files from elsewhere need the program.
  const answer = structuredClone(await ANSWERS[path](state, query, data));
  if (data) kept.write(state);
  return answer;
}

/** Events whose words fit, for the search. @param {(...texts: string[]) => boolean} fits */
export function findEvents(fits) {
  const state = kept.read();
  return state.events.filter(event => fits(event.title, event.place, event.note)).map(event => {
    const at = seen(state, event, today(), addDays(today(), 366)).find(start => start.slice(0, 10) >= today()) || event.start;
    return { title: event.title, text: new Date(`${at.slice(0, 10)}T12:00`).toLocaleDateString(LOCALE, { dateStyle: 'long' }), icon: 'calendar-days', path: `event/${event.id}${event.rule ? `/${at.replace(':', '%3A')}` : ''}` };
  });
}
