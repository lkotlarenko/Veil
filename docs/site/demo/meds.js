/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The medicines of the demo, like addons/meds/. They stay in this browser. tests/test_ui_site.py compares both.

import { VeilError } from '../kit/api.js';
import { addDays, daysBetween, isDay, weekday } from '../kit/days.js';
import { t } from '../kit/i18n.js';
import { keep, notHere } from './store.js';

/** Moments are texts such as 2026-03-09T08:00, so that they can be compared as they are. */
/** @typedef {any} Plan */
/** @typedef {{ since: string, until: string, plan: Plan }} Period */
/** @typedef {{ id: number, name: string, strength: number | null, unit: string, form: string, colour: string, note: string, photo: string, stock: number | null, low: number, remind: boolean, archived: boolean, version: number, created: string, periods: Period[] }} Medicine */
/** @typedef {{ id: number, medicine: number, day: string, slot: string, state: string, at: string, amount: number, used: number, note: string }} Entry */
/** @typedef {{ id: number, medicine: number, at: string, count: number, stock: number }} Refill */
/** @typedef {{ medicine: Medicine, slot: string, state: string, amount: number, id: number, at: string, note: string }} Dose */

const MAX_MEDICINES = 30; // The browser gives a website little room.
const MAX_DOSES = 5000;
const PAGE_DAYS = 14;
const FILTERED_DAYS = 366;
const INSIGHT_DAYS = 90;
const MAX_CYCLE = 366;
const AHEAD = 366;
const MINUTE = 60_000;

/** @param {number} time */
const write = time => new Date(time).toISOString().slice(0, 16);
/** @param {string} at */
const read = at => Date.parse(`${at}:00Z`);
/** @param {string} at @param {number} minutes */
const later = (at, minutes) => write(read(at) + minutes * MINUTE);
/** The clock on the wall. */
const now = () => { const at = new Date(); return write(at.getTime() - at.getTimezoneOffset() * MINUTE); };
const today = () => now().slice(0, 10);
/** @param {number} value */
const cents = value => Math.round(value * 100) / 100;
/** @param {string} text @param {string} [kind] */
const problem = (text, kind = '') => new VeilError(text, kind);

/** Two examples, of which one has a history. */
function fresh() {
  const day = addDays(today(), -9);
  /** @param {number} id @param {Partial<Medicine>} more @param {Plan} plan @returns {Medicine} */
  const medicine = (id, more, plan) => ({ id, name: '', strength: null, unit: '', form: 'tablet', colour: 'teal', note: '', photo: '', stock: null, low: 0, remind: true, archived: false, version: 1, created: `${day}T00:00`, periods: [{ since: `${day}T00:00`, until: '', plan }], ...more });
  const medicines = [
    medicine(1, { name: t('Vitamin D'), strength: 1000, unit: 'IU', form: 'capsule', colour: 'orange', note: t('With breakfast'), stock: 24, low: 7 }, { kind: 'times', times: [{ at: '08:00', amount: 1 }], days: { kind: 'all' }, from: day, until: '' }),
    medicine(2, { name: t('Nose spray'), form: 'other', colour: 'blue', note: t('Only for an example') }, { kind: 'needed', amount: 1, gap: 6, most: 3 })];
  const entries = Array.from({ length: 9 }, (_, index) => index).filter(index => index !== 4).map(index => {
    const slot = `${addDays(day, index)}T08:00`;
    return { id: index + 1, medicine: 1, day: slot.slice(0, 10), slot, state: index === 6 ? 'late' : 'taken', at: later(slot, index === 6 ? 90 : 5), amount: 1, used: 1, note: '' };
  });
  return { last: 20, medicines, entries: /** @type {Entry[]} */ (entries), refills: /** @type {Refill[]} */ ([]) };
}
const kept = keep('meds', fresh);
/** @typedef {ReturnType<typeof fresh>} State */

// --- Schedules ---

