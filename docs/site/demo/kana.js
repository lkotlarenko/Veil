/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How well each character is known and how far somebody came on the path, like addons/kana/progress.py and walked.py.

import { VeilError } from '../kit/api.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { keep } from './store.js';

const WEIGHT = 0.35;
const STRONG = 0.8;
const KNOWN = 0.5;
// Of the path: how much of a test has to be right, when a lesson went well, and the points for its end.
const [PASS, GOOD, MASTERED, LEAST, EXTRA] = [0.8, 0.9, 2, 10, 5];
const DAY = 86400;
/** How long a character stays away, in seconds. */
const WAITS = [600, ...[1, 3, 7, 16, 35, 90].map(days => days * DAY - DAY / 4)];
const PREFS = { path: 'guided', script: 'h', rows: ['h-a'], length: 20, outline: true, typing: false, latin: true, meaning: true, keep: false, goal: 30, furigana: true };
const kept = keep('kana', () => ({
  prefs: PREFS,
  progress: /** @type {Record<string, Record<string, { seen: number, correct: number, score: number, last: number }>>} */ ({}),
  reviews: /** @type {Record<string, { step: number, due: number }>} */ ({}),
  speed: /** @type {Record<string, number>} */ ({}),
  things: /** @type {Record<string, { step: number, due: number }>} */ ({}),
  lessons: /** @type {Record<string, { times: number, good: number }>} */ ({}),
  points: /** @type {Record<string, number>} */ ({}),
  days: /** @type {number[]} */ ([]),
  mixups: /** @type {{ id: string, other: string, times: number }[]} */ ([]),
}));
/** @type {Promise<any> | null} */
let content = null;
const round = (/** @type {number} */ value) => Math.round(value * 1e4) / 1e4;
const order = (/** @type {string} */ a, /** @type {string} */ b) => (a < b ? -1 : a > b ? 1 : 0);

/** What somebody kept before a new version may not have all parts. */
const read = () => { const now = kept.read(); now.prefs = { ...PREFS, ...now.prefs }; now.reviews ??= {}; now.speed ??= {}; now.things ??= {}; now.lessons ??= {}; now.points ??= {}; now.days ??= []; return now; };

/** The day as a whole number, so that days in a row are easy to count. */
const dayNumber = () => { const now = new Date(); return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / (DAY * 1000); };
const noteDay = (/** @type {ReturnType<typeof read>} */ now) => { const day = dayNumber(); if (!now.days.includes(day)) now.days.push(day); };
const lessons = async () => /** @type {{ id: string, kind: string, items: string[] }[]} */ ((await material()).units.flatMap((/** @type {any} */ unit) => unit.lessons));
const material = () => (content ??= fetch(`demo/kana.${LANGUAGE}.json`).then(reply => reply.json()));

/** @param {ReturnType<typeof read>} now @param {Record<string, { skills: Record<string, number> }>} progress */
async function walk(now, progress) {
  /** @type {Record<string, string>} */
  const found = {};
  let locked = false;
  for (const { id, kind, items } of await lessons()) {
    const row = now.lessons[id];
    if (row?.good >= MASTERED) found[id] = 'mastered';
    else if (row?.times || (kind === 'kana' && items.every(item => progress[item]?.skills.read >= KNOWN))) found[id] = 'done';
    else if (row) found[id] = 'skipped';
    else { found[id] = locked ? 'locked' : 'open'; locked = true; }
  }
  const day = dayNumber();
  const practised = now.days.includes(day);
  let streak = 0;
  for (let at = practised ? day : day - 1; now.days.includes(at); at -= 1) streak += 1;
  const time = Date.now() / 1000;
  return {
    lessons: found, due: Object.entries(now.things).filter(([, item]) => item.due <= time).sort(([a, one], [b, other]) => one.due - other.due || order(a, b)).map(([id]) => id),
    points: Object.values(now.points).reduce((sum, count) => sum + count, 0), today: now.points[day] || 0, streak, practised,
  };
}

/** Everything before this lesson is open, without points. @param {ReturnType<typeof read>} now @param {string} until */
async function skip(now, until) {
  for (const { id } of await lessons()) { if (id === until) return; now.lessons[id] ??= { times: 0, good: 0 }; }
}

