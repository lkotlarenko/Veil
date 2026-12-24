/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The search over everything: tools and settings are found right here, and what is inside of the addons by asking them.

import { isMac, perform } from '../input/actions.js';
import { api } from '../kit/api.js';
import { showModal } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { inOrder } from './home-choices.js';
import { findSettings, plain } from './settings-map.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ title: string, text: string, icon: string, path: string }} Hit */
/** @typedef {{ addon: string, name: string, icon: string, items: Hit[] }} Group */

const PAUSE = 120;
const MOST_TOOLS = 8;
const MOST_SETTINGS = 6;
const LONGEST = 100;

/** What to press, for people. */
export const SHORTCUT = isMac ? '⌘ K' : 'Ctrl K';

/** Addons and the places in them that are always there. @param {AddonList} list @param {string} text @returns {Hit[]} */
export function findTools(list, text) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  const all = inOrder(list).filter(addon => addon.has_page).flatMap(addon => [
    { title: addon.name, text: addon.description, icon: addon.icon, path: addon.id, words: '', level: 0 },
    ...(addon.shortcuts || []).map(({ title, text: about, words: more, icon: sign, path }) => ({ title, text: about ? `${addon.name} · ${about}` : addon.name, icon: sign || addon.icon, path: `${addon.id}/${path}`, words: more, level: 1 })),
  ]);
  if (!words.length) return all.filter(item => !item.level);
  /** Names count most, then other names for the same thing, then the description. @param {typeof all[number]} item */
  const rank = item => {
    const title = plain(item.title);
    if (title.startsWith(words[0])) return item.level;
    if (words.every(word => title.includes(word))) return 2 + item.level;
    return words.every(word => ` ${title} ${plain(item.words)}`.includes(` ${word}`)) ? 4 : 5;
  };
  return all.filter(item => { const inside = plain(`${item.title} ${item.words} ${item.text}`); return words.every(word => inside.includes(word)); })
    .map(item => ({ item, rank: rank(item) })).sort((a, b) => a.rank - b.rank).slice(0, MOST_TOOLS).map(({ item }) => item);
}

/** The own search field of the page that is open, if it has one. @returns {HTMLInputElement | null} */
function fieldOfPage() {
  const fields = /** @type {NodeListOf<HTMLInputElement>} */ (document.querySelectorAll('main [data-search]'));
  return [...fields].find(field => field.checkVisibility() && !field.disabled) || null;
}

/**
 * @param {{ list: () => AddonList, go: (path: string) => void }} shell
 */