/** Everything from ``start`` until before ``end``, in order. @param {Plan} plan @param {string} start @param {string} end @returns {{ at: string, amount: number }[]} */
function slots(plan, start, end) {
  if (plan.kind === 'needed') return [];
  if (plan.until) { const last = `${addDays(plan.until, 1)}T00:00`; if (last < end) end = last; }
  if (start < `${plan.from}T00:00`) start = `${plan.from}T00:00`;
  const found = [];
  if (plan.kind === 'hours') {
    const step = plan.every * 60;
    let at = `${plan.from}T${plan.at}`;
    if (at < start) at = later(at, step * Math.ceil((read(start) - read(at)) / MINUTE / step));
    for (; at < end; at = later(at, step)) found.push({ at, amount: plan.amount });
    return found;
  }
  for (let day = start.slice(0, 10); `${day}T00:00` < end; day = addDays(day, 1)) {
    const { kind, on, off, days } = plan.days;
    if (kind === 'every' && daysBetween(plan.from, day) % days) continue;
    if (kind === 'week' ? !on.includes(weekday(day) || 7) : kind === 'cycle' && daysBetween(plan.from, day) % (on + off) >= on) continue;
    for (const { at: clock, amount } of plan.times) { const at = `${day}T${clock}`; if (at >= start && at < end) found.push({ at, amount }); }
  }
  return found;
}

/** @param {Medicine} medicine @param {string} start @param {string} end */
const expected = (medicine, start, end) => medicine.periods.flatMap(({ since, until, plan }) => (until && until <= start ? [] : slots(plan, start > since ? start : since, until && until < end ? until : end)));

/** @param {Medicine} medicine @returns {Plan} */
const planOf = medicine => medicine.periods.at(-1)?.plan || { kind: 'needed', amount: 1, gap: 0, most: 0 };
/** @param {Medicine} medicine */
const doseOf = medicine => (medicine.strength === null ? '' : `${Number(medicine.strength.toFixed(4))} ${medicine.unit}`.trim());
/** The next moment at which something is planned. @param {Medicine} medicine */
function next(medicine) {
  const period = medicine.periods.at(-1);
  if (medicine.archived || !period || period.until) return '';
  const start = later(now(), 1) > period.since ? later(now(), 1) : period.since;
  const begins = period.plan.kind !== 'needed' && `${period.plan.from}T00:00` > start ? `${period.plan.from}T00:00` : start;
  return slots(period.plan, begins, later(begins, (MAX_CYCLE + 8) * 1440))[0]?.at || '';
}
/** The refills of a medicine, the newest first. A demo that was kept from before has none. @param {State} state @param {number} id */
const refillsOf = (state, id) => (state.refills || []).filter(refill => refill.medicine === id).sort((a, b) => b.id - a.id);
/** @param {Medicine} medicine */
const shown = medicine => { const { periods, created, ...rest } = medicine; return { ...rest, plan: planOf(medicine), dose: doseOf(medicine) }; };

// --- What was planned, and what happened ---

/** @param {State} state @param {string} first @param {string} last @param {Medicine[]} medicines @returns {Dose[]} */
function between(state, first, last, medicines) {
  const present = now();
  const found = medicines.flatMap(medicine => {
    const entries = state.entries.filter(entry => entry.medicine === medicine.id && entry.day >= first && entry.day <= last);
    const known = new Set(entries.map(entry => entry.slot));
    return [...entries.map(({ slot, state: what, amount, id, at, note }) => ({ medicine, slot, state: what, amount, id, at, note })),
      ...expected(medicine, `${first}T00:00`, `${addDays(last, 1)}T00:00`).filter(slot => !known.has(slot.at))
        .map(({ at, amount }) => ({ medicine, slot: at, state: at.slice(0, 10) < present.slice(0, 10) ? 'missed' : at <= present ? 'due' : 'open', amount, id: 0, at: '', note: '' }))];
  });
  const place = (/** @type {Dose} */ dose) => dose.slot || dose.at;
  return found.sort((a, b) => (place(a) < place(b) ? -1 : place(a) > place(b) ? 1 : a.medicine.name.toLowerCase() < b.medicine.name.toLowerCase() ? -1 : a.medicine.name.toLowerCase() > b.medicine.name.toLowerCase() ? 1 : a.medicine.id - b.medicine.id || a.id - b.id));
}
/** @param {Dose} dose */
const line = ({ medicine, id, slot, state, amount, at, note }) => ({ id, medicine: medicine.id, name: medicine.name, dose: doseOf(medicine), form: medicine.form, colour: medicine.colour, slot, state, amount, at, note });

