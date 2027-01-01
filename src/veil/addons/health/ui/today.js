/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One day: what somebody drank, how they are, and their habits.

import { many, t } from '../../kit/i18n.js';
import { measureDialog } from './body.js';
import { habitRow } from './habits.js';
import { FACES, MOODS, formDialog, iconField, keepingFocus, nameOf, numberField, sign, sleepText, valueText } from './parts.js';

/** @typedef {{ id: number, name: string, amount: number, icon: string }} Cup */
/** @typedef {import('./parts.js').Basics & { day: string, values: import('./parts.js').Value[], marks: Record<string, number>, note: string, goal: number, cups: Cup[], streak: { now: number, longest: number, reached: number }, newest: Record<string, import('./parts.js').Value>, habits: import('./parts.js').Habit[] }} State */

const HALF = 0.5;
const USUAL_SLEEP = 7.5;

/** A ring that fills up. @param {Document} page @param {number} part */
function ring(page, part) {
  const make = (/** @type {string} */ name, /** @type {Record<string, string>} */ given) => { const made = page.createElementNS('http://www.w3.org/2000/svg', name); Object.entries(given).forEach(([key, value]) => made.setAttribute(key, value)); return made; };
  const picture = make('svg', { viewBox: '0 0 120 120', class: 'hl-ring', 'aria-hidden': 'true' });
  const round = { cx: '60', cy: '60', r: '52', pathLength: '100' };
  picture.append(make('circle', { ...round, class: 'hl-ring-track' }));
  if (part > 0) picture.append(make('circle', { ...round, class: 'hl-ring-part', 'stroke-dasharray': `${Math.min(100, part * 100)} 100` }));
  return picture;
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createToday(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  const place = h('div', { class: 'stack fill' });
  let day = '';
  /** What is typed into the note stays there while the rest is drawn again. */
  let note = host.textField({ label: t('Note'), multiline: true, maxLength: 1000 });
  let kept = '';
  const saveNote = button({ label: t('Save the note'), onClick: async () => {
    const text = note.input.value;
    if (await host.attempt(() => host.api('check-in', { day: live.value().day, note: text }))) { kept = text.trim(); saveNote.hidden = true; host.toast(t('Saved.')); }
  } });
  const noteField = h('div', { class: 'stack stack-tight fill' });
  /** @param {string} text */
  const newNote = text => {
    note = host.textField({ label: t('Note'), help: t('What was good, what was hard, or anything else.'), multiline: true, maxLength: 1000, value: text });
    kept = text;
    saveNote.hidden = true;
    note.input.addEventListener('input', () => { saveNote.hidden = note.input.value.trim() === kept; });
    fill(noteField, note.element, h('div', { class: 'row' }, saveNote));
  };

  /** @param {string} path @param {Record<string, unknown>} data */
  const send = async (path, data) => { if (await host.attempt(() => host.api(path, data))) await live.reload(); };

  /** @param {State} state */
  const water = state => {
    const drinks = state.values.filter(one => one.what === 'water');
    const sum = drinks.reduce((all, one) => all + one.value, 0);
    const now = state.day === state.today;
    const add = async (/** @type {number} */ amount) => {
      const before = sum;
      if (!await host.attempt(() => host.api('add', { what: 'water', value: amount, day: state.day, ...(now ? {} : { time: '12:00' }) }))) return;
      if (before < state.goal && before + amount >= state.goal) host.toast(t('Goal reached. Well done.'));
      await live.reload();
    };
    const left = state.goal - sum;
    const said = `${valueText(state, 'water', sum)} ${t`of ${valueText(state, 'water', state.goal)}`}`;
    const word = left > 0 ? t`${valueText(state, 'water', left)} left` : t('Goal reached');
    return h('section', { class: 'card stack fill', 'aria-label': t('Water') }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Water')), button({ label: t('Goal and cups'), icon: 'sliders-horizontal', kind: 'quiet', onClick: () => cupsDialog(state) })),
      h('div', { class: 'hl-water' }, h('div', { class: 'hl-round', role: 'img', 'aria-label': `${said}. ${word}.` }, ring(document, sum / state.goal), h('span', { class: 'hl-round-text', 'aria-hidden': 'true' }, h('strong', {}, valueText(state, 'water', sum)), h('span', { class: 'small soft' }, t`of ${valueText(state, 'water', state.goal)}`))),
        h('div', { class: 'stack stack-tight hl-cups' }, h('p', { role: 'status' }, word), h('div', { class: 'row' }, state.cups.map((cup, index) => h('button', { type: 'button', class: 'button hl-cup', data: { row: `cup-${index}`, ...(index ? {} : { first: '' }) }, on: { click: () => { void add(cup.amount); } } }, icon(cup.icon), h('span', { class: 'hl-two' }, h('span', { class: 'any-name' }, cup.name), h('span', { class: 'small soft' }, valueText(state, 'water', cup.amount)))))),
          h('div', { class: 'row' }, button({ label: t('Another amount'), icon: 'plus', onClick: async () => { if (await measureDialog(host, state, 'water', { day: state.day })) await live.reload(); } })),
          state.streak.now > 1 && h('p', { class: 'row' }, icon('flame'), t`${many(state.streak.now, 'One day', '{n} days')} in a row with enough water`))),
      drinks.length > 0 && h('details', { class: 'hl-more' }, h('summary', {}, many(drinks.length, 'One drink', '{n} drinks')), h('ul', { class: 'list' }, drinks.map(one => h('li', {}, h('span', { class: 'grow' }, `${host.days.timeText(one.time)} · ${valueText(state, 'water', one.value)}`), button({ label: t`Delete the drink of ${host.days.timeText(one.time)}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => send('remove', { id: one.id }) }))))));
  };

  /** @param {State} state */
  const cupsDialog = async state => {
    const goal = numberField(host, state, { what: 'water', label: t('Goal of a day'), value: state.goal, first: true, help: t('What is right for you depends on your body, the weather and what you do. If you are not sure, ask your doctor.') });
    /** @type {{ element: HTMLElement, read: () => { name: string, amount: number | null, icon: string } }[]} */
    let rows = [];
    const list = h('div', { class: 'stack fill' });
    const more = button({ label: t('Add a cup'), icon: 'plus', onClick: () => { rows.push(cupRow({ id: 0, name: '', amount: 250, icon: 'coffee' })); draw(); rows.at(-1)?.element.querySelector('input')?.focus(); } });
    const draw = () => { fill(list, rows.map(row => row.element)); more.hidden = rows.length >= 12; };
    /** @param {Cup} cup */
    const cupRow = cup => {
      const name = host.textField({ label: t('Name'), value: cup.name, maxLength: 60 });
      const amount = numberField(host, state, { what: 'water', label: t('Holds'), value: cup.amount });
      const row = { element: h('div', { class: 'hl-row' }, name.element, amount.element, button({ label: t`Remove ${cup.name || t('this cup')}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { rows = rows.filter(other => other !== row); draw(); more.focus(); } })), read: () => ({ name: name.input.value, amount: amount.read(), icon: cup.icon }) };
      return row;
    };
    rows = state.cups.map(cupRow);
    draw();
    const saved = await formDialog(host, { title: t('Goal and cups'), fields: [goal.element, h('h3', {}, t('Your cups')), list, h('div', { class: 'row' }, more)], path: 'cups', read: () => {
      if (goal.read() === null) return t('Enter the goal as a number.');
      const cups = rows.map(row => row.read());
      if (cups.some(cup => cup.amount === null)) return t('Enter how much each cup holds.');
      wanted = /** @type {number} */ (goal.read());
      return { cups: cups.map(cup => ({ ...cup, amount: Math.round(/** @type {number} */ (cup.amount)) })) };
    } });
    if (saved && Math.round(wanted) !== Math.round(state.goal)) await host.attempt(() => host.api('goal', { what: 'water', low: Math.round(wanted) }));
    if (saved) await live.reload();
  };
  let wanted = 0;

  /** Five steps to choose from. A second tap takes the choice back. @param {State} state @param {string} what @param {string} label @param {(index: number) => { icon?: string, word: string }} step */
  const scale = (state, what, label, step) => h('div', { class: 'hl-mark' }, h('span', { class: 'label', id: `hl-${what}` }, label), h('div', { class: 'hl-scale', role: 'group', 'aria-labelledby': `hl-${what}` }, [1, 2, 3, 4, 5].map(value => {
    const { icon: name, word } = step(value - 1);
    return h('button', { type: 'button', class: 'hl-step', 'aria-label': word, title: word, 'aria-pressed': String(state.marks[what] === value), data: { row: `${what}-${value}` }, on: { click: () => { void send('check-in', { day: state.day, marks: { [what]: state.marks[what] === value ? null : value } }); } } }, name ? icon(name) : h('span', {}, String(value)));
  })), h('span', { class: 'small soft hl-word' }, state.marks[what] ? step(state.marks[what] - 1).word : t('Not yet')));

  /** @param {State} state */
  const sleep = state => {
    const hours = state.marks.sleep;
    const change = (/** @type {number} */ by) => send('check-in', { day: state.day, marks: { sleep: Math.max(0, Math.min(24, hours === undefined ? USUAL_SLEEP : hours + by)) } });
    return h('div', { class: 'hl-mark' }, h('span', { class: 'label' }, t('Sleep')), h('div', { class: 'row' },
      h('button', { type: 'button', class: 'button icon-only', 'aria-label': t('30 minutes less'), disabled: hours === 0, data: { row: 'sleep-less' }, on: { click: () => { void change(-HALF); } } }, icon('minus')), h('strong', { class: 'hl-hours', role: 'status' }, hours === undefined ? '–' : sleepText(hours)),
      h('button', { type: 'button', class: 'button icon-only', 'aria-label': t('30 minutes more'), disabled: hours === 24, data: { row: 'sleep-more' }, on: { click: () => { void change(HALF); } } }, icon('plus'))), hours === undefined ? h('span', { class: 'small soft hl-word' }, t('Not yet')) : button({ label: t('Take back'), kind: 'quiet', onClick: () => send('check-in', { day: state.day, marks: { sleep: null } }) }));
  };

  /** @param {State} state @param {import('./parts.js').Tracker} tracker */
  const own = (state, tracker) => {
    const value = state.marks[tracker.what];
    if (tracker.kind === 'scale') return scale(state, tracker.what, tracker.name, index => ({ word: t`${index + 1} of 5` }));
    if (tracker.kind === 'yes') return h('div', { class: 'hl-mark' }, h('span', { class: 'label any-name', id: `hl-${tracker.what}` }, tracker.name), h('div', { class: 'choice', role: 'group', 'aria-labelledby': `hl-${tracker.what}` }, [[1, t('Yes')], [0, t('No')]].map(([answer, word]) => h('button', { type: 'button', 'aria-pressed': String(value === answer), data: { row: `${tracker.what}-${answer}` }, on: { click: () => { void send('check-in', { day: state.day, marks: { [tracker.what]: value === answer ? null : answer } }); } } }, word))));
    return h('div', { class: 'hl-mark' }, h('span', { class: 'label any-name' }, tracker.name), h('button', { type: 'button', class: 'button', data: { row: tracker.what }, 'aria-label': t`${tracker.name}: ${value === undefined ? t('not yet') : valueText(state, tracker.what, value)}. Change`, on: { click: async () => {
      const field = numberField(host, state, { what: tracker.what, value: value ?? null, first: true });
      if (await formDialog(host, { title: tracker.name, fields: [field.element], path: 'check-in', read: () => (field.input.value.trim() && field.read() === null ? t('Enter a number.') : { day: state.day, marks: { [tracker.what]: field.read() } }) })) await live.reload();
    } } }, icon('pencil'), value === undefined ? t('Add entry') : valueText(state, tracker.what, value)));
  };

  /** @param {State} state */
  const draw = state => {
    const { addDays, dayText } = host.days;
    const now = state.day === state.today;
    const shown = now ? t('Today') : dayText(state.day, { weekday: 'short', day: 'numeric', month: 'short', ...(state.day.slice(0, 4) === state.today.slice(0, 4) ? {} : { year: 'numeric' }) });
    const go = (/** @type {string} */ to) => host.go(to === state.today ? 'today' : `day/${to}`);
    const weight = state.newest.weight;
    const today = state.values.filter(one => one.what !== 'water');
    fill(place, h('div', { class: 'row hl-days' }, h('button', { type: 'button', class: 'button icon-only', 'aria-label': t('The day before'), data: { row: 'before' }, on: { click: () => go(addDays(state.day, -1)) } }, icon('chevron-left')), h('button', { type: 'button', class: 'button quiet', 'aria-label': t`${shown}. Choose a day`, data: { row: 'day' }, on: { click: async () => { const chosen = await host.askDay({ title: t('Choose a day'), value: state.day, today: state.today }); if (chosen) go(chosen > state.today ? state.today : chosen); } } }, h('strong', {}, shown)), h('button', { type: 'button', class: 'button icon-only', 'aria-label': t('The day after'), disabled: now, data: { row: 'after' }, on: { click: () => go(addDays(state.day, 1)) } }, icon('chevron-right'))),
      water(state),
      h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, now ? t('How are you?') : t('How was this day?')), button({ label: t('Custom trackers'), icon: 'sliders-horizontal', kind: 'quiet', onClick: () => trackersDialog(state) })),
        h('div', { class: 'hl-marks' }, sleep(state), scale(state, 'mood', t('Mood'), index => ({ icon: FACES[index], word: MOODS[index] })), scale(state, 'energy', t('Energy'), index => ({ word: t`${index + 1} of 5` })), state.trackers.filter(one => !one.archived || state.marks[one.what] !== undefined).map(one => own(state, one))), noteField),
      h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Body')), button({ label: t('Write down your weight'), icon: 'plus', onClick: async () => { if (await measureDialog(host, state, 'weight', { day: state.day })) await live.reload(); } })),
        today.length ? h('ul', { class: 'list' }, today.map(one => h('li', {}, sign(host, nameOf(state, one.what).icon), h('span', { class: 'grow' }, `${nameOf(state, one.what).label}: ${valueText(state, one.what, one.value, one.second)}`), h('span', { class: 'soft small' }, host.days.timeText(one.time))))) : h('p', { class: 'soft' }, weight ? t`Last weight: ${valueText(state, 'weight', weight.value)}, ${dayText(weight.day, { day: 'numeric', month: 'long' })}` : t('Nothing on this day.'))),
      now && state.habits.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('Habits')), h('ul', { class: 'list hl-list' }, state.habits.map(habit => habitRow(host, state, habit, () => live.reload())))),
      now && h('div', { class: 'row' }, h('a', { class: 'button', href: '#/health/tips' }, icon('lightbulb'), t('Tips for you'))));
  };

  /** @param {State} state */
  const trackersDialog = async state => {
    const options = [...state.trackers.map(one => ({ value: String(one.id), label: one.name, icon: one.icon, note: one.archived ? t('Archive') : '' })), { value: 'new', label: t('Add a tracker'), icon: 'plus' }];
    const chosen = state.trackers.length ? await host.choose(t('Custom trackers'), options) : 'new';
    if (chosen === undefined) return;
    if (await trackerDialog(host, state, state.trackers.find(one => String(one.id) === chosen))) await live.reload();
  };

  fill(element, place);
  const live = host.live(() => host.api(`day${day ? `?day=${day}` : ''}`), state => keepingFocus(element, () => {
    const now = /** @type {State} */ (state);
    if (element.dataset.day !== now.day || (saveNote.hidden && now.note !== kept)) { element.dataset.day = now.day; newNote(now.note); }
    draw(now);
  }));
  return { element, show: rest => { day = /^\d{4}-\d\d-\d\d$/.test(rest) ? rest : ''; if (!live.value()) host.showLoading(place); return live.reload(); } };
}