export function openSearch({ list, go }) {
  const own = fieldOfPage();
  let over = false;
  /** @type {number | undefined} */
  let timer;
  let asking = false;
  /** Somebody pressed Enter before there was an answer. */
  let wanted = false;
  /** What happens after this is closed. @type {(() => void) | null} */
  let next = null;
  /** What the shown answer belongs to. */
  let asked = '';
  let failed = false;
  /** @type {Group[]} */
  let groups = [];

  const field = h('input', { class: 'input', type: 'search', placeholder: 'Search in Veil', 'aria-label': 'Search in Veil', autocomplete: 'off', autocapitalize: 'off', spellcheck: false, enterKeyHint: 'go', maxLength: LONGEST, data: { search: '', first: '' } });
  const status = h('p', { class: 'soft small find-status', role: 'status' });
  const results = h('div', { class: 'find-results' });
  const close = button({ label: 'Close', icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => element.close() });
  const element = h('dialog', { class: 'dialog find', 'aria-label': 'Search' }, h('div', { class: 'find-head' }, h('form', { class: 'search grow', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); openFirst(); } } }, icon('search'), field), close), h('div', { class: 'dialog-body' }, status, results));

  /** @param {string} name @param {Hit[]} hits */
  const section = (name, hits) => h('section', { class: 'find-group', 'aria-label': name }, h('h2', { class: 'soft small' }, name),
    h('ul', {}, hits.map(hit => h('li', {}, h('a', { class: 'find-hit', href: `#/${hit.path}`, on: { click: (/** @type {MouseEvent} */ event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      element.close();
      go(hit.path);
    } } }, icon(hit.icon), h('span', { class: 'find-text' }, h('span', { class: 'cut' }, hit.title), hit.text && h('span', { class: 'soft small cut' }, hit.text)))))));

  /** Look in the page that is open. */
  const inPage = () => {
    if (!own) return null;
    const words = field.value.trim();
    return h('section', { class: 'find-group', 'aria-label': 'On this page' }, h('ul', {}, h('li', {}, h('button', { type: 'button', class: 'find-hit', on: { click: () => useField(words) } }, icon('corner-down-left'),
      h('span', { class: 'find-text' }, h('span', { class: 'cut' }, own.placeholder || own.getAttribute('aria-label') || 'Search on this page'), h('span', { class: 'soft small cut' }, words ? `“${words}” on this page` : 'Only on this page'))))));
  };
  /** @param {string} words */
  const useField = words => {
    const typing = document.documentElement.dataset.keys === 'open';
    next = () => {
      if (!own?.isConnected) return;
      own.focus();
      if (words) { own.value = words; own.dispatchEvent(new Event('input', { bubbles: true })); }
      if (typing) perform('keyboard');
    };
    element.close();
  };

  /** With a gamepad, the first result is only selected, because the keyboard covered the results until now. */
  const openFirst = () => {
    const first = /** @type {HTMLElement | null} */ (results.querySelector('.find-hit'));
    wanted = !first && field.value.trim() !== asked;
    if (document.documentElement.dataset.input === 'gamepad') first?.focus(); else first?.click();
  };

  const draw = () => {
    const text = field.value.trim();
    const at = document.activeElement instanceof HTMLAnchorElement && results.contains(document.activeElement) ? document.activeElement.getAttribute('href') : '';
    const tools = findTools(list(), text);
    const settings = text ? findSettings(list(), text, MOST_SETTINGS).map(place => ({ title: place.title, text: place.where, icon: place.icon, path: `settings/${place.path}` })) : [];
    const inside = text && groups.length ? groups : [];
    const count = tools.length + settings.length + inside.reduce((sum, group) => sum + group.items.length, 0);
    fill(results, !text && inPage(), tools.length > 0 && section(text ? 'Tools' : 'Your tools', tools),
      inside.map(group => section(group.name, group.items.map(item => ({ ...item, path: `${group.addon}/${item.path}` })))),
      settings.length > 0 && section('Settings', settings), !!text && inPage());
    const waiting = text !== asked;
    const said = !text ? '' : !count ? (waiting ? 'Searching…' : `Nothing was found for “${text}”. Try another word, or fewer letters.`) : `${count} ${count === 1 ? 'result' : 'results'}${failed && !waiting ? '. Not everything could be searched.' : ''}`;
    if (status.textContent !== said) status.textContent = said;
    status.classList.toggle('hidden-label', !!count && !(failed && !waiting));
    if (at) /** @type {HTMLElement} */ (results.querySelector(`[href="${CSS.escape(at)}"]`) || field).focus({ preventScroll: true });
  };

  /** Only one question at a time. The next one is about what is in the field then. */
  const ask = async () => {
    const text = field.value.trim();
    if (asking || over || text === asked) return;
    if (!text) { asked = ''; groups = []; failed = false; draw(); return; }
    asking = true;
    try {
      const reply = await api(`/api/search?${new URLSearchParams({ text })}`);
      ({ groups } = reply);
      failed = !reply.complete;
    } catch { groups = []; failed = true; }
    asking = false;
    asked = text;
    if (over) return;
    draw();
    if (field.value.trim() !== asked) void ask(); else if (wanted) openFirst();
  };

  field.addEventListener('input', () => {
    wanted = false;
    // On the on-screen keyboard, the search button is the space.
    if (own && field.value === ' ' && document.documentElement.dataset.keys === 'open') { useField(''); return; }
    clearTimeout(timer);
    timer = window.setTimeout(() => { void ask(); }, PAUSE);
    draw();
    element.querySelector('.dialog-body')?.scrollTo(0, 0);
  });
  field.addEventListener('keydown', event => {
    if (event.key === '/' && own && !field.value) { event.preventDefault(); useField(''); return; }
    // Otherwise the browser would only empty the field.
    if (event.key === 'Escape' && !event.isComposing) { event.preventDefault(); event.stopPropagation(); element.close(); }
  });
  // Whoever goes on typing wants to change the words.
  results.addEventListener('keydown', event => {
    if (event.key.length !== 1 || event.key === ' ' || event.key === '/' || event.ctrlKey || event.altKey || event.metaKey) return;
    event.stopPropagation();
    field.focus();
  });
  // The same button once more means the search of the page.
  element.addEventListener('veil:action', event => {
    if (event.defaultPrevented || !own || /** @type {CustomEvent<import('../input/actions.js').ActionDetail>} */ (event).detail.action !== 'search') return;
    event.preventDefault();
    useField(field.value.trim());
  });
  element.addEventListener('click', event => { if (event.target === element) element.close(); });
  draw();
  void showModal(element).then(() => { over = true; clearTimeout(timer); next?.(); });
  if (document.documentElement.dataset.input === 'gamepad') perform('keyboard');
}

/** What looks like a field on the homepage opens the search. @param {() => void} open */
export function searchBar(open) {
  return h('button', { type: 'button', class: 'find-open', 'aria-keyshortcuts': isMac ? 'Meta+K /' : 'Control+K /', on: { click: open } }, icon('search'), h('span', { class: 'grow cut' }, 'Search in Veil'), h('kbd', { 'aria-hidden': 'true' }, SHORTCUT));
}