/** The program rounds a half to the even number. @param {number} value */
const even = value => (Math.round(value) - value === 0.5 && Math.round(value) % 2 ? Math.floor(value) : Math.round(value));

/** @param {string[]} states */
function counted(states) {
  const [taken, late, skipped, missed] = ['taken', 'late', 'skipped', 'missed'].map(name => states.filter(state => state === name).length);
  const all = taken + late + missed;
  return { taken, late, skipped, missed, rate: !all ? null : missed ? Math.min(99, even(100 * (taken + late) / all)) : 100 };
}

/** @param {State} state @param {Medicine[]} medicines */
function numbers(state, medicines) {
  const present = today();
  const months = Array.from({ length: 12 }, (_, index) => { const at = new Date(Date.UTC(Number(present.slice(0, 4)), Number(present.slice(5, 7)) - 12 + index, 1)); return at.toISOString().slice(0, 7); });
  /** @type {Map<string, string[]>} */
  const days = new Map();
  let needed = 0;
  for (const dose of between(state, `${months[0]}-01`, present, medicines)) {
    if (!dose.slot) needed += Number(dose.state !== 'skipped');
    else if (dose.id || dose.state === 'missed') days.set(dose.slot.slice(0, 10), [...days.get(dose.slot.slice(0, 10)) || [], dose.state]);
  }
  let longest = 0;
  let run = 0;
  for (const [, states] of [...days].sort(([a], [b]) => (a < b ? -1 : 1))) {
    if (states.includes('missed')) run = 0; else if (states.some(what => what !== 'skipped')) run += 1;
    longest = Math.max(longest, run);
  }
  /** @param {(day: string) => boolean} fits */
  const those = fits => counted([...days].flatMap(([day, states]) => (fits(day) ? states : [])));
  return { streak: run, longest, recent: those(day => day > addDays(present, -30)), months: months.map(month => ({ month, ...those(day => day.startsWith(month)) })), needed, today: present, ...insights(state, present, medicines) };
}

/** When it works well and when it does not, like ``insights`` of the addon. @param {State} state @param {string} present @param {Medicine[]} medicines */
function insights(state, present, medicines) {
  const doses = between(state, addDays(present, 1 - INSIGHT_DAYS), present, medicines).filter(({ slot, state: what }) => slot && !['due', 'open'].includes(what));
  /** @param {(dose: Dose) => boolean} fits */
  const those = fits => counted(doses.filter(fits).map(dose => dose.state));
  const hour = (/** @type {Dose} */ dose) => Number(dose.slot.slice(11, 13));
  /** @type {[string, (hour: number) => boolean][]} */
  const parts = [['morning', at => at >= 5 && at < 11], ['noon', at => at >= 11 && at < 17], ['evening', at => at >= 17 && at < 22], ['night', at => at >= 22 || at < 5]];
  return {
    parts: parts.map(([part, fits]) => ({ part, ...those(dose => fits(hour(dose))) })).filter(({ rate }) => rate !== null),
    weekdays: Array.from({ length: 7 }, (_, index) => those(dose => (weekday(dose.slot.slice(0, 10)) || 7) === index + 1)),
    medicines: medicines.map(medicine => ({ id: medicine.id, ...those(dose => dose.medicine === medicine) })).filter(({ rate }) => rate !== null),
  };
}

// --- Changing ---

