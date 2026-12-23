/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Starts the page, draws the navigation and shows one addon at a time.

import { setPageActions, startKeyboardAndPointer } from '../input/actions.js';
import { focusFirst } from '../input/focus.js';
import { startGamepad } from '../input/gamepad.js';
import { startScreenKeyboard } from '../input/keyboard.js';
import { startPrompts } from '../input/prompts.js';
import { api, onLoginNeeded } from '../kit/api.js';
import { closeAll, currentScope, emptyState, showLoading } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { applyPrefs, prefs, setPrefs } from '../kit/prefs.js';
import { startEvents } from '../kit/events.js';
import { homePage } from './home.js';
import { createHost } from './host.js';
import { jobsButton } from './jobs.js';
import { ensureSession } from './login.js';
import { settingsPage } from './settings.js';
import { updateNotice } from './upkeep.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/** More places than this do not fit at the bottom of a phone. */
const MAX_BAR_ADDONS = 3; // With home, tasks and settings, more do not fit on a small phone.

const main = h('main', { id: 'main', tabIndex: -1, data: { region: 'main' } });
/** @type {AddonInfo[]} */
let addons = [];
/** @type {Record<string, string>} */
let categories = {};
/** Files on their way to the page of an addon. @type {Map<string, import('../components/send-to.js').InputFile[]>} */
const incoming = new Map();
let version = '';
/** Pages stay in memory, so that switching is instant. @type {Map<string, { root: HTMLElement, page: import('./host.js').Page, scroll: number }>} */
const pages = new Map();
/** The files of addons that are being loaded. @type {Map<string, Promise<{ default: import('./host.js').StartPage }>>} */
const loading = new Map();
let current = '';
/** Counts the changes of the address. Only the last one decides what is shown. */
let turn = 0;
/** Whether the first view of the current place is not finished yet. */
let settling = false;
/** @type {() => void} */
let leave = () => {};
/** @type {(path: string) => void} */
let openSetting = () => {};

/** @param {string} id @param {string} name @param {string} iconName @param {string} [extra] */
function navLink(id, name, iconName, extra = '') {
  return h('a', { class: `nav-item ${extra}`, href: `#/${id}`, data: { place: id } }, icon(iconName), h('span', {}, name));
}

function drawShell() {
  const withPage = addons.filter(addon => addon.has_page);
  const rail = h('nav', { class: 'rail', 'aria-label': 'Main', data: { region: 'nav' } },
    navLink('', 'Home', 'house'),
    withPage.map((addon, index) => navLink(addon.id, addon.name, addon.icon, index < MAX_BAR_ADDONS ? '' : 'desktop')),
    h('div', { class: 'rail-end' }, jobsButton(), navLink('settings', 'Settings', 'settings'),
      h('button', { type: 'button', class: 'nav-item desktop', 'aria-label': 'Show or hide names', title: 'Show or hide names', on: { click: () => setPrefs({ wideRail: !prefs.wideRail }) } }, icon('panel-left'))));
  document.body.prepend(h('a', { class: 'button primary skip', href: '#main', on: { click: (/** @type {Event} */ event) => { event.preventDefault(); main.focus(); } } }, 'Skip to the page'),
    h('div', { class: 'shell' }, rail, main));
}

function route() {
  const [, id = '', ...rest] = location.hash.split('/');
  return { id, path: rest.map(decodeURIComponent).join('/') };
}

