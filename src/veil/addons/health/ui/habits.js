/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Staying away from something, or doing something every day. Starting again is no failure, and nothing here says that it is.

import { many, number, t } from '../../kit/i18n.js';
import { daysText, formDialog, iconField, keepingFocus, milestoneText, sign, whenField } from './parts.js';

/** @typedef {import('./parts.js').Habit} Habit */
/** @typedef {import('./parts.js').Basics & { habit: Habit, ticks: string[], runs: { id: number, began: string, ended: string, note: string, days: number }[], urges: { id: number, at: string, strength: number, trigger: string, note: string }[], urge_count: number, triggers: { name: string, count: number }[] }} State */

const STRENGTHS = [t('Barely there'), t('Light'), t('Clear'), t('Strong'), t('Very strong')];
const TRIGGERS = [t('Stress'), t('Boredom'), t('Loneliness'), t('Tiredness'), t('Company'), t('Celebration'), t('Habit')];

/** Today it is reached. @param {import('./parts.js').Basics} basics @param {Habit} habit */
const fresh = (basics, habit) => habit.days > 0 && (basics.milestones.includes(habit.days) || habit.days % 365 === 0);
/** @param {Habit} habit */
const about = habit => (habit.kind === 'build' ? (habit.today ? t('Done today') : t('Still open today')) : t`Next milestone: ${milestoneText(habit.next)}`);

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Basics} basics @param {Habit} habit @param {() => unknown} changed */
export function habitRow(host, basics, habit, changed) {
  const { h, icon } = host;
  return h('li', { class: 'hl-habit' }, h('a', { class: 'hl-link', href: `#/health/habit/${habit.id}`, data: { row: `habit-${habit.id}` } }, sign(host, habit.icon, habit.colour), h('span', { class: 'grow hl-two' }, h('strong', { class: 'any-name' }, habit.name), h('span', { class: 'soft small' }, about(habit))), h('strong', { class: 'hl-count' }, fresh(basics, habit) && habit.kind === 'quit' ? icon('party-popper') : null, daysText(habit.days))),
    habit.kind === 'build' && h('button', { type: 'button', class: 'button hl-tick', 'aria-pressed': String(habit.today), 'aria-label': habit.today ? t`${habit.name} is done today. Take it back` : t`${habit.name}: done today`, data: { row: `tick-${habit.id}` }, on: { click: async () => { if (await host.attempt(() => host.api('habit/tick', { id: habit.id, day: basics.today, done: !habit.today }))) await changed(); } } }, icon('check'), h('span', {}, t('Done'))));
}

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Basics} basics @param {Habit} [habit] */
async function habitDialog(host, basics, habit) {
  let kind = habit?.kind || 'quit';
  const name = host.textField({ label: t('Name'), value: habit?.name || '', first: true, maxLength: 60, placeholder: t('Such as smoking, sugar or stretching') });
  const warning = host.h('p', { class: 'soft small' }, t('Stopping alcohol or some medicines suddenly can be dangerous. Talk to a doctor first.'));
  const [day, time] = habit ? habit.began.split('T') : [basics.today, basics.now];
  const when = whenField(host, basics, { day, time });
  const since = host.h('div', { class: 'stack stack-tight fill' }, host.h('span', { class: 'label' }, t('Since when?')), when.element);
  const kinds = host.choiceField({ label: t('What is it about?'), value: kind, options: [['quit', t('Stay away from it')], ['build', t('Do it every day')]], onChange: next => { kind = /** @type {typeof kind} */ (next); since.hidden = warning.hidden = kind !== 'quit'; } });
  since.hidden = warning.hidden = kind !== 'quit';
  const reason = host.textField({ label: t('Why it matters to you (optional)'), multiline: true, maxLength: 2000, value: habit?.reason || '' });
  const helps = host.textField({ label: t('What helps you (optional)'), help: t('You see this again when it gets hard.'), multiline: true, maxLength: 2000, value: habit?.helps || '' });
  const look = iconField(host, basics.icons, habit?.icon || 'flame');
  const colour = host.colourField({ label: t('Color'), value: habit?.colour || 'teal' });
  const away = host.switchField({ label: t('Put away'), help: t('It is not shown on the first page any more. Everything about it stays.'), checked: habit?.archived || false });
  return formDialog(host, {
    title: habit ? t('Change the habit') : t('Add a habit'), path: 'habit/save', fields: [name.element, habit ? null : kinds, since, habit ? null : warning, reason.element, helps.element, look.element, colour.element, habit && away.element],
    read: () => ({ id: habit?.id, name: name.input.value, kind, ...(kind === 'quit' ? { began: `${when.day()}T${when.time()}` } : {}), reason: reason.input.value, helps: helps.input.value, icon: look.read(), colour: colour.read(), archived: away.input.checked }),
    remove: habit && { path: 'habit/remove', id: habit.id, title: t`Delete “${habit.name}”?`, text: t('All its days and notes are deleted as well. To keep them, put it away instead.') },
  });
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createHabits(host) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  /** @typedef {import('./parts.js').Basics & { habits: Habit[] }} All */
  const live = host.live(() => host.api('habits'), state => keepingFocus(element, () => draw(/** @type {All} */ (state))));
  const add = async (/** @type {All} */ state) => { if (await habitDialog(host, state)) await live.reload(); };
  /** @param {All} state */
  const draw = state => {
    if (!state.habits.length) {
      fill(element, host.emptyState({ icon: 'flame', title: t('One day at a time'), text: t('Stay away from something, or do something every day. Only you see this, unless you share it. If you start again, the days before still count.'), action: { label: t('Add a habit'), icon: 'plus', run: () => { void add(state); } } }));
      return;
    }
    const open = state.habits.filter(one => !one.archived);
    const old = state.habits.filter(one => one.archived);
    const row = (/** @type {Habit} */ habit) => habitRow(host, state, habit, () => live.reload());
    fill(element, h('div', { class: 'row' }, button({ label: t('Add a habit'), icon: 'plus', kind: 'primary', onClick: () => add(state) })), open.length > 0 && h('ul', { class: 'card list hl-list' }, open.map(row)), old.length > 0 && h('details', { class: 'card hl-more' }, h('summary', {}, t`Put away (${old.length})`), h('ul', { class: 'list hl-list' }, old.map(row))),
      h('p', { class: 'soft small' }, t('If it gets too much, talk to somebody: a friend, your doctor, or a helpline in your country. You do not have to do this alone.')));
  };
  return { element, show: () => { if (!live.value()) host.showLoading(element); return live.reload(); } };
}

