/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Health of the demo, like addons/health/. It stays in this browser. tests/test_ui_site_health.py compares both.

import { addDays, daysBetween, isDay } from '../kit/days.js';
import { many, number, t } from '../kit/i18n.js';
import { advice } from './advice.js';
import { rounded } from './numbers.js';
import { keep } from './store.js';
import { gone, line, next, now, one, oneOf, problem, someDay, today, unreadable, without, words } from './typed.js';

/** @typedef {{ id: number, what: string, day: string, time: string, value: number, second: number | null, note: string }} Value */
/** @typedef {{ id: number, name: string, kind: string, unit: string, icon: string, colour: string, archived: boolean }} Tracker */
/** @typedef {{ id: number, name: string, kind: string, began: string, reason: string, helps: string, icon: string, colour: string, archived: boolean }} Habit */
/** @typedef {{ id: number, habit: number, began: string, ended: string, note: string }} Run */
/** @typedef {{ id: number, habit: number, at: string, strength: number, trigger: string, note: string }} Urge */
/** What can be true at all: the name, the unit, the smallest, the largest, and the digits. @typedef {[string, string, number, number, number]} Metric */

const COLOURS = ['blue', 'teal', 'green', 'yellow', 'orange', 'red', 'pink', 'purple', 'gray'];
const ICONS = ['heart', 'star', 'sun', 'moon', 'flame', 'leaf', 'coffee', 'glass-water', 'cup-soda', 'milk', 'beer', 'wine', 'cigarette-off', 'smartphone',
  'gamepad-2', 'candy', 'footprints', 'dumbbell', 'bike', 'book-open', 'brain', 'smile', 'pill', 'shower-head', 'bed', 'apple', 'salad', 'target'];
/** @type {Record<string, Metric>} */
const METRICS = {
  water: [t('Water'), 'ml', 1, 5000, 0], weight: [t('Weight'), 'kg', 0.2, 700, 2], fat: [t('Body fat'), '%', 1, 90, 1], waist: [t('Waist'), 'cm', 10, 400, 1], hip: [t('Hips'), 'cm', 10, 400, 1],
  chest: [t('Chest'), 'cm', 10, 400, 1], height: [t('Height'), 'cm', 20, 280, 1], pulse: [t('Resting pulse'), '/min', 20, 250, 0], pressure: [t('Blood pressure'), 'mmHg', 40, 300, 0],
};
/** @type {Record<string, Metric>} */
const MARKS = { sleep: [t('Sleep'), 'h', 0, 24, 2], mood: [t('Mood'), '', 1, 5, 0], energy: [t('Energy'), '', 1, 5, 0] };
/** @type {Record<string, [number, number, number]>} */
const KINDS = { scale: [1, 5, 0], number: [-1e9, 1e9, 2], yes: [0, 1, 0] };
const CUPS = [{ id: 0, name: t('Small glass'), amount: 200, icon: 'glass-water' }, { id: 0, name: t('Large glass'), amount: 300, icon: 'cup-soda' }, { id: 0, name: t('Bottle'), amount: 500, icon: 'milk' }];
const MILESTONES = [1, 3, 7, 14, 30, 60, 90, 180];
const [WATER_GOAL, PAGE, SMOOTH, SHOWN_DAYS, SHOWN_URGES] = [2000, 60, 7, 126, 200];
const [MAX_VALUES, MAX_CUPS, MAX_TRACKERS, MAX_HABITS, MAX_LISTED] = [5000, 12, 30, 50, 1000]; // The browser gives a website little room.
const ALWAYS = '0001-01-01';
const HOUR = 36e5;

/** @param {string} at */
const read = at => Date.parse(`${at}:00Z`);
/** Whole days between two moments. @param {string} from @param {string} to */
const wholeDays = (from, to) => Math.floor((read(to) - read(from)) / (24 * HOUR));

// --- Examples ---

