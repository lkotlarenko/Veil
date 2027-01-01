/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Live news from Veil. Only connected while the page is visible. If messages of this browser are on, one page stays
// connected in the background, never all of them.

import { api, isAlone } from './api.js';
import { memory } from './memory.js';

/**
 * @typedef {{ id: string, addon: string, kind: string, title: string, state: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled',
 *   done: number, total: number, part: number, current: string, result: any, file: string, size: number, error: string, created: number, expires: number | null, patient?: boolean, slower?: boolean, aside?: boolean }} Job ``patient`` work waits until the computer has time. What is
 *   ``aside`` belongs to a page that shows it, such as an answer that is being written, and is in no list of tasks.
 */

/** @type {Map<string, Job>} */
export const jobs = new Map();
/** The tasks that people see in lists. */
export const listedJobs = () => [...jobs.values()].filter(job => !job.aside);
const changes = new EventTarget();
/** @type {EventSource | null} */
let source = null;
/** The last event that the first answers of Veil already contain, so that the page does not load everything twice. */
let known = '';

/**
 * Run a function whenever something changes: "jobs", "paired", "addons", "badge", "themes", "moved", "notifications", "note", "job:<id>" or "addon:<id>".
 * After "missed", everything may have changed, because the page was not connected for a while.
 * @param {string} kind
 * @param {(detail: any) => void} handler
 * @returns {() => void} stops it again
 */
export function onNews(kind, handler) {
  const listener = (/** @type {Event} */ event) => handler(/** @type {CustomEvent} */ (event).detail);
  changes.addEventListener(kind, listener);
  return () => changes.removeEventListener(kind, listener);
}

/** Only pages of addons by others hear news from somebody else. @param {string} kind @param {any} [detail] */
export function tell(kind, detail) { changes.dispatchEvent(new CustomEvent(kind, { detail })); }

/** @type {Record<Job['state'], number>} */
const STAGE = { queued: 0, running: 1, succeeded: 2, failed: 2, cancelled: 2 };

/** @param {Job} job */
export function noteJob(job) {
  const before = jobs.get(job.id)?.state;
  // Answers and events overtake each other, so an older state may arrive late.
  if (before && STAGE[before] > STAGE[job.state]) return;
  jobs.set(job.id, job);
  tell('jobs');
  tell(`job:${job.id}`, job);
  if (before && before !== job.state && isFinished(job)) tell('finished', job);
}

/** @param {Job} job */
export function isFinished(job) { return !['queued', 'running'].includes(job.state); }

async function loadJobs() {
  const before = [...jobs.keys()]; // Jobs that begin while we wait are missing in the answer.
  const reply = await api('/api/jobs');
  const known = new Set(reply.jobs.map((/** @type {Job} */ job) => job.id));
  for (const id of before) if (!known.has(id)) jobs.delete(id);
  reply.jobs.forEach(noteJob);
  tell('jobs');
}

function connect() {
  if (source || (document.hidden && !background) || isAlone()) return;
  const first = !!known; // Later, only the browser knows what came last.
  source = new EventSource(`/api/events${first ? `?after=${encodeURIComponent(known)}` : ''}`);
  known = '';
  source.addEventListener('hello', event => {
    const { complete, port } = JSON.parse(event.data);
    if (!complete || first) loadJobs().catch(() => {});
    if (!complete) tell('missed');
    tell('moved', port);
  });
  source.addEventListener('moved', event => tell('moved', JSON.parse(event.data).port));
  source.addEventListener('addons', () => tell('addons'));
  source.addEventListener('themes', () => tell('themes'));
  source.addEventListener('shares', event => tell('shares', JSON.parse(event.data)));
  source.addEventListener('note', event => tell('note', JSON.parse(event.data)));
  for (const kind of ['services', 'backup', 'notifications', 'users']) source.addEventListener(kind, () => tell(kind));
  source.addEventListener('job', event => noteJob(JSON.parse(event.data)));
  source.addEventListener('job-removed', event => { jobs.delete(JSON.parse(event.data).id); tell('jobs'); });
  source.addEventListener('addon', event => { const { addon, data } = JSON.parse(event.data); tell(`addon:${addon}`, data); });
  source.addEventListener('badge', event => tell('badge', JSON.parse(event.data)));
  source.addEventListener('paired', event => tell('paired', JSON.parse(event.data)));
  source.addEventListener('error', () => {
    // The browser tries again by itself, except after an answer like "please log in".
    if (source?.readyState === EventSource.CLOSED) { disconnect(); setTimeout(connect, 15000); }
  });
}

function disconnect() {
  source?.close();
  source = null;
}

const STAY = 'veil.background';
/** Every page that can be seen holds this lock. */
export const WATCHED = 'veil-watched';
const TURN = 'veil-background';
/** Whether this is the page that stays connected in the background. */
let background = false;
/** Ends what this page holds or waits for. */
let over = new AbortController();

/** This belongs to the address of Veil, like the permission of the browser. It never moves to another one. */
export function staysConnected() { try { return memory.getItem(STAY) === 'on'; } catch { return false; } }

/** @param {boolean} on */
export function stayConnected(on) {
  try { if (on) memory.setItem(STAY, 'on'); else memory.removeItem(STAY); } catch { /* Then it ends with this page. */ }
  settle();
}

/** Connect or not, depending on who can see this page. */
function settle() {
  over.abort();
  over = new AbortController();
  const { signal } = over;
  const until = () => new Promise(resolve => { signal.addEventListener('abort', resolve, { once: true }); });
  const wanted = staysConnected() && 'locks' in navigator;
  background = false;
  if (!document.hidden) {
    connect();
    if (wanted) navigator.locks.request(WATCHED, { mode: 'shared', signal }, until).catch(() => {});
    return;
  }
  disconnect();
  if (wanted) navigator.locks.request(TURN, { signal }, () => { background = true; connect(); return until(); }).catch(() => {});
}

/** @param {string} [after] the last event that the page knows about */
export function startEvents(after = '') {
  known = after;
  document.addEventListener('visibilitychange', settle);
  addEventListener('pagehide', disconnect);
  addEventListener('pageshow', settle);
  addEventListener('storage', event => { if (event.key === memory.place(STAY)) settle(); });
  settle();
}
