/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How well each character is known, like addons/kana/progress.py.

import { LANGUAGE } from '../kit/i18n.js';
import { keep } from './store.js';

const WEIGHT = 0.35;
const STRONG = 0.8;
const DAY = 86400;
/** How long a character stays away, in seconds. */
const WAITS = [600, ...[1, 3, 7, 16, 35, 90].map(days => days * DAY - DAY / 4)];
const PREFS = { path: 'guided', script: 'h', rows: ['h-a'], length: 20, outline: true, typing: false, latin: true, meaning: true, keep: false };
const kept = keep('kana', () => ({
  prefs: PREFS,
  progress: /** @type {Record<string, Record<string, { seen: number, correct: number, score: number, last: number }>>} */ ({}),
  reviews: /** @type {Record<string, { step: number, due: number }>} */ ({}),
  speed: /** @type {Record<string, number>} */ ({}),
  mixups: /** @type {{ id: string, other: string, times: number }[]} */ ([]),
}));
/** @type {Promise<any> | null} */
let content = null;
const round = (/** @type {number} */ value) => Math.round(value * 1e4) / 1e4;
const order = (/** @type {string} */ a, /** @type {string} */ b) => (a < b ? -1 : a > b ? 1 : 0);

/** What somebody kept before a new version may not have all parts. */
const read = () => { const now = kept.read(); now.prefs = { ...PREFS, ...now.prefs }; now.reviews ??= {}; now.speed ??= {}; return now; };

function state() {
  const { prefs, progress, mixups, reviews, speed } = read();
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
  return { reviews: { due, next: due.length || !waiting.length ? null : waiting[0][1].due }, speed: { best: Math.max(0, ...Object.values(speed)), today: speed[today()] || 0 }, prefs, progress: all, weakest, keepers: [], mixups: [...mixups].sort((a, b) => b.times - a.times || order(a.id, b.id) || order(a.other, b.other)).slice(0, 30) };
}

const today = () => new Date().toDateString();

/** @param {{ id: string, skill: string, right: boolean, other?: string | null }} answer */
function take({ id, skill, right, other }) {
  const now = read();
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
export function kana(path, _, data) {
  if (path === 'content') return (content ??= fetch(`demo/kana.${LANGUAGE}.json`).then(reply => reply.json()));
  const now = read();
  if (path === 'prefs') Object.assign(now.prefs, data.prefs, data.prefs.rows ? { rows: [...new Set(data.prefs.rows)].sort() } : {});
  else if (path === 'answer') data.answers.forEach(take);
  else if (path === 'practised') { if (data.speed) now.speed[today()] = Math.max(now.speed[today()] || 0, data.speed); } else if (path === 'reset') Object.assign(now, { progress: {}, mixups: [], reviews: {}, speed: {} });
  else if (path !== 'state') return undefined;
  kept.write(now);
  return state();
}