function fresh() {
  const day = today();
  /** @type {Value[]} */
  const values = [];
  /** @param {string} what @param {number} ago @param {string} time @param {number} value */
  const value = (what, ago, time, value) => values.push({ id: values.length + 1, what, day: addDays(day, -ago), time, value, second: null, note: '' });
  /** @type {{ what: string, day: string, value: number }[]} */
  const marks = [];
  for (let ago = 27; ago > 0; ago -= 1) {
    for (const [index, time] of ['08:10', '11:30', '14:00', '17:45', '20:15'].entries()) if ((ago * 3 + index) % 7) value('water', ago, time, index % 2 ? 300 : 500);
    if (!(ago % 3)) value('weight', ago, '07:15', 71.5 + ((ago * 5) % 8) / 10);
    marks.push({ what: 'sleep', day: addDays(day, -ago), value: 6.5 + ((ago * 4) % 9) / 4 }, { what: 'mood', day: addDays(day, -ago), value: 3 + ((ago * 5) % 3) }, { what: 'energy', day: addDays(day, -ago), value: 2 + ((ago * 7) % 4) });
  }
  /** @type {Habit[]} */
  const habits = [
    { id: 1, name: t('Less sugar'), kind: 'quit', began: `${addDays(day, -12)}T18:00`, reason: t('Better sleep'), helps: t('A walk around the block'), icon: 'candy', colour: 'pink', archived: false },
    { id: 2, name: t('Stretching'), kind: 'build', began: `${addDays(day, -20)}T09:00`, reason: '', helps: '', icon: 'dumbbell', colour: 'blue', archived: false }];
  return {
    tips: false,
    last: /** @type {Record<string, number>} */ ({ values: values.length, habits: 2, runs: 1, urges: 1 }), values, marks, notes: /** @type {Record<string, string>} */ ({}), trackers: /** @type {Tracker[]} */ ([]), cups: /** @type {{ id: number, name: string, amount: number, icon: string }[]} */ ([]),
    goals: /** @type {{ what: string, since: string, low: number | null, high: number | null }[]} */ ([]), habits, runs: /** @type {Run[]} */ ([{ id: 1, habit: 1, began: `${addDays(day, -20)}T09:00`, ended: `${addDays(day, -12)}T18:00`, note: '' }]),
    urges: /** @type {Urge[]} */ ([{ id: 1, habit: 1, at: `${addDays(day, -3)}T16:20`, strength: 2, trigger: t('Coffee break'), note: '' }]),
    ticks: [19, 18, 17, 15, 14, 13, 12, 10, 9, 8, 6, 5, 4, 3, 2, 1].map(ago => ({ habit: 2, day: addDays(day, -ago) })),
  };
}
const kept = keep('health', fresh);
/** @typedef {ReturnType<typeof fresh>} State */

// --- What people type ---

/** @param {unknown} value @param {Metric} metric */
function measured(value, [what, unit, low, high, digits]) {
  if (typeof value !== 'number' || !Number.isFinite(value)) throw problem(t('Enter a number.'));
  if (value < low || value > high) throw problem(t('{what} has to be between {low} and {high} {unit}.', { what, low: number(low), high: number(high), unit }).replace(' .', '.'));
  return rounded(value, digits);
}
/** @param {any} day */
function dayOf(day) {
  someDay(day);
  if (day > today()) throw problem(t('Choose a day that is not in the future.'));
  return day;
}
/** @param {any} at */
function momentOf(at) {
  if (typeof at !== 'string' || at.length !== 16 || Number.isNaN(read(at)) || at < '1900') throw problem(t('Choose a day and a time.'));
  if (at > now()) throw problem(t('Choose a time that is not in the future.'));
  return at;
}

// --- Days ---

/** @param {Tracker} tracker */
const open = tracker => ({ ...tracker, what: `t${tracker.id}` });
/** @param {State} state */
const trackers = state => [...state.trackers].sort((a, b) => Number(a.archived) - Number(b.archived) || a.id - b.id).map(open);
/** @param {State} state */
const basics = state => ({ today: today(), now: now().slice(11), icons: ICONS, colours: COLOURS, pounds: false, ounces: false, trackers: trackers(state), milestones: MILESTONES });
/** @param {Value} value */
const place = ({ day, time, id }) => `${day}${time}_${String(id).padStart(9, '0')}`;
/** @param {Value[]} values */
const newestFirst = values => values.sort((a, b) => (place(a) < place(b) ? 1 : -1));

