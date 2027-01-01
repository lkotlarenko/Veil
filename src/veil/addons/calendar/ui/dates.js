/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small calculators for days: how long until, how old, between two days, and later or earlier. A day can be pinned as a countdown.

import { nextYearly } from '../../kit/days.js';
import { many, t } from '../../kit/i18n.js';
import { calendarParts, minutesBetween, workingDays } from './counting.js';

/**
 * @typedef {import('../../../web/static/kit/dom.js').Child} Child
 * @typedef {{ id: number, name: string, day: string, yearly: boolean }} Countdown
 * @typedef {{ today: string, now: string, countdowns: Countdown[] }} State
 */

/** @type {[string, string, string][]} */
const TOOLS = [['until', t('How long until'), 'timer'], ['age', t('How old'), 'gift'], ['between', t('Between two days'), 'arrow-left-right'], ['add', t('Later or earlier'), 'calendar-plus']];
const MOST = 4000; // Years are written with four digits.

/** @param {number} count */
const daysText = count => many(count, 'One day', '{n} days');
/** @param {number} count */
const weeksText = count => many(count, 'One week', '{n} weeks');
/** @param {{ years: number, months: number, days: number }} parts */
const spoken = ({ years, months, days }) => [years && many(years, 'One year', '{n} years'), months && many(months, 'One month', '{n} months'), (days || !years && !months) && daysText(days)].filter(Boolean).join(', ');

