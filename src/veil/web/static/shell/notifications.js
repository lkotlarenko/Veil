/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The bell in the navigation and the list behind it. Every device shows the same list.

import { attempt } from '../kit/attempt.js';
import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { LOCALE, t } from '../kit/i18n.js';
import { alertsOn, followAlerts, isWatched, showAlert, shownAlerts, tidyAlerts } from './alerts.js';

/**
 * @typedef {{ id: string, source: string, name: string, icon: string, title: string, text: string, private: string, href: string, more: number,
 *   created: number, due: number, seen: boolean, returns: number, actions: { id: string, label: string }[] }} Note
 * ``returns`` is when a note that somebody put off comes back. ``href`` is a place in Veil.
 * @typedef {{ on: boolean, notes: Note[], new: number, quiet: boolean, here: boolean }} Notes ``here``: this browser runs on the computer of Veil.
 * @typedef {{ note: Note, quiet: boolean, told: boolean, host: boolean, inside: boolean, outside: import('./alerts.js').Outside }} News
 */

const API = '/api/notifications';
const WAITS = /** @type {const} */ ([['minutes', t('10 minutes')], ['hour', t('1 hour')], ['morning', t('Tomorrow morning')]]);

/** @param {number} seconds */
export function moment(seconds) {
  const date = new Date(seconds * 1000);
  const today = date.toDateString() === new Date().toDateString();
  return date.toLocaleString(LOCALE, today ? { timeStyle: 'short' } : { dateStyle: 'medium', timeStyle: 'short' });
}

/** @param {{ get: () => Notes, use: (next: Notes) => void, watch: (draw: () => void) => void }} center */
function openList({ get, use, watch }) {
  const list = h('ul', { class: 'list' });
  const later = h('ul', { class: 'list' });
  const laterPart = h('section', { class: 'stack fill' }, h('h3', {}, t('Later')), later);
  const quiet = h('p', { class: 'soft small' });
  const all = button({ label: t('Clear all'), icon: 'trash', onClick: () => { void send('clear', {}); } });
  /** What was new when somebody opened the list. It stays marked until the list closes. @type {Set<string>} */
  const fresh = new Set();
  let putOff = '';

  /** @param {string} path @param {Record<string, unknown>} data */
  const send = (path, data) => attempt(async () => { use(await api(`${API}/${path}`, data)); draw(); });

  /** @param {Note} note */
  const item = note => {
    const open = putOff === note.id;
    const about = (/** @type {string} */ what) => `${what}: ${note.title}`;
    return h('li', { data: { note: note.id } }, h('div', { class: 'stack stack-tight fill grow' },
      h('div', { class: 'row row-apart' },
        h('p', { class: 'row soft small grow' }, icon(note.icon), h('span', {}, `${note.name} · ${moment(note.returns || note.due || note.created)}`), fresh.has(note.id) && h('b', { class: 'badge' }, t('New'))),
        button({ label: about(t('Clear')), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void send('act', { id: note.id, action: 'clear' }); } })),
      h('p', {}, h('strong', {}, note.title)),
      note.text && h('p', {}, note.text), note.private && h('p', { class: 'soft' }, note.private),
      h('div', { class: 'row' },
        note.href && h('a', { class: 'button', href: `#/${note.href}`, 'aria-label': about(t('Open')), on: { click: () => dialog.close() } }, t('Open')),
        note.actions.map(action => button({ label: action.label, about: about(action.label), onClick: () => { void send('act', { id: note.id, action: action.id }); } })),
        !note.returns && h('button', { type: 'button', class: 'button', 'aria-expanded': open, 'aria-label': about(t('Snooze')), on: { click: () => { putOff = open ? '' : note.id; draw(); if (putOff) /** @type {HTMLElement | null} */ (list.querySelector('[data-wait]'))?.focus(); } } }, icon('clock'), t('Snooze'))),
      open && !note.returns && h('div', { class: 'choice', role: 'group', 'aria-label': about(t('Snooze')) },
        WAITS.map(([wait, label]) => h('button', { type: 'button', data: { wait }, on: { click: () => attempt(async () => {
          await api(`${API}/snooze`, { id: note.id, wait });
          putOff = '';
          use(await api(API));
          draw();
        }) } }, label)))));
  };

  /** Draw everything again. The focus stays at the same button, or goes on to what is now in its place. */
  const draw = () => {
    const notes = get().notes;
    notes.filter(note => !note.seen).forEach(note => fresh.add(note.id));
    if (get().new) void api(`${API}/seen`, {}).then(use).catch(() => {});
    const active = /** @type {HTMLElement | null} */ (document.activeElement);
    const row = /** @type {HTMLElement | null} */ (active?.closest('[data-note]'));
    const at = row ? [...dialog.body.querySelectorAll('[data-note]')].indexOf(row) : -1;
    const name = active?.getAttribute('aria-label') || active?.textContent;
    const [now, off] = [notes.filter(note => !note.returns), notes.filter(note => note.returns)];
    fill(list, now.length ? now.map(item) : h('li', { class: 'soft' }, t('Nothing new. What your tools tell you appears here.')));
    fill(later, off.map(item));
    laterPart.hidden = !off.length;
    all.hidden = !notes.length;
    fill(quiet, get().quiet && t('It is quiet time. New notifications are collected here and nothing pops up.'));
    quiet.hidden = !get().quiet;
    if (active?.isConnected && !active.closest('[hidden]')) return;
    const rows = [...dialog.body.querySelectorAll('[data-note]')];
    const same = rows.find(other => /** @type {HTMLElement} */ (other).dataset.note === row?.dataset.note);
    const buttons = /** @type {HTMLElement[]} */ ([...(same || rows[Math.min(Math.max(at, 0), rows.length - 1)])?.querySelectorAll('a, button') || []]);
    (buttons.find(other => (other.getAttribute('aria-label') || other.textContent) === name) || buttons[0] || settings).focus();
  };

  const settings = h('a', { class: 'button', href: '#/settings/notifications', on: { click: () => dialog.close() } }, icon('settings'), t('Settings'));
  const dialog = openDialog({ title: t('Notifications'), className: 'notes-list', content: [quiet, list, laterPart, h('div', { class: 'dialog-actions' }, settings, all)] });
  draw();
  watch(draw);
  void dialog.closed.then(() => watch(() => {}));
}