/** The goal that counted on a day. @param {State} state @param {string} what @param {string} day @returns {[number | null, number | null]} */
function goal(state, what, day) {
  const found = state.goals.filter(item => item.what === what && item.since <= day).sort((a, b) => (a.since < b.since ? 1 : -1))[0];
  return found ? [found.low, found.high] : [null, null];
}
/** @param {State} state @param {string} day */
const waterGoal = (state, day) => goal(state, 'water', day)[0] || WATER_GOAL;

/** The last value of everything but drinks. @param {State} state */
function newest(state) {
  /** @type {Record<string, object>} */
  const found = {};
  for (const value of newestFirst(state.values.filter(({ what }) => what !== 'water'))) found[value.what] ??= { what: value.what, day: value.day, time: value.time, value: value.value, second: value.second };
  return found;
}

/** One number for each day: the sum of all drinks, or the average of anything else. @param {State} state @param {string} what @param {string} first @param {string} last @param {'value' | 'second'} [which] */
function daily(state, what, first, last, which = 'value') {
  /** @type {Map<string, number[]>} */
  const days = new Map();
  for (const item of what in METRICS ? state.values : state.marks) if (item.what === what && item.day >= first && item.day <= last) days.set(item.day, [...days.get(item.day) || [], Number(/** @type {any} */ (item)[which])]);
  return new Map([...days].sort(([a], [b]) => (a < b ? -1 : 1)).map(([day, all]) => { const sum = all.reduce((a, b) => a + b, 0); return /** @type {[string, number]} */ ([day, what === 'water' ? sum : sum / all.length]); }));
}

/** Days in a row until now, and the most ever. Today only counts if it is done. @param {string[]} days */
function streaks(days) {
  let [longest, run] = [0, 0];
  days.forEach((day, index) => { run = index && addDays(days[index - 1], 1) === day ? run + 1 : 1; longest = Math.max(longest, run); });
  return { now: days.length && days[days.length - 1] >= addDays(today(), -1) ? run : 0, longest };
}

/** @param {State} state */
function waterStreak(state) {
  const days = [...daily(state, 'water', '1900-01-01', today())].filter(([day, amount]) => amount >= waterGoal(state, day)).map(([day]) => day);
  return { ...streaks(days), reached: days.length };
}

// --- Habits ---

/** @param {number} days */
const nextMilestone = days => MILESTONES.find(step => step > days) || (Math.floor(days / 365) + 1) * 365;
/** @param {number} days */
export const milestoneText = days => (days >= 365 ? many(Math.floor(days / 365), 'One year', '{n} years') : many(days, 'One day', '{n} days'));

/** @param {State} state @param {Habit} habit */
function shown(state, habit) {
  if (habit.kind === 'build') {
    const ticks = state.ticks.filter(tick => tick.habit === habit.id).map(tick => tick.day).sort();
    const { now: days, longest } = streaks(ticks);
    return { ...habit, days, longest, total: ticks.length, today: ticks[ticks.length - 1] === today(), next: nextMilestone(days), runs: 0 };
  }
  const days = Math.max(0, wholeDays(habit.began, now()));
  const lengths = state.runs.filter(run => run.habit === habit.id).map(run => wholeDays(run.began, run.ended));
  return { ...habit, days, hours: Math.max(0, Math.floor((read(now()) - read(habit.began)) / HOUR)) % 24, longest: Math.max(days, ...lengths), total: lengths.reduce((all, length) => all + length, days),
    next: nextMilestone(days), runs: lengths.length, today: false };
}
/** @param {State} state */
const allHabits = state => [...state.habits].sort((a, b) => Number(a.archived) - Number(b.archived) || a.id - b.id).map(habit => shown(state, habit));
/** @param {State} state @param {Habit} habit */
const runsOf = (state, habit) => state.runs.filter(run => run.habit === habit.id).sort((a, b) => (a.ended === b.ended ? b.id - a.id : a.ended < b.ended ? 1 : -1));