/** @param {State} state @param {unknown} id */
function one(state, id) {
  const found = state.medicines.find(medicine => medicine.id === Number(id));
  if (!found) throw problem(t('This medicine is not there any more.'), 'gone');
  return found;
}

/** The present schedule ends. If nothing was planned since it began, nobody needs to remember it. @param {Medicine} medicine */
function end(medicine) {
  const period = medicine.periods.at(-1);
  if (!period || period.until) return;
  if (slots(period.plan, period.since, now()).length) period.until = now(); else medicine.periods.pop();
}

/** @param {State} state @param {any} data */
function save(state, data) {
  const plan = data.plan.kind === 'times' ? { ...data.plan, times: [...data.plan.times].sort((a, b) => (a.at < b.at ? -1 : 1)) } : data.plan;
  if (!data.name.trim()) throw problem(t('Enter the name of the medicine.'));
  if (plan.until && plan.until < plan.from) throw problem(t('The last day is before the first one.'));
  if (plan.kind === 'times') {
    if (!plan.times.length) throw problem(t('Add at least one time.'));
    if (new Set(plan.times.map((/** @type {any} */ item) => item.at)).size < plan.times.length) throw problem(t('The same time is there twice.'));
    if (plan.days.kind === 'week' && !plan.days.on.length) throw problem(t('Choose at least one day of the week.'));
  }
  const amounts = plan.kind === 'times' ? plan.times.map((/** @type {any} */ item) => item.amount) : [plan.amount];
  if (amounts.some((/** @type {unknown} */ amount) => typeof amount !== 'number' || !(amount > 0 && amount <= 1000))) throw problem(t('Enter an amount between 0 and 1,000.'));
  const values = { name: data.name.trim().replace(/\s+/g, ' '), strength: data.strength || null, unit: data.strength ? data.unit.trim() : '', form: data.form, colour: data.colour, note: data.note.trim(), stock: data.stock ?? null, low: data.low || 0, remind: data.remind !== false };
  if (data.id) {
    const old = one(state, data.id);
    if (old.version !== data.version) throw problem(t('This medicine was changed on another device.'), 'changed');
    const changed = JSON.stringify(sorted(planOf(old))) !== JSON.stringify(sorted(plan));
    Object.assign(old, values, { version: old.version + 1 });
    if (changed && !old.archived) { end(old); old.periods.push({ since: now(), until: '', plan }); }
    return old;
  }
  if (state.medicines.length >= MAX_MEDICINES) throw problem(t`The demo holds up to ${MAX_MEDICINES} medicines.`);
  /** @type {Medicine} */
  const medicine = { id: state.last += 1, ...values, photo: '', archived: false, version: 1, created: now(), periods: [{ since: now(), until: '', plan }] };
  state.medicines.push(medicine);
  return medicine;
}

/** The same schedule has the same text, in whatever order its parts came. @param {any} value @returns {any} */
const sorted = value => (Array.isArray(value) ? value.map(sorted) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])])) : value);

/** @param {State} state @param {number} id */
function undo(state, id) {
  const entry = state.entries.find(item => item.id === id);
  if (!entry) throw problem(t('This entry is not there any more.'), 'gone');
  state.entries = state.entries.filter(item => item !== entry);
  const medicine = one(state, entry.medicine);
  if (medicine.stock !== null) medicine.stock = cents(medicine.stock + entry.used);
}