/** The bell. It is only there while notifications are on. @param {boolean} live The website has no notifications. */
export function notificationsButton(live) {
  /** @type {Notes} */
  let state = { on: false, notes: [], new: 0, quiet: false, here: false };
  const sign = h('b', { class: 'sign', hidden: true });
  const element = h('button', { type: 'button', class: 'nav-item', hidden: true, on: { click: () => openList({ get: () => state, use, watch: next => { redraw = next; } }) } }, icon('bell'), h('span', { class: 'cut' }, t('Alerts')), sign);
  /** Draws the open list again. @type {() => void} */
  let redraw = () => {};
  let loading = false;
  let again = false;

  /** @param {Notes} next */
  const use = next => {
    state = next;
    element.hidden = !next.on;
    sign.textContent = next.new > 9 ? '9+' : next.new ? String(next.new) : '';
    sign.hidden = !next.new;
  };
  /** However much happens at once, there is never more than one question on its way. */
  const load = async () => {
    if (loading) { again = true; return; }
    loading = true;
    try {
      do {
        again = false;
        const shown = await shownAlerts().catch(() => []);
        /** @type {Notes} */
        const next = await api(API);
        use(next);
        redraw();
        void tidyAlerts(shown, next.notes.filter(note => !note.returns).map(note => note.id)).catch(() => {});
      } while (again);
    } catch { /* The next news bring everything. */ } finally { loading = false; }
  };

  /** @param {News} news */
  const say = async ({ note, quiet, told, host, inside, outside }) => {
    void load();
    // The computer itself shows it already, right next to this page.
    if (quiet || (host && state.here)) return;
    if (!document.hidden) {
      if (!told && inside) toast(`${note.name}: ${note.title}`, note.href ? { action: { label: t('Open'), run: () => { location.hash = `#/${note.href}`; } } } : {});
    } else if (alertsOn() && !(await isWatched())) await showAlert(note.id, note.href, outside);
  };

  if (!live) return element;
  onNews('notifications', () => { void load(); });
  onNews('missed', () => { void load(); });
  onNews('note', news => { say(news).catch(() => {}); });
  followAlerts();
  void load();
  return element;
}