/** @param {State} state @param {unknown} id */
function habitPage(state, id) {
  const habit = one(state.habits, id);
  const urges = state.urges.filter(urge => urge.habit === habit.id).sort((a, b) => (a.at === b.at ? b.id - a.id : a.at < b.at ? 1 : -1)).map(({ habit: _, ...urge }) => urge);
  /** @type {Map<string, number>} */
  const triggers = new Map();
  for (const { trigger } of urges) if (trigger) triggers.set(trigger, (triggers.get(trigger) || 0) + 1);
  const since = addDays(today(), -SHOWN_DAYS);
  return { habit: shown(state, habit), ticks: state.ticks.filter(tick => tick.habit === habit.id && tick.day > since).map(tick => tick.day).sort(),
    runs: runsOf(state, habit).map(({ habit: _, ...run }) => ({ ...run, days: wholeDays(run.began, run.ended) })), urges: urges.slice(0, SHOWN_URGES), urge_count: urges.length,
    triggers: [...triggers].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([name, count]) => ({ name, count })) };
}

/** @param {State} state @param {any} data */
function saveHabit(state, data) {
  const fields = { name: line(data.name, 60, t('Give it a name.')), reason: words(data.reason, 2000), helps: words(data.helps, 2000), icon: oneOf(data.icon, ICONS), colour: oneOf(data.colour, COLOURS), archived: data.archived === true };
  const began = data.began ? momentOf(data.began) : '';
  if (data.id) {
    const habit = one(state.habits, data.id);
    if (began && state.runs.some(run => run.habit === habit.id && run.ended > began)) throw problem(t('There is an earlier time that ended after this. Choose a later moment.'));
    Object.assign(habit, fields, began && { began });
    return habit.id;
  }
  if (state.habits.length >= MAX_HABITS) throw problem(t('There can be up to {most} habits.', { most: MAX_HABITS }));
  const habit = { id: next(state, 'habits'), ...fields, kind: oneOf(data.kind, ['quit', 'build']), began: began || now() };
  state.habits.push(habit);
  return habit.id;
}

/** Every goal that counts today. @param {State} state */
const goalsOf = state => ({ ...Object.fromEntries(Object.keys(METRICS).map(what => /** @type {const} */ ([what, goal(state, what, today())])).filter(([, [low, high]]) => low !== null || high !== null)), water: [waterGoal(state, today()), null] });

// --- Answers ---