/** The end of a lesson, a test or a review. @param {ReturnType<typeof read>} now @param {any} data */
async function finish(now, { lesson, answers, kana: signs }) {
  const known = (await lessons()).find(one => one.id === lesson);
  const all = answers.length + signs.length;
  if (!all) throw new VeilError(t('Veil could not read this answer.'), '');
  const time = Date.now() / 1000;
  signs.forEach((/** @type {any} */ answer) => take(answer, now));
  for (const { id, right } of answers) {
    const row = now.things[id];
    if (right && row && row.due > time) continue;
    const step = right ? Math.min((row?.step ?? 0) + 1, WAITS.length - 1) : 0;
    now.things[id] = { step, due: time + WAITS[step] };
  }
  noteDay(now);
  const right = [...answers, ...signs].filter(answer => answer.right).length;
  const share = right / all;
  const passed = known?.kind !== 'check' || (share >= PASS && all >= LEAST);
  const points = right + EXTRA * Number(passed) + EXTRA * Number(share === 1);
  now.points[dayNumber()] = (now.points[dayNumber()] || 0) + points;
  if (known && passed) {
    const row = now.lessons[known.id] ??= { times: 0, good: 0 };
    row.times += 1;
    row.good += Number(share >= GOOD);
    if (known.kind === 'check') await skip(now, known.id);
  }
  return { points, passed, share: round(share) };
}

async function state() {
  const own = read();
  const { prefs, progress, mixups, reviews, speed } = own;
  const now = Date.now() / 1000;
  const waiting = Object.entries(reviews).sort(([a, one], [b, other]) => one.due - other.due || order(a, b));
  const due = waiting.filter(([, item]) => item.due <= now).map(([id]) => id);
  const all = Object.fromEntries(Object.entries(progress).map(([id, skills]) => {
    const rows = Object.values(skills);
    const sum = (/** @type {(row: typeof rows[0]) => number} */ part) => rows.reduce((total, row) => total + part(row), 0);
    return [id, {
      seen: sum(row => row.seen), correct: sum(row => row.correct), last: Math.max(...rows.map(row => row.last)),
      skills: Object.fromEntries(Object.entries(skills).map(([skill, row]) => [skill, round(row.score)])),
      score: round(sum(row => round(row.score)) / rows.length),
    }];
  }));
  const weakest = Object.keys(all).filter(id => all[id].score < STRONG)
    .sort((a, b) => all[a].score - all[b].score || all[b].seen - all[a].seen || order(a, b)).slice(0, 20);
  return { walk: await walk(own, all), reviews: { due, next: due.length || !waiting.length ? null : waiting[0][1].due }, speed: { best: Math.max(0, ...Object.values(speed)), today: speed[today()] || 0 }, prefs, progress: all, weakest, keepers: [], mixups: [...mixups].sort((a, b) => b.times - a.times || order(a.id, b.id) || order(a.other, b.other)).slice(0, 30) };
}

const today = () => new Date().toDateString();

/** @param {{ id: string, skill: string, right: boolean, other?: string | null }} answer @param {ReturnType<typeof read>} now */
function take({ id, skill, right, other }, now) {
  const row = (now.progress[id] ??= {})[skill] ??= { seen: 0, correct: 0, score: 0, last: 0 };
  row.seen += 1;
  row.correct += Number(right);
  row.score += (Number(right) - row.score) * WEIGHT;
  row.last = Date.now() / 1000;
  const plan = now.reviews[id];
  if (!right || !plan || plan.due <= row.last) {
    const step = right ? Math.min((plan?.step ?? 0) + 1, WAITS.length - 1) : 0;
    now.reviews[id] = { step, due: row.last + WAITS[step] };
  }
  if (!right && other && other !== id) {
    const known = now.mixups.find(item => item.id === id && item.other === other);
    if (known) known.times += 1; else now.mixups.push({ id, other, times: 1 });
  } else if (right) {
    now.mixups.forEach(item => { if (item.id === id) item.times -= 1; });
    now.mixups = now.mixups.filter(item => item.times > 0);
  }
}

/** @type {import('./api.js').Tool} */
export async function kana(path, _, data) {
  if (path === 'content') return material();
  if (path === 'lesson' || path === 'open') await material(); // So that nothing else is kept in between.
  const now = read();
  let result;
  if (path === 'prefs') Object.assign(now.prefs, data.prefs, data.prefs.rows ? { rows: [...new Set(data.prefs.rows)].sort() } : {});
  else if (path === 'answer') { data.answers.forEach((/** @type {any} */ answer) => take(answer, now)); noteDay(now); }
  else if (path === 'practised') { noteDay(now); if (data.speed) now.speed[today()] = Math.max(now.speed[today()] || 0, data.speed); } else if (path === 'reset') Object.assign(now, { progress: {}, mixups: [], reviews: {}, speed: {}, things: {}, lessons: {}, points: {}, days: [] });
  else if (path === 'lesson') result = await finish(now, data);
  else if (path === 'open') await skip(now, (await material()).units.find((/** @type {any} */ unit) => unit.id === data.unit).lessons[0].id);
  else if (path !== 'state') return undefined;
  kept.write(now);
  return result ? { ...await state(), result } : state();
}