async function show() {
  const { id, path } = route();
  closeAll();
  const mine = turn += 1;
  const isNew = id !== current || !main.childElementCount;
  if (isNew) {
    const old = pages.get(current);
    if (old) { old.scroll = scrollY; old.page.hide?.(); }
    leave();
    leave = () => {};
    current = id;
    settling = true;
  }
  for (const link of document.querySelectorAll('.nav-item[data-place]')) {
    if (/** @type {HTMLElement} */ (link).dataset.place === id) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  }
  const addon = addons.find(item => item.id === id && item.has_page);
  document.title = addon ? `${addon.name} – Veil` : id === 'settings' ? 'Settings – Veil' : 'Veil';
  main.toggleAttribute('data-wide', !!addon);
  try {
    if (addon) await showAddon(addon, path, mine);
    else if (id === 'settings') {
      if (isNew) {
        const page = settingsPage(addons, version, changed => {
          const open = pages.get(changed.id)?.page;
          if (open?.settingsChanged) open.settingsChanged(); else pages.delete(changed.id);
        });
        leave = page.stop;
        openSetting = page.show;
        fill(main, page.element);
      }
      if (path) { settling = false; openSetting(path); return; }
    } else if (isNew) await showHome();
  } catch (error) {
    if (mine === turn) fill(main, emptyState({ icon: 'triangle-exclamation-point', title: 'This page could not be opened', text: explain(error), action: { label: 'Try again', run: () => { pages.delete(id); fill(main); void show(); } } }));
  }
  if (mine !== turn) return;
  const first = settling;
  settling = false;
  const byButtons = ['gamepad', 'keyboard'].includes(document.documentElement.dataset.input || '');
  // The pressed button may have disappeared together with the old view.
  if (!first) { if (byButtons && document.activeElement === document.body) focusFirst(); return; }
  // Somebody may already type or press buttons while the rest is loading.
  if (currentScope() !== document.body || (document.activeElement !== main && main.contains(document.activeElement))) return;
  scrollTo(0, pages.get(id)?.scroll || 0);
  if (byButtons) focusFirst();
  else /** @type {HTMLElement} */ (main.querySelector('h1') || main).focus({ preventScroll: true });
}

async function showHome() {
  const [network, update] = await Promise.all([api('/api/network'), api('/api/update')]);
  if (current) return;
  fill(main, updateNotice(update), homePage(addons.filter(addon => addon.has_page), categories, network, () => { void showHome(); }));
}

const shell = {
  addons: () => addons,
  /** @param {string} id @param {import('../components/send-to.js').InputFile[]} files */
  open: (id, files) => { incoming.set(id, files); if (current === id) void show(); else location.hash = `#/${id}`; },
};

/** @param {AddonInfo} addon @param {string} path @param {number} mine */
async function showAddon(addon, path, mine) {
  let entry = pages.get(addon.id);
  if (!entry) {
    showLoading(main);
    const module = await loadAddon(addon);
    if (mine !== turn) return; // The newer address waits for the same files, and shows them.
    const root = h('div', { class: `addon addon-${addon.id}` });
    entry = { root, page: module.default(createHost(addon, root, shell)), scroll: 0 };
    pages.set(addon.id, entry);
  }
  if (entry.root.parentElement !== main) fill(main, entry.root);
  await entry.page.show(path);
  const files = incoming.get(addon.id);
  incoming.delete(addon.id);
  if (files) entry.page.receive?.(files);
}

/** Load the files of an addon once, however often somebody asks. @param {AddonInfo} addon */
function loadAddon(addon) {
  const known = loading.get(addon.id);
  if (known) return known;
  const files = (addon.has_style ? loadStyle(`/addons/${addon.id}/style.css?v=${version}`) : Promise.resolve())
    .then(() => import(`/addons/${addon.id}/index.js`)).finally(() => { loading.delete(addon.id); });
  loading.set(addon.id, files);
  return files;
}

/** @param {string} href @returns {Promise<void>} */
function loadStyle(href) {
  if (document.querySelector(`link[href="${href}"]`)) return Promise.resolve();
  return new Promise(resolve => {
    document.head.append(h('link', { rel: 'stylesheet', href, on: { load: () => resolve(), error: () => resolve() } }));
  });
}

/** @param {number} step */
function switchTab(step) {
  const places = ['', ...addons.filter(addon => addon.has_page).map(addon => addon.id), 'settings'];
  const index = places.indexOf(current);
  location.hash = `#/${places[(index + step + places.length) % places.length]}`;
}

async function start() {
  applyPrefs();
  startKeyboardAndPointer();
  startScreenKeyboard();
  startPrompts();
  startGamepad();
  onLoginNeeded(ensureSession);
  setPageActions({
    switchTab,
    menu: () => { location.hash = '#/settings'; },
    back: () => {
      if (route().path) location.hash = `#/${current}`;
      else if (current) location.hash = '#/';
    },
  });
  try {
    await ensureSession();
    ({ addons, categories, version } = await api('/api/addons'));
  } catch (error) {
    fill(document.body, h('div', { class: 'empty' }, icon('triangle-exclamation-point'), h('h1', {}, 'Veil does not answer'), h('p', { class: 'soft' }, explain(error)),
      button({ label: 'Try again', kind: 'primary', first: true, onClick: () => location.reload() })));
    return;
  }
  drawShell();
  startEvents();
  addEventListener('hashchange', () => { void show(); });
  await show();
}

void start();