/** @type {Record<string, (state: State, query: URLSearchParams) => any>} */
const SHOWN = {
  day: (state, query) => {
    const day = query.get('day') || today();
    if (!isDay(day) || day < '1900' || day > today()) throw gone();
    return { ...basics(state), day, values: state.values.filter(value => value.day === day).sort((a, b) => (place(a) < place(b) ? -1 : 1)).map(({ day: _, ...value }) => value),
      marks: Object.fromEntries(state.marks.filter(mark => mark.day === day).map(({ what, value }) => [what, value])), note: state.notes[day] || '', goal: waterGoal(state, day),
      cups: state.cups.length ? state.cups : CUPS, streak: waterStreak(state), newest: newest(state), habits: allHabits(state).filter(habit => !habit.archived) };
  },
  tips: state => {
    if (!state.tips) return { ...basics(state), on: false, tips: [], goals: {} };
    const first = addDays(today(), -90), { height } = /** @type {Record<string, any>} */ (newest(state));
    return { ...basics(state), on: true, goals: goalsOf(state), tips: advice({ today: today(), height: height ? height.value : null, weights: daily(state, 'weight', first, today()), sleep: daily(state, 'sleep', '1900-01-01', today()),
      checked: state.marks.filter(mark => mark.what in MARKS).map(mark => mark.day), drunk: daily(state, 'water', first, today()), waterGoal: waterGoal(state, today()), waterStreak: waterStreak(state).now, weightGoal: goal(state, 'weight', today()), habits: allHabits(state).filter(habit => !habit.archived) }) };
  },
  body: state => ({ ...basics(state), newest: newest(state), goals: goalsOf(state) }),
  values: (state, query) => {
    const [what, before] = [query.get('what') || '', query.get('before') || ''];
    if (!(what in METRICS)) throw gone();
    const all = newestFirst(state.values.filter(value => value.what === what)).filter(value => !before || place(value) < before);
    const found = all.slice(0, PAGE);
    return { values: found.map(({ what: _, ...value }) => value), before: all.length > PAGE ? place(found[PAGE - 1]) : '' };
  },
  trends: (state, query) => {
    const [what, days, last] = [query.get('what') || 'mood', Number(query.get('days') || 30), today()];
    if (!(what in METRICS || what in MARKS || trackers(state).some(tracker => tracker.what === what)) || ![7, 30, 90, 365, 0].includes(days)) throw gone();
    const first = days ? addDays(last, 1 - days) : '1900-01-01';
    const values = daily(state, what, days ? addDays(first, -SMOOTH) : first, last);
    const lower = what === 'pressure' ? daily(state, what, first, last, 'second') : new Map();
    /** @param {string} day */
    const mean = day => { const week = Array.from({ length: SMOOTH }, (_, back) => values.get(addDays(day, -back))).filter(value => value !== undefined); return week.reduce((all, value) => all + value, 0) / week.length; };
    return { ...basics(state), what, days, used: [state.values, state.marks].flatMap(list => [...new Set(list.map(item => item.what))].sort()), points: [...values].filter(([day]) => day >= first).map(([day, value]) => ({ day, value, mean: mean(day), low: lower.get(day) ?? null })),
      goal: what === 'water' ? [waterGoal(state, last), null] : goal(state, what, last), others: [], beside: null };
  },
  habits: state => ({ ...basics(state), habits: allHabits(state) }),
};