/** @param {State} state @param {any} data */
function record(state, data) {
  const medicine = one(state, data.medicine);
  const present = now();
  const moment = data.day || data.time ? `${data.day || present.slice(0, 10)}T${String(data.time).padStart(5, '0')}` : '';
  if (moment && (!isDay(moment.slice(0, 10)) || !/T([01]\d|2[0-3]):[0-5]\d$/.test(moment))) throw problem(t('Choose a time such as 8:00.'));
  if (moment > present) throw problem(t('Choose a time that is not in the future.'));
  const slot = data.slot || '';
  let at = moment || present;
  let amount = data.amount ?? planOf(medicine).amount ?? 1;
  let day = at.slice(0, 10);
  if (slot) {
    const old = state.entries.find(entry => entry.medicine === medicine.id && entry.slot === slot);
    const planned = expected(medicine, slot, later(slot, 1))[0] || (old && { at: slot, amount: old.amount });
    if (!planned) throw problem(t('This dose is not planned any more.'));
    if (slot.slice(0, 10) > present.slice(0, 10)) throw problem(t('This dose is still to come.'));
    at = moment || (slot < present ? slot : present);
    [amount, day] = [planned.amount, slot.slice(0, 10)];
    if (old) undo(state, old.id);
  }
  if (state.entries.length >= MAX_DOSES) throw problem(t('The demo has no more room for entries.'));
  const used = data.state === 'skipped' || medicine.stock === null ? 0 : Math.min(medicine.stock, amount);
  if (medicine.stock !== null) medicine.stock = cents(medicine.stock - used);
  const entry = { id: state.last += 1, medicine: medicine.id, day, slot, state: data.state, at, amount, used, note: (data.note || '').trim() };
  state.entries.push(entry);
  return line({ ...entry, medicine });
}

// --- Answers ---

/** The day on which a supply falls to the number for reminders. @param {Medicine} medicine */
function empty(medicine) {
  if (medicine.stock === null || medicine.archived) return '';
  let left = medicine.stock;
  const present = now();
  return expected(medicine, present, later(present, AHEAD * 1440)).find(slot => (left -= slot.amount) <= medicine.low)?.at.slice(0, 10) || '';
}

/** @param {Dose[]} doses */
const table = doses => {
  /** @param {string | number} text */
  const cell = text => { const safe = /^[=+\-@\t\r]/.test(String(text)) ? `'${text}` : String(text); return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe; };
  /** @type {Record<string, string>} */
  const words = { taken: t('Taken'), late: t('Taken late'), skipped: t('Left out'), missed: t('Missed'), due: t('Still open'), open: t('Still open') };
  const rows = doses.map(({ medicine, slot, at, amount, state, note }) => [slot.slice(0, 10) || at.slice(0, 10), slot.slice(11), medicine.name, doseOf(medicine), amount, words[state], ['taken', 'late'].includes(state) ? at.replace('T', ' ') : '', note]);
  return `\ufeff${[[t('Day'), t('Planned'), t('Medicine'), t('Dose'), t('Amount'), t('What happened'), t('Taken at'), t('Note')], ...rows].map(row => `${row.map(cell).join(',')}\r\n`).join('')}`;
};

/** @param {State} state @param {Dose[]} doses @param {Medicine[]} medicines */
const complete = (state, doses, medicines) => JSON.stringify({ format: 'veil-meds', version: 1, made: now(),
  medicines: medicines.map(({ id, name, strength, unit, form, colour, note, stock, low, archived, periods }) => ({ id, name, strength, unit, form, colour, instructions: note, supply: stock, remind_at_supply: low, archived, schedules: periods.map(({ since, until, plan }) => ({ since, until: until || null, schedule: plan })) })),
  doses: doses.map(({ medicine, slot, state: what, amount, at, note }) => ({ medicine: medicine.id, planned: slot || null, state: what, amount, at: at || null, note })) }, null, 2);