/** Something of one's own to write down each day. @param {import('./parts.js').Host} host @param {import('./parts.js').Basics} basics @param {import('./parts.js').Tracker} [tracker] */
async function trackerDialog(host, basics, tracker) {
  const name = host.textField({ label: t('Name'), value: tracker?.name || '', first: true, maxLength: 60, placeholder: t('Such as steps, reading or headache') });
  let kind = tracker?.kind || 'scale';
  const unit = host.textField({ label: t('Unit (optional)'), value: tracker?.unit || '', maxLength: 12, placeholder: t('Such as pages') });
  const kinds = host.choiceField({ label: t('What to write down'), value: kind, options: [['scale', t('1 to 5')], ['number', t('A number')], ['yes', t('Yes or no')]], onChange: next => { kind = /** @type {typeof kind} */ (next); unit.element.hidden = kind !== 'number'; } });
  unit.element.hidden = kind !== 'number';
  const look = iconField(host, basics.icons, tracker?.icon || 'star');
  const colour = host.colourField({ label: t('Color'), value: tracker?.colour || 'teal' });
  const away = host.switchField({ label: t('Archive'), help: t('It is no longer asked for. What you wrote down stays.'), checked: tracker?.archived || false });
  return formDialog(host, {
    title: tracker ? t('Change the tracker') : t('Add a tracker'), fields: [name.element, tracker ? null : kinds, unit.element, look.element, colour.element, tracker && away.element], path: 'tracker/save',
    read: () => ({ id: tracker?.id, name: name.input.value, kind, unit: unit.input.value, icon: look.read(), colour: colour.read(), archived: away.input.checked }),
    remove: tracker && { path: 'tracker/remove', id: tracker.id, title: t`Delete “${tracker.name}”?`, text: t('Everything that you wrote down for it is deleted as well. To keep it, put the tracker away instead.') },
  });
}