/** @type {Record<string, (state: State, data: any) => any>} */
const DONE = {
  tips: (state, { on, understood }) => {
    if (on === true && understood !== true) throw problem(t('Please confirm first that you read what the tips are.'));
    state.tips = on === true;
    return {};
  },
  add: (state, data) => {
    const what = oneOf(data.what, Object.keys(METRICS));
    const time = data.time || now().slice(11);
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) throw problem(t('Choose a time such as 8:00.'));
    const value = { what, day: data.day ? dayOf(data.day) : today(), time, value: measured(data.value, METRICS[what]), second: /** @type {number | null} */ (null), note: words(data.note, 1000) };
    if (what === 'pressure') {
      value.second = measured(data.second, [t('The diastolic value'), 'mmHg', 20, 250, 0]);
      if (value.second >= value.value) throw problem(t('The first number of a blood pressure is the larger one.'));
    }
    if (data.id) { const old = one(state.values.filter(item => item.what === what), data.id); Object.assign(old, value); return { id: old.id }; }
    if (state.values.length >= MAX_VALUES) throw problem(t('There is no more room for entries. Delete some that you no longer need.'));
    const id = next(state, 'values');
    state.values.push({ id, ...value });
    return { id };
  },
  remove: (state, { id }) => { state.values = without(state.values, id); return {}; },
  'check-in': (state, data) => {
    const [day, own] = [dayOf(data.day), new Map(trackers(state).map(tracker => [tracker.what, tracker]))];
    const found = Object.entries(data.marks || {}).map(([what, value]) => {
      const tracker = own.get(what);
      if (!(what in MARKS) && !tracker) throw gone();
      return { what, value: value === null ? null : measured(value, tracker ? [tracker.name, '', ...KINDS[tracker.kind]] : MARKS[what]) };
    });
    for (const { what, value } of found) { state.marks = state.marks.filter(mark => mark.what !== what || mark.day !== day); if (value !== null) state.marks.push({ what, day, value }); }
    if ('note' in data) { const text = words(data.note, 1000); if (text) state.notes[day] = text; else delete state.notes[day]; }
    return {};
  },
  goal: (state, data) => {
    const what = oneOf(data.what, Object.keys(METRICS));
    const [low, high] = what === 'water' ? [measured(data.low, [t('The goal'), 'ml', 100, 10_000, 0]), null] : [data.low, data.high].map(value => (value ?? null) === null ? null : measured(value, METRICS[what]));
    if (low !== null && high !== null && low > high) throw problem(t('The first number has to be the smaller one.'));
    // The first goal counts for the days before as well.
    const since = state.goals.some(item => item.what === what) ? today() : ALWAYS;
    state.goals = [...state.goals.filter(item => item.what !== what || item.since !== since), { what, since, low, high }];
    return {};
  },
  cups: (state, { cups }) => {
    if (!Array.isArray(cups) || cups.length > MAX_CUPS) throw problem(t('There can be up to {most} cups.', { most: MAX_CUPS }));
    state.cups = cups.map(cup => ({ id: next(state, 'cups'), name: line(cup.name, 60, t('Give the cup a name.')), amount: measured(cup.amount, [t('A cup'), 'ml', 10, 5000, 0]), icon: oneOf(cup.icon, ICONS) })).sort((a, b) => a.amount - b.amount || a.id - b.id);
    return {};
  },
  'tracker/save': (state, data) => {
    const fields = { name: line(data.name, 60, t('Give the tracker a name.')), icon: oneOf(data.icon, ICONS), colour: oneOf(data.colour, COLOURS), unit: line(data.unit, 12) };
    if (data.id) { const old = one(state.trackers, data.id); Object.assign(old, fields, { archived: data.archived === true }); return { id: old.id }; }
    if (state.trackers.length >= MAX_TRACKERS) throw problem(t('There can be up to {most} trackers.', { most: MAX_TRACKERS }));
    const tracker = { id: next(state, 'trackers'), ...fields, kind: oneOf(data.kind, Object.keys(KINDS)), archived: false };
    state.trackers.push(tracker);
    return { id: tracker.id };
  },
  'tracker/remove': (state, { id }) => { state.trackers = without(state.trackers, id); state.marks = state.marks.filter(mark => mark.what !== `t${id}`); return {}; },
  'habit/save': (state, data) => ({ id: saveHabit(state, data) }),
  'habit/remove': (state, { id }) => { state.habits = without(state.habits, id); for (const list of /** @type {const} */ (['runs', 'urges', 'ticks'])) state[list] = /** @type {any} */ (/** @type {{ habit: number }[]} */ (state[list]).filter(item => item.habit !== id)); return {}; },
  'habit/again': (state, data) => {
    const habit = one(state.habits, data.id);
    if (habit.kind !== 'quit') throw unreadable();
    const at = data.at ? momentOf(data.at) : now();
    if (at < habit.began) throw problem(t('Choose a moment after the beginning.'));
    if (state.runs.length >= MAX_LISTED) throw problem(t('There is no more room for earlier times. Delete some of them.'));
    state.runs.push({ id: next(state, 'runs'), habit: habit.id, began: habit.began, ended: at, note: words(data.note, 1000) });
    habit.began = at;
    return {};
  },
  'habit/again/undo': (state, { id }) => {
    const habit = one(state.habits, id);
    const [run] = runsOf(state, habit);
    if (!run) throw gone();
    habit.began = run.began;
    state.runs = without(state.runs, run.id);
    return {};
  },
  'habit/tick': (state, data) => {
    const [habit, day] = [one(state.habits, data.id), dayOf(data.day)];
    if (habit.kind !== 'build') throw unreadable();
    state.ticks = state.ticks.filter(tick => tick.habit !== habit.id || tick.day !== day);
    if (data.done === true) state.ticks.push({ habit: habit.id, day });
    return {};
  },
  'habit/run/remove': (state, { id }) => { state.runs = without(state.runs, id); return {}; },
  urge: (state, data) => {
    if (!Number.isInteger(data.strength) || data.strength < 1 || data.strength > 5) throw problem(t('Choose how strong it is.'));
    const at = data.at ? momentOf(data.at) : now();
    const habit = one(state.habits, data.id);
    if (state.urges.length >= MAX_LISTED) throw problem(t('There is no more room for entries. Delete some that you no longer need.'));
    state.urges.push({ id: next(state, 'urges'), habit: habit.id, at, strength: data.strength, trigger: line(data.trigger, 60), note: words(data.note, 1000) });
    return {};
  },
  'urge/remove': (state, { id }) => { state.urges = without(state.urges, id); return {}; },
};