/** @type {Record<string, (state: State, query: URLSearchParams, data: any) => any>} */
const ANSWERS = {
  day: (state, query) => {
    const day = query.get('day') || today();
    if (!isDay(day)) throw problem(t('There is no such day.'));
    const doses = between(state, day, day, state.medicines);
    const needed = inOrder(state).filter(medicine => !medicine.archived && planOf(medicine).kind === 'needed').map(medicine => {
      const last = state.entries.filter(entry => entry.medicine === medicine.id && entry.state !== 'skipped').map(entry => entry.at).sort().at(-1) || '';
      const { gap } = planOf(medicine);
      return { ...shown(medicine), last, again: last && gap ? later(last, gap * 60) : '', count: doses.filter(dose => dose.medicine === medicine && dose.state !== 'skipped').length };
    });
    const active = state.medicines.filter(medicine => !medicine.archived);
    const coming = inOrder(state).map(medicine => ({ medicine, at: next(medicine) })).filter(({ at }) => at);
    const soonest = coming.map(({ at }) => at).sort()[0];
    const low = active.filter(({ stock, low: least }) => stock !== null && stock <= least).map(medicine => ({ ...shown(medicine), last_refill: refillsOf(state, medicine.id)[0]?.count || 0 }));
    return { low, ...(soonest && { next: { at: soonest, names: coming.filter(({ at }) => at === soonest).map(({ medicine }) => `${medicine.name} ${doseOf(medicine)}`.trim()) } }), doses: doses.map(line), needed, day, today: today(), now: now(), any: state.medicines.some(medicine => !medicine.archived) };
  },
  medicines: state => ({ medicines: inOrder(state).map(medicine => ({ ...shown(medicine), empty: empty(medicine), next: next(medicine), last_refill: refillsOf(state, medicine.id)[0]?.count || 0 })), today: today() }),
  history: (state, query) => {
    const last = [query.get('before') || today(), today()].sort()[0];
    /** @type {Record<string, string[]>} */
    const kinds = { taken: ['taken', 'late'], late: ['late'], skipped: ['skipped'], missed: ['missed'] };
    const wanted = kinds[query.get('state') || ''];
    const first = addDays(last, 1 - (wanted ? FILTERED_DAYS : PAGE_DAYS));
    const medicines = chosen(state, query);
    /** @type {Record<string, ReturnType<typeof line>[]>} */
    const days = {};
    for (const dose of between(state, first, last, medicines)) if (!wanted || wanted.includes(dose.state)) (days[(dose.slot || dose.at).slice(0, 10)] ??= []).push(line(dose));
    const begins = [today(), ...medicines.map(medicine => medicine.created.slice(0, 10)), ...state.entries.map(entry => entry.day)].sort()[0];
    const all = Object.keys(days).sort().reverse();
    const some = all.slice(0, PAGE_DAYS);
    return { days: some.map(day => ({ day, doses: days[day] })), before: all.length > some.length ? addDays(some[some.length - 1], -1) : first > begins ? addDays(first, -1) : '' };
  },
  numbers: (state, query) => numbers(state, chosen(state, query)),
  sheet: (state, query) => {
    const first = addDays(today(), 1 - Number(query.get('days') || 30));
    const medicines = inOrder(state).filter(medicine => !medicine.archived);
    const doses = between(state, first, today(), medicines);
    return { today: today(), first, medicines: medicines.map(medicine => {
      const own = doses.filter(dose => dose.medicine === medicine);
      return { ...shown(medicine), counts: { ...counted(own.filter(dose => dose.slot || dose.state === 'skipped').map(dose => dose.state)), needed: own.filter(dose => !dose.slot && dose.state !== 'skipped').length } };
    }) };
  },
  export: (state, query) => {
    const medicines = chosen(state, query);
    const doses = between(state, query.get('first') || today(), today(), medicines);
    return query.get('form') === 'json' ? { name: t`Medicines until ${today()}.json`, text: complete(state, doses, medicines) } : { name: t`Medicines until ${today()}.csv`, text: table(doses) };
  },
  save: (state, _, data) => ({ medicine: shown(save(state, data)) }),
  archive: (state, _, { id, archived }) => {
    const medicine = one(state, id);
    if (medicine.archived === archived) return {};
    const plan = planOf(medicine);
    if (archived) { end(medicine); if (planOf(medicine) !== plan) medicine.periods.push({ since: now(), until: now(), plan }); } else medicine.periods.push({ since: now(), until: '', plan });
    Object.assign(medicine, { archived, version: medicine.version + 1 });
    return {};
  },
  delete: (state, _, { id }) => { const medicine = one(state, id); state.medicines = state.medicines.filter(item => item !== medicine); state.entries = state.entries.filter(entry => entry.medicine !== id); state.refills = (state.refills || []).filter(refill => refill.medicine !== id); return {}; },
  refill: (state, _, { id, count }) => {
    if (typeof count !== 'number' || !(count >= 0 && count <= 1_000_000)) throw problem(t('Enter how many you got.'));
    const medicine = one(state, id);
    Object.assign(medicine, { stock: cents((medicine.stock || 0) + count), version: medicine.version + 1 });
    state.refills = [...state.refills || [], { id: state.last += 1, medicine: id, at: now(), count, stock: /** @type {number} */ (medicine.stock) }].slice(-200);
    return { medicine: shown(medicine) };
  },
  'refill/undo': (state, _, { id }) => {
    const refill = (state.refills || []).find(one => one.id === id);
    if (!refill) throw problem(t('This entry is not there any more.'), 'gone');
    state.refills = state.refills.filter(one => one !== refill);
    const medicine = one(state, refill.medicine);
    if (medicine.stock !== null) Object.assign(medicine, { stock: cents(Math.max(0, medicine.stock - refill.count)), version: medicine.version + 1 });
    return {};
  },
  write: (state, _, data) => ({ dose: record(state, data) }),
  undo: (state, _, { id }) => { undo(state, id); return {}; },
};