/** One habit. @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createHabit(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  let id = '';

  /** @param {State} state */
  const craving = async state => {
    let strength = 3;
    let trigger = '';
    const known = [...new Set([...state.triggers.map(one => one.name), ...TRIGGERS])].slice(0, 10);
    const chips = known.map(name => h('button', { type: 'button', class: 'chip any-name', 'aria-pressed': 'false', on: { click: () => { trigger = trigger === name ? '' : name; other.input.value = ''; press(); } } }, name));
    const press = () => chips.forEach((chip, index) => { const now = known[index] === trigger; chip.setAttribute('aria-pressed', String(now)); chip.classList.toggle('chosen', now); });
    const other = host.textField({ label: t('Or something else'), maxLength: 60 });
    other.input.addEventListener('input', () => { trigger = other.input.value; press(); });
    const note = host.textField({ label: t('What did you do instead? (optional)'), multiline: true, maxLength: 1000 });
    if (await formDialog(host, {
      title: t('A craving'), about: t('It will pass. Most of them are over after a few minutes.'), path: 'urge', word: t('Write down'),
      fields: [state.habit.helps ? h('div', { class: 'hl-helps' }, h('strong', {}, t('What helps you')), h('p', { class: 'any-name hl-lines' }, state.habit.helps)) : null, host.choiceField({ label: t('How strong is it?'), value: '3', options: STRENGTHS.map((word, index) => [String(index + 1), word]), onChange: next => { strength = Number(next); } }),
        h('div', { class: 'field' }, h('span', { class: 'label', id: 'hl-triggers' }, t('What set it off? (optional)')), h('div', { class: 'chips', role: 'group', 'aria-labelledby': 'hl-triggers' }, chips)), other.element, note.element],
      read: () => ({ id: state.habit.id, strength, trigger, note: note.input.value }),
    })) { host.toast(t('Written down. You got this far.')); await live.reload(); }
  };

  /** @param {State} state */
  const again = async state => {
    const when = whenField(host, state);
    const note = host.textField({ label: t('What happened? (optional)'), help: t('It can help you the next time.'), multiline: true, maxLength: 1000 });
    if (await formDialog(host, {
      title: t('Start again'), about: state.habit.days > 0 ? t`You managed ${daysText(state.habit.days)}. Nobody takes them away from you: they stay in the list and in the sum.` : t('Every beginning counts.'), path: 'habit/again', word: t('Start again'),
      fields: [when.element, note.element], read: () => ({ id: state.habit.id, at: `${when.day()}T${when.time()}`, note: note.input.value }),
    })) await live.reload();
  };

  /** The last weeks, one square for each day. @param {State} state */
  const weeks = state => {
    const { addDays, dayText } = host.days;
    const done = new Set(state.ticks);
    const days = Array.from({ length: 28 }, (_, index) => addDays(state.today, index - 27));
    return h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('The last four weeks')), h('div', { class: 'hl-weeks', role: 'group', 'aria-label': t('Days on which you did it') }, days.map(day => {
      const said = dayText(day, { weekday: 'long', day: 'numeric', month: 'long' });
      return h('button', { type: 'button', class: 'hl-square', 'aria-pressed': String(done.has(day)), 'aria-label': said, title: said, data: { row: `day-${day}` }, on: { click: async () => { if (await host.attempt(() => host.api('habit/tick', { id: state.habit.id, day, done: !done.has(day) }))) await live.reload(); } } }, String(Number(day.slice(8))));
    })));
  };

  /** @param {State} state */
  const draw = state => {
    const { habit } = state;
    const quit = habit.kind === 'quit';
    const { dayText, timeText } = host.days;
    const long = (/** @type {string} */ moment) => dayText(moment.slice(0, 10), { day: 'numeric', month: 'short', year: 'numeric' });
    const bar = h('span', {});
    bar.style.setProperty('--part', String(Math.min(1, habit.days / habit.next)));
    const change = button({ label: t('Change'), icon: 'pencil', onClick: async () => { if (await habitDialog(host, state, habit)) { const { habits } = await host.api('habits'); if (habits.some((/** @type {Habit} */ one) => one.id === habit.id)) await live.reload(); else host.go('habits'); } } });
    fill(element, h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', { class: 'hl-name' }, sign(host, habit.icon, habit.colour), h('span', {}, habit.name)), h('div', { class: 'row' }, change, host.canShare && button({ label: t('Share with somebody'), icon: 'share-2', onClick: () => host.share('habit', habit.id, habit.name) }))),
      h('p', { class: 'hl-big' }, h('strong', {}, daysText(habit.days)), quit && habit.hours ? h('span', { class: 'soft' }, many(habit.hours, 'and one hour', 'and {n} hours')) : null),
      quit && fresh(state, habit) && h('p', { class: 'hl-party', role: 'status' }, icon('party-popper'), t`${milestoneText(habit.days)}. Well done!`),
      h('div', { class: 'stack stack-tight fill' }, h('span', { class: 'bars-track', 'aria-hidden': 'true' }, bar), h('span', { class: 'soft small' }, t`Next milestone: ${milestoneText(habit.next)}`)),
      h('dl', { class: 'facts' }, h('div', {}, h('dt', {}, t('Longest time')), h('dd', {}, daysText(habit.longest))), h('div', {}, h('dt', {}, t('All days together')), h('dd', {}, daysText(habit.total))), quit && h('div', {}, h('dt', {}, t('Since')), h('dd', {}, `${long(habit.began)}, ${timeText(habit.began.slice(11))}`))),
      quit ? h('div', { class: 'row' }, button({ label: t('I have a craving'), icon: 'heart', kind: 'primary', onClick: () => craving(state) }), button({ label: t('Start again'), icon: 'rotate-ccw', onClick: () => again(state) })) : h('div', { class: 'row' }, h('button', { type: 'button', class: habit.today ? 'button' : 'button primary', data: { row: 'tick', first: '' }, on: { click: async () => { if (await host.attempt(() => host.api('habit/tick', { id: habit.id, day: state.today, done: !habit.today }))) await live.reload(); } } }, icon(habit.today ? 'undo-2' : 'check'), habit.today ? t('Not done today after all') : t('Done today')))),
      !quit && weeks(state),
      (habit.reason || habit.helps) && h('section', { class: 'card stack stack-tight fill' }, habit.reason && [h('h2', {}, t('Why it matters to you')), h('p', { class: 'any-name hl-lines' }, habit.reason)], habit.helps && [h('h2', {}, t('What helps you')), h('p', { class: 'any-name hl-lines' }, habit.helps)]),
      state.urge_count > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h2', {}, t('Cravings')), h('p', {}, many(state.urge_count, 'You got through one.', 'You got through {n}.')), state.triggers.length > 0 && h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('What sets them off')), h('ul', { class: 'bars' }, state.triggers.map(one => { const part = h('span', {}); part.style.setProperty('--part', String(one.count / state.triggers[0].count)); return h('li', {}, h('span', { class: 'bars-head' }, h('span', { class: 'grow' }, one.name), h('strong', {}, number(one.count))), h('span', { class: 'bars-track', 'aria-hidden': 'true' }, part)); }))),
        h('details', { class: 'hl-more' }, h('summary', {}, t('All cravings')), h('ul', { class: 'list' }, state.urges.map(one => h('li', {}, h('span', { class: 'grow hl-two' }, h('span', { class: 'any-name' }, `${long(one.at)}, ${timeText(one.at.slice(11))} · ${STRENGTHS[one.strength - 1]}${one.trigger ? ` · ${one.trigger}` : ''}`), one.note && h('span', { class: 'soft small any-name' }, one.note)), button({ label: t`Delete the entry of ${long(one.at)}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => { if (await host.attempt(() => host.api('urge/remove', { id: one.id }))) await live.reload(); } })))))),
      state.runs.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Times before')), button({ label: t('Take back the last new start'), icon: 'undo-2', kind: 'quiet', onClick: async () => { if (await host.ask({ title: t('Take back the last new start?'), text: t('The present time then goes on from the one before.'), confirm: t('Take back') }) && await host.attempt(() => host.api('habit/again/undo', { id: habit.id }))) await live.reload(); } })),
        h('ul', { class: 'list' }, state.runs.map(run => h('li', {}, h('span', { class: 'grow hl-two' }, h('strong', {}, daysText(run.days)), h('span', { class: 'soft small' }, `${long(run.began)} – ${long(run.ended)}`), run.note && h('span', { class: 'small any-name' }, run.note)), button({ label: t`Delete the time from ${long(run.began)}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => { if (await host.ask({ title: t('Delete this time?'), text: t('Its days no longer count in the sum.'), confirm: t('Delete') }) && await host.attempt(() => host.api('habit/run/remove', { id: run.id }))) await live.reload(); } }))))));
  };
  const live = host.live(async () => {
    /** @type {Habit[]} */
    const habits = (await host.api('habits')).habits;
    if (!habits.some(one => String(one.id) === id)) return null; // It was deleted, here or on another device.
    return (await Promise.all([host.api(`habit/${id}`), host.charts()]))[0];
  }, state => { if (state) keepingFocus(element, () => draw(/** @type {State} */ (state))); else host.go('habits'); });
  return { element, show: async rest => { if (rest !== id) { id = rest; host.showLoading(element); } try { await live.reload(); } catch (error) { host.toast(host.explain(error), { problem: true }); host.go('habits'); } } };
}