/** @type {import('./api.js').Tool} */
export function health(path, query, data) {
  const state = structuredClone(kept.read()); // What fails half-way changes nothing.
  const [, id] = /^habit\/(\d+)$/.exec(path) || [];
  if (id) return { ...basics(state), ...habitPage(state, id) };
  if (!data) return Object.hasOwn(SHOWN, path) ? SHOWN[path](state, query) : undefined;
  if (!Object.hasOwn(DONE, path)) return undefined; // Files need the program.
  const answer = DONE[path](state, data);
  kept.write(state);
  return answer;
}

/** @param {number} amount */
export const volume = amount => (amount < 1000 ? `${number(rounded(amount))} ml` : `${number(rounded(amount / 1000, 1))} l`);

/** What Calendar shows of it, like ``dated_items`` of the addon. @param {string} feed @param {string} first @param {string} last */
export function healthDates(feed, first, last) {
  const state = kept.read();
  /** @param {string} title @param {string} day @param {string} path @param {string} icon @param {boolean} done @param {string} [text] */
  const item = (title, day, path, icon, done, text = '') => ({ title, day, time: '', until: '', text, path, icon, done });
  if (feed === 'water') return [...daily(state, 'water', first, last)].filter(([day, amount]) => amount >= waterGoal(state, day)).map(([day, amount]) => item(t('Water goal reached'), day, `day/${day}`, 'glass-water', true, volume(amount)));
  if (feed === 'days') {
    const [sleep, mood, energy] = ['sleep', 'mood', 'energy'].map(what => daily(state, what, first, last));
    const names = [t('Very bad'), t('Bad'), t('Fine'), t('Good'), t('Very good')];
    return [...new Set([...sleep.keys(), ...mood.keys(), ...energy.keys()])].sort().map(day => item([
      sleep.has(day) && t('{hours} hours of sleep', { hours: number(rounded(sleep.get(day) || 0, 1)) }), mood.has(day) && t('Mood: {word}', { word: names[(mood.get(day) || 1) - 1] }), energy.has(day) && t('Energy: {number} of 5', { number: energy.get(day) }),
    ].filter(Boolean).join(' · '), day, `day/${day}`, 'smile', false));
  }
  return state.habits.filter(habit => habit.kind === 'quit' && !habit.archived).flatMap(habit => {
    const [found, began] = [/** @type {ReturnType<typeof item>[]} */ ([]), habit.began.slice(0, 10)];
    for (let days = nextMilestone(Math.max(0, daysBetween(began, first) - 1)); addDays(began, days) <= last; days = nextMilestone(days)) {
      const day = addDays(began, days);
      if (day >= first) found.push(item(t('Milestone: {time}', { time: milestoneText(days) }), day, `habit/${habit.id}`, 'flame', day <= today()));
    }
    return found;
  });
}

/** @param {(...texts: string[]) => boolean} fits */
export function findHealth(fits) {
  const state = kept.read();
  return [...state.habits.filter(habit => fits(habit.name)).map(habit => ({ title: habit.name, text: t('Habit'), icon: 'flame', path: `habit/${habit.id}` })),
    ...state.trackers.filter(tracker => fits(tracker.name)).map(tracker => ({ title: tracker.name, text: t('Custom tracker'), icon: 'chart-line', path: `trends/t${tracker.id}` })),
    ...Object.entries(state.notes).filter(([, text]) => fits(text)).map(([day, text]) => ({ title: text.slice(0, 80), text: day, icon: 'smile', path: `day/${day}` }))];
}