/** Those in use first, each in the order of their names. @param {State} state */
const inOrder = state => [...state.medicines].sort((a, b) => Number(a.archived) - Number(b.archived) || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : a.id - b.id));
/** @param {State} state @param {URLSearchParams} query */
const chosen = (state, query) => (Number(query.get('medicine')) ? [one(state, query.get('medicine'))] : inOrder(state));

/** @type {import('./api.js').Tool} */
export function meds(path, query, data) {
  const state = kept.read();
  const [, id] = /^medicine\/(\d+)$/.exec(path) || [];
  if (id) return { medicine: shown(one(state, id)), today: today() };
  const [, refilled] = /^refills\/(\d+)$/.exec(path) || [];
  if (refilled) return { refills: refillsOf(state, one(state, refilled).id).map(({ medicine: _, ...refill }) => refill) };
  if (path === 'photo') throw notHere();
  if (!Object.hasOwn(ANSWERS, path)) return undefined;
  const answer = structuredClone(ANSWERS[path](state, query, data));
  if (data) kept.write(state);
  return answer;
}

/** What Calendar shows of it, like ``dated_items`` of the addon. @param {string} feed @param {string} first @param {string} last */
export function medsDates(feed, first, last) {
  const state = kept.read();
  if (feed === 'refills') return state.medicines.flatMap(medicine => { const day = empty(medicine); return day && day >= first && day <= last ? [{ title: t`Refill ${medicine.name} ${doseOf(medicine)}`.trim(), day, time: '', until: '', text: t('The supply will run low.'), path: `medicine/${medicine.id}`, icon: 'package', done: false }] : []; });
  /** @type {Record<string, string>} */
  const words = { taken: t('Taken'), late: t('Taken late'), skipped: t('Left out'), missed: t('Missed') };
  return between(state, first, last, state.medicines).map(dose => { const at = dose.slot || dose.at; return { title: `${dose.medicine.name} ${doseOf(dose.medicine)}`.trim(), day: at.slice(0, 10), time: at.slice(11), until: '', text: words[dose.state] || '', path: `day/${at.slice(0, 10)}`, icon: 'pill', done: ['taken', 'late'].includes(dose.state) }; });
}

/** Medicines whose words fit, for the search. @param {(...texts: string[]) => boolean} fits */
export const findMedicines = fits => inOrder(kept.read()).filter(medicine => fits(medicine.name, medicine.note, doseOf(medicine))).map(medicine => ({ title: `${medicine.name} ${doseOf(medicine)}`.trim(), text: medicine.archived ? 'Not taken any more' : medicine.note, icon: 'pill', path: `medicine/${medicine.id}` }));