/** @param {import('./parts.js').Host} host */
export function createDates(host) {
  const { h, fill, icon, button } = host;
  const { addDays, addMonths, dayText, daysBetween, isDay } = host.days;
  const element = h('div', { class: 'stack fill' });
  let tool = 'until';
  // What was chosen stays when somebody looks at another calculator.
  const chosen = { until: '', time: '', born: '', from: '', to: '', start: '', count: '30', unit: 'days', way: 'later' };

  /** @param {[string, string | false | 0][]} lines @param {string} main @param {...import('../../../web/static/kit/dom.js').Child} more */
  const answer = (lines, main, ...more) => [h('p', { class: 'ca-answer' }, main), h('dl', { class: 'ca-facts' }, lines.filter(([, value]) => value).map(([name, value]) => h('div', {}, h('dt', { class: 'soft' }, name), h('dd', {}, value)))), ...more];

  /** The time between two days in every way that people count it. @param {string} from @param {string} to @returns {[string, string | false | 0][]} */
  const counted = (from, to) => {
    const days = daysBetween(from, to);
    return [[t('In days'), daysText(days)], [t('In weeks'), days >= 7 && [weeksText(Math.floor(days / 7)), days % 7 && daysText(days % 7)].filter(Boolean).join(', ')], [t('Monday to Friday'), t`${daysText(workingDays(from, to))}, public holidays included`]];
  };

  /** Keep a day in sight, on this page and on the homepage. @param {Partial<Countdown> & { day: string }} known @param {string} [name] */
  const pin = async (known, name = '') => {
    let yearly = known.yearly || false;
    const field = host.textField({ label: t('Name'), value: known.name || name, first: true, maxLength: 100, autocapitalize: 'sentences', placeholder: t('Such as summer holidays') });
    const again = host.switchField({ label: t('Every year'), help: t('For birthdays and other days that come round.'), checked: yearly, onChange: value => { yearly = value; } });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: known.id ? t('Change the countdown') : t('Pin a countdown'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      try { await host.api('countdown', { id: known.id, day: known.day, name: field.input.value, yearly }); dialog.close(); await live.reload(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, h('p', {}, dayText(known.day)), field.element, again.element, problem, h('div', { class: 'dialog-actions' }, known.id && button({ label: t('Remove'), icon: 'trash', kind: 'danger', onClick: async () => {
      if (await host.attempt(async () => { await host.api('countdown/remove', { id: known.id }); return true; })) { dialog.close(); await live.reload(); }
    } }), button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
  };

  /** @param {State} state @returns {Record<string, () => { fields: HTMLElement[], result: () => Child | Child[] }>} */
  const tools = state => {
    const { today, now } = state;
    /** @param {string} label @param {'until' | 'born' | 'from' | 'to' | 'start'} name @param {boolean} [first] */
    const day = (label, name, first) => { const field = host.dayField({ label, value: chosen[name], today, onChange: value => { chosen[name] = value; show(); } }); if (first) field.input.dataset.first = ''; return field.element; };
    /** @param {string} text */
    const soft = text => h('p', { class: 'soft' }, text);
    return {
      until: () => ({ fields: [day(t('Which day?'), 'until', true), host.timeField({ label: t('Time (optional)'), value: chosen.time, none: t('The whole day'), onChange: value => { chosen.time = value; show(); } }).element], result: () => {
        const goal = chosen.until;
        if (!goal) return soft(t('Choose a day, and see how long it is until then.'));
        const pinned = h('div', { class: 'row' }, button({ label: t('Pin as countdown'), icon: 'pin', onClick: () => pin({ day: goal }) }));
        if (goal === today && !chosen.time) return answer([], t('That is today.'));
        const minutes = minutesBetween(now, `${goal}T${chosen.time || '00:00'}`);
        /** @type {[string, string]} */
        const hours = [t('In hours'), many(Math.floor(Math.abs(minutes) / 60), 'One hour', '{n} hours')];
        const [from, to] = goal < today ? [goal, today] : [today, goal];
        const lines = goal === today ? [hours] : [...counted(from, to), hours, /** @type {[string, string]} */ ([t('That day is a'), dayText(goal, { weekday: 'long' })])];
        const length = goal === today ? hours[1] : spoken(calendarParts(from, to));
        return answer(lines, minutes < 0 ? t`${length} ago` : length, pinned);
      } }),
      age: () => ({ fields: [day(t('Date of birth, or any other beginning'), 'born', true)], result: () => {
        const born = chosen.born;
        if (!born) return soft(t('Choose a day, and see how old somebody or something is.'));
        if (born > today) return soft(t('Choose a day that is not in the future.'));
        const next = nextYearly(born, today);
        const turns = Number(next.slice(0, 4)) - Number(born.slice(0, 4));
        const wait = daysBetween(today, next);
        return answer([...counted(born, today).slice(0, 2), [t('It was a'), dayText(born, { weekday: 'long' })], [t('Next anniversary'), wait ? t`${dayText(next)}, in ${daysText(wait)}` : t('Today')], [t('That will be'), many(turns, 'One year', '{n} years')]], spoken(calendarParts(born, today)),
          h('div', { class: 'row' }, button({ label: t('Pin the anniversary'), icon: 'pin', onClick: () => pin({ day: born, yearly: true }) })));
      } }),
      between: () => ({ fields: [day(t('From'), 'from', true), day(t('To'), 'to')], result: () => {
        const [from, to] = [chosen.from, chosen.to].sort();
        if (!from) return soft(t('Choose two days.'));
        return answer(counted(from, to), spoken(calendarParts(from, to)), soft(t('The first day does not count, and the last one does.')));
      } }),
      add: () => {
        const count = host.textField({ label: t('How many?'), value: chosen.count, inputMode: 'numeric', maxLength: 6 });
        count.input.addEventListener('input', () => { chosen.count = count.input.value; show(); });
        return { fields: [day(t('From'), 'start', true), host.choiceField({ label: t('Direction'), value: chosen.way, options: [['later', t('Later')], ['earlier', t('Earlier')]], onChange: value => { chosen.way = value; show(); } }), count.element,
          host.choiceField({ label: t('Counted in'), value: chosen.unit, options: [['days', t('Days')], ['weeks', t('Weeks')], ['months', t('Months')], ['years', t('Years')]], onChange: value => { chosen.unit = value; show(); } })], result: () => {
          const start = chosen.start || today, times = /^\d{1,6}$/.test(chosen.count.trim()) ? Number(chosen.count) * (chosen.way === 'later' ? 1 : -1) : NaN;
          if (Number.isNaN(times)) return soft(t('Enter a whole number.'));
          const years = Math.abs(times) / { days: 365, weeks: 52, months: 12, years: 1 }[/** @type {'days'} */ (chosen.unit)];
          const end = years > MOST ? '' : chosen.unit === 'days' ? addDays(start, times) : chosen.unit === 'weeks' ? addDays(start, times * 7) : addMonths(start, times * (chosen.unit === 'years' ? 12 : 1));
          if (!isDay(end) || end < '0100') return soft(t('That is too far away.'));
          const wait = daysBetween(today, end);
          return answer([[t('Seen from today'), wait === 0 ? t('Today') : wait > 0 ? t`In ${daysText(wait)}` : t`${daysText(-wait)} ago`]], dayText(end), h('div', { class: 'row' }, wait > 0 && button({ label: t('Pin as countdown'), icon: 'pin', onClick: () => pin({ day: end }) }), h('a', { class: 'button', href: `#/calendar/day/${end}` }, icon('calendar-days'), t('Open in the calendar'))));
        } };
      },
    };
  };

  const result = h('div', { class: 'stack fill', role: 'status' });
  let show = () => {};

  /** @param {Countdown} one @param {string} today */
  const countdown = (one, today) => {
    const goal = one.yearly ? nextYearly(one.day, today) : one.day;
    const wait = daysBetween(today, goal);
    return h('li', {}, h('button', { type: 'button', class: 'ca-count', on: { click: () => { void pin(one); } } }, h('strong', { class: 'any-name' }, one.name), h('span', { class: 'ca-count-days' }, wait === 0 ? t('Today') : wait > 0 ? daysText(wait) : t`${daysText(-wait)} ago`),
      h('span', { class: 'soft small' }, dayText(goal, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }), one.yearly && Number(goal.slice(0, 4)) > Number(one.day.slice(0, 4)) && ` · ${many(Number(goal.slice(0, 4)) - Number(one.day.slice(0, 4)), 'One year', '{n} years')}`)));
  };

  /** @param {State} state */
  const draw = state => {
    const soonest = (/** @type {Countdown} */ one) => { const wait = daysBetween(state.today, one.yearly ? nextYearly(one.day, state.today) : one.day); return wait < 0 ? 1e7 - wait : wait; };
    const made = tools(state)[tool]();
    show = () => fill(result, made.result());
    show();
    fill(element, h('div', { class: 'choice', role: 'group', 'aria-label': t('What to work out') }, TOOLS.map(([name, label, sign]) => h('button', { type: 'button', 'aria-current': name === tool ? 'page' : null, on: { click: () => host.go(`dates/${name}`) } }, icon(sign), label))),
      h('section', { class: 'card stack fill' }, h('div', { class: 'ca-fields' }, made.fields), result),
      state.countdowns.length > 0 && h('section', { class: 'stack stack-tight fill' }, h('h2', {}, t('Countdowns')), h('ul', { class: 'ca-counts' }, [...state.countdowns].sort((a, b) => soonest(a) - soonest(b)).map(one => countdown(one, state.today)))));
  };

  let drawn = '';
  const live = host.live(() => host.api('countdowns'), state => {
    // Something else in the calendar may have changed. Then nobody loses the field in which they are typing.
    const next = JSON.stringify([state.today, state.countdowns]);
    if (next === drawn) return;
    drawn = next;
    draw(/** @type {State} */ (state));
  });
  return { element, show: async (/** @type {string} */ rest) => {
    const next = TOOLS.some(([name]) => name === rest) ? rest : tool;
    const known = live.value();
    const moved = !!known && next !== tool;
    tool = next;
    if (known) draw(/** @type {State} */ (known)); else host.showLoading(element);
    if (moved) host.focusElement(/** @type {HTMLElement} */ (element.querySelector('[aria-current="page"]')));
    await live.reload();
  } };
}
