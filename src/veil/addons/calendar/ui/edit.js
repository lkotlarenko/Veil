/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The form for a new event, or for one that changes.

import { t } from '../../kit/i18n.js';
import { askScope } from './event.js';
import { TIMED, WHOLE, describeReminder, describeRule, isPlain, placeText, weekdayOf, weekdays } from './parts.js';

const MOST_REMINDERS = 5;
/** @type {Record<string, string>} */
const STEPS = { daily: 'days', weekly: 'weeks', monthly: 'months', yearly: 'years' };

/** @param {import('./parts.js').Host} host @param {() => void} leave @param {(day: string) => void} done */
export function createEdit(host, leave, done) {
  const { h, fill, button, icon, days } = host;
  const element = h('div', { class: 'stack fill' });

  /** @param {Partial<import('./parts.js').Detail> & { start: string, finish: string, all_day: boolean, calendar: number }} event @param {import('./parts.js').Calendar[]} calendars @param {string} today */
  const draw = (event, calendars, today) => {
    const title = host.textField({ label: t('Title'), value: event.title || '', maxLength: 500, first: true, autocapitalize: 'sentences' });
    const place = host.textField({ label: t('Place'), value: event.place || '', maxLength: 500, autocapitalize: 'sentences' });
    const note = host.textField({ label: t('Notes'), value: event.note || '', multiline: true, maxLength: 20000, autocapitalize: 'sentences' });

    // --- When ---
    let whole = event.all_day;
    const [fromTime, untilTime] = whole ? ['09:00', '10:00'] : [event.start.slice(11), event.finish.slice(11)];
    /** Move the end together with the beginning. @param {string} oldDay @param {string} oldTime */
    const follow = (oldDay, oldTime) => {
      const long = days.daysBetween(oldDay, untilDay.read()) * 1440 + (whole ? 0 : days.minutesOf(until.read()) - days.minutesOf(oldTime));
      const end = (whole ? 0 : days.minutesOf(from.read())) + long;
      untilDay.set(days.addDays(fromDay.read(), Math.floor(end / 1440)));
      if (!whole) until.set(days.timeOf(((end % 1440) + 1440) % 1440));
    };
    let [day, time] = [event.start.slice(0, 10), fromTime];
    const moved = () => {
      follow(day, time);
      if (weekly.size === 1 && weekly.has(weekdayOf(host, day))) { weekly.clear(); weekly.add(weekdayOf(host, fromDay.read())); drawWeek(); }
      [day, time] = [fromDay.read(), from.read()];
      drawMonthly();
    };
    const fromDay = host.dayField({ label: t('Begins'), value: day, today, onChange: moved });
    const from = host.timeField({ label: t('At'), value: fromTime, onChange: moved });
    const untilDay = host.dayField({ label: t('Ends'), value: event.finish.slice(0, 10), today });
    const until = host.timeField({ label: t('Until'), value: untilTime });
    const times = h('div', { class: 'ca-pair' }, fromDay.element, from.element, untilDay.element, until.element);
    const showTimes = () => { from.element.hidden = until.element.hidden = whole; };
    const wholeDay = host.switchField({ label: t('All day'), checked: whole, onChange: on => { whole = on; if (reminders.length) reminders = [on ? 900 : 15]; showTimes(); drawReminders(); } });
    showTimes();

    // --- Repeats ---
    const rule = event.rule || null;
    const plain = !rule || isPlain(rule, event.start);
    let rhythm = !rule ? 'never' : plain ? rule.freq : 'same';
    /** @type {Set<number>} */
    const weekly = new Set(plain && rule?.freq === 'weekly' && rule.days.length ? rule.days.map(([, item]) => item) : [weekdayOf(host, day)]);
    const every = host.textField({ label: t('Interval'), type: 'number', inputMode: 'numeric', steps: true, min: 1, max: 999, value: rule?.interval || 1 });
    const [short, long] = [weekdays(host, 'short'), weekdays(host, 'long')];
    const week = h('div', { class: 'field' }, h('span', { class: 'label' }, t('On these days')));
    const drawWeek = () => fill(week, h('span', { class: 'label' }, t('On these days')), h('div', { class: 'choice', role: 'group', 'aria-label': t('Days of the week') }, short.map((label, index) => h('button', { type: 'button', 'aria-pressed': weekly.has(index + 1), 'aria-label': long[index], on: { click: (/** @type {MouseEvent} */ press) => {
      if (weekly.has(index + 1)) weekly.delete(index + 1); else weekly.add(index + 1);
      /** @type {HTMLElement} */ (press.currentTarget).setAttribute('aria-pressed', String(weekly.has(index + 1)));
    } } }, label))));
    drawWeek();
    /** @type {string} */
    let monthly = rule?.freq === 'monthly' && plain ? (rule.days.length ? (rule.days[0][0] < 0 ? 'back' : 'place') : rule.month_days[0] === -1 ? 'last' : 'day') : 'day';
    const month = h('div');
    /** How a month can repeat, for the day at which it begins. */
    const drawMonthly = () => {
      const number = Number(day.slice(8));
      const length = Number(days.addDays(days.addMonths(`${day.slice(0, 8)}01`, 1), -1).slice(8));
      const at = Math.ceil(number / 7);
      const weekday = weekdayOf(host, day);
      /** @type {[string, string][]} */
      const options = [['day', t`On day ${number}`]];
      if (at < 5) options.push(['place', t`On the ${placeText(host, [at, weekday])}`]);
      if (number > length - 7) options.push(['back', t`On the ${placeText(host, [-1, weekday])}`]);
      if (number === length) options.push(['last', t('On the last day')]);
      if (!options.some(([key]) => key === monthly)) monthly = 'day';
      fill(month, host.choiceField({ label: t('On which day'), options, value: monthly, onChange: next => { monthly = next; } }));
    };
    drawMonthly();
    let end = rule?.count ? 'count' : rule?.until ? 'until' : 'never';
    const last = host.dayField({ label: t('Last day'), value: rule?.until || days.addMonths(day, 3), today });
    const count = host.textField({ label: t('Number of times'), type: 'number', inputMode: 'numeric', steps: true, min: 1, max: 1000, value: rule?.count || 10 });
    const ends = host.choiceField({ label: t('Ends'), options: [['never', t('Never')], ['until', t('On a day')], ['count', t('After a number of times')]], value: end, onChange: next => { end = next; showRhythm(); } });
    const unit = h('span', { class: 'soft small' });
    every.element.append(unit);
    const details = h('div', { class: 'stack fill' }, every.element, week, month, ends, last.element, count.element);
    const kept = h('p', { class: 'soft' }, rule && !plain ? `${describeRule(host, rule, event.start)}.` : '');
    const showRhythm = () => {
      details.hidden = rhythm === 'never' || rhythm === 'same';
      kept.hidden = rhythm !== 'same';
      week.hidden = rhythm !== 'weekly';
      month.hidden = rhythm !== 'monthly';
      last.element.hidden = end !== 'until';
      count.element.hidden = end !== 'count';
      fill(unit, t`in ${STEPS[rhythm] || ''}. 1 is every one, 2 is every other one.`);
    };
    const rhythms = host.choiceField({ label: t('Repeats'), options: [...(plain ? [] : [/** @type {[string, string]} */ (['same', t('As before')])]), ['never', t('Never')], ['daily', t('Daily')], ['weekly', t('Weekly')], ['monthly', t('Monthly')], ['yearly', t('Yearly')]], value: rhythm, onChange: next => { rhythm = next; showRhythm(); } });
    showRhythm();
    const readRule = () => (rhythm === 'never' ? null : rhythm === 'same' ? rule : {
      freq: rhythm, interval: Number(every.input.value) || 0, until: end === 'until' ? last.read() : '', count: end === 'count' ? Number(count.input.value) || 0 : 0, week_start: rule?.week_start || 1,
      days: rhythm === 'weekly' ? [...weekly].map(item => [0, item]) : rhythm === 'monthly' && monthly === 'place' ? [[Math.ceil(Number(day.slice(8)) / 7), weekdayOf(host, day)]] : rhythm === 'monthly' && monthly === 'back' ? [[-1, weekdayOf(host, day)]] : [],
      month_days: rhythm === 'monthly' && monthly === 'last' ? [-1] : [],
    });

    // --- Reminders ---
    let reminders = [...event.reminders || []];
    const listed = h('ul', { class: 'list ca-reminders' });
    const add = button({ label: t('Add a reminder'), icon: 'bell', onClick: async () => {
      const chosen = await host.choose(t('Remind me'), (whole ? WHOLE : TIMED).filter(minutes => !reminders.includes(minutes)).map(minutes => ({ value: minutes, label: describeReminder(host, minutes, whole) })));
      if (chosen === undefined) return;
      reminders = [...reminders, chosen].sort((one, other) => one - other);
      drawReminders();
    } });
    const drawReminders = () => {
      fill(listed, reminders.map(minutes => h('li', {}, icon('bell'), h('span', { class: 'grow' }, describeReminder(host, minutes, whole)), button({ label: t('Remove'), icon: 'x', iconOnly: true, kind: 'quiet', about: describeReminder(host, minutes, whole), onClick: () => { reminders = reminders.filter(item => item !== minutes); drawReminders(); host.focusElement(add); } }))));
      listed.hidden = !reminders.length;
      add.hidden = reminders.length >= MOST_REMINDERS;
    };
    drawReminders();

    // --- The calendar ---
    let calendar = calendars.find(item => item.id === event.calendar) || calendars[0];
    const name = h('span', { class: 'any-name' });
    const sign = h('span', { class: 'dot' });
    const drawCalendar = () => { fill(name, calendar.name); sign.className = `dot tag-${calendar.colour}`; };
    drawCalendar();
    const pick = h('button', { type: 'button', class: 'button when-field', 'aria-label': t('Calendar'), on: { click: async () => {
      const chosen = await host.choose(t('Calendar'), calendars.map(item => ({ value: item.id, label: item.name, sign: h('span', { class: `dot tag-${item.colour}` }) })), calendar.id);
      calendar = calendars.find(item => item.id === chosen) || calendar;
      drawCalendar();
    } } }, sign, name);
    const calendarField = h('div', { class: 'field' }, h('span', { class: 'label' }, t('Calendar')), pick);
    calendarField.hidden = calendars.length < 2 || !!event.single;

    const problem = h('p', { class: 'problem', role: 'alert' });
    const save = button({ label: t('Save'), type: 'submit', kind: 'primary' });
    /** @param {string} label @param {...import('../../../web/static/kit/dom.js').Child} parts */
    const part = (label, ...parts) => h('section', { class: 'card stack fill' }, h('h2', {}, label), ...parts);
    const before = JSON.stringify(readRule());
    fill(element, h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ submit) => {
      submit.preventDefault();
      fill(problem);
      const chosen = readRule();
      if (chosen && rhythm === 'weekly' && !weekly.size) { fill(problem, t('Choose at least one day of the week.')); return; }
      const changed = JSON.stringify(chosen) !== before;
      let scope = 'all';
      if (event.id && event.repeats && !event.single) {
        const answer = await askScope(host, t('Which ones do you want to change?'), !changed);
        if (!answer) return;
        scope = answer;
      }
      save.disabled = true;
      try {
        const { event: saved } = await host.api('save', {
          ...(event.id ? { id: event.id, moment: event.moment, scope } : {}), calendar: calendar.id, title: title.input.value, place: place.input.value, note: note.input.value, all_day: whole,
          start: whole ? fromDay.read() : `${fromDay.read()}T${from.read()}`, finish: whole ? untilDay.read() : `${untilDay.read()}T${until.read()}`, rule: event.single ? null : chosen, reminders,
        });
        host.toast(t('Saved.'));
        done(saved.start.slice(0, 10));
      } catch (error) { fill(problem, host.explain(error)); } finally { save.disabled = false; }
    } } },
    part(t('What'), title.element, place.element, note.element, calendarField),
    part(t('When'), wholeDay.element, times, !event.single && rhythms, !event.single && kept, !event.single && details),
    part(t('Reminders'), listed, h('div', {}, add), h('p', { class: 'soft small' }, t('Notifications have to be on in the settings of Veil.'))),
    problem, h('div', { class: 'row' }, save, button({ label: t('Cancel'), onClick: leave }))));
  };

  return { element, show: async (/** @type {string} */ rest) => {
    host.showLoading(element);
    try {
      const [first = '', ...more] = rest.split('/');
      const { calendars, today, now } = await host.api('state');
      const own = calendars.filter((/** @type {import('./parts.js').Calendar} */ item) => item.writable);
      if (!own.length) {
        fill(element, host.emptyState({ icon: 'calendar-plus', title: t('No calendar to write in'), text: t('All your calendars can only be read. Add one of your own first.'), action: { label: t('Calendars'), run: () => host.go('calendars') } }));
        return;
      }
      if (first === 'new') {
        const [wanted = '', at = ''] = more;
        const day = days.isDay(wanted) ? wanted : today;
        const hour = days.readTime(at) || days.timeOf(Math.min(23, Number(now.slice(11, 13)) + 1) * 60);
        const [start, finish] = [`${day}T${hour}`, days.minutesOf(hour) >= 1380 ? `${days.addDays(day, 1)}T00:${hour.slice(3)}` : `${day}T${days.timeOf(days.minutesOf(hour) + 60)}`];
        draw({ start, finish, all_day: false, calendar: own[0].id }, own, today);
      } else {
        const { event } = await host.api(`event/${Number(first) || 0}?at=${encodeURIComponent(more.join('/'))}`);
        draw(event, own, today);
      }
    } catch (error) { fill(element, host.emptyState({ icon: 'calendar-days', title: t('This event cannot be opened'), text: host.explain(error), action: { label: t('Back'), run: leave } })); }
  } };
}
