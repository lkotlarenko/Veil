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
import { applyPrefs, prefs, reloadPrefs, setPrefs } from '../kit/prefs.js';
import { onNews, startEvents } from '../kit/events.js';
import { guestPage } from './guest.js';
import { demoHome, homePage } from './home.js';
import { createHost } from './host.js';
import { jobsButton } from './jobs.js';
import { ensureSession } from './login.js';
import { followMoves, takeAlong } from './moving.js';
import { settingsPage } from './settings.js';
import { refreshTheme } from './themes.js';
import { updateNotice } from './upkeep.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */

/** More places than this do not fit at the bottom of a phone. */
const MAX_BAR_ADDONS = 3; // With home, tasks and settings, more do not fit on a small phone.

const main = h('main', { id: 'main', tabIndex: -1, data: { region: 'main' } });
/** @type {import('./settings-addons.js').AddonList} */
let list = { version: '', categories: {}, addons: [], all: [] };
/** Files on their way to the page of an addon. @type {Map<string, import('../components/send-to.js').InputFile[]>} */
const incoming = new Map();
/** Pages stay in memory, so that switching is instant. @type {Map<string, { root: HTMLElement, page: import('./host.js').Page, end: () => void, scroll: number }>} */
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
/** @type {ReturnType<typeof settingsPage> | null} */
let settings = null;

/** @param {string} id @param {string} name @param {string} iconName @param {string} [extra] */
function navLink(id, name, iconName, extra = '') {
  return h('a', { class: `nav-item ${extra}`, href: `#/${id}`, data: { place: id } }, icon(iconName), h('span', {}, name));
}

/** The addons in the navigation. They change when one is switched on or off. */
function addonLinks() {
  return list.addons.filter(addon => addon.has_page).map((addon, index) => navLink(addon.id, addon.name, addon.icon, index < MAX_BAR_ADDONS ? '' : 'desktop'));
}

function markPlace() {
  for (const link of document.querySelectorAll('.nav-item[data-place]')) {
    if (/** @type {HTMLElement} */ (link).dataset.place === current) { link.setAttribute('aria-current', 'page'); link.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } else link.removeAttribute('aria-current');
  }
}

function drawShell() {
  const rail = h('nav', { class: 'rail', 'aria-label': 'Main', data: { region: 'nav' } },
    h('div', { class: 'rail-tools' }, navLink('', 'Home', 'house'), addonLinks(), list.demo && h('a', { class: 'nav-item desktop', href: list.demo.href }, icon('download'), h('span', {}, 'Download'))),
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
  markPlace();
  if (list.demo && list.all.some(item => item.id === id && !item.enabled)) { location.replace(list.demo.href); return; }
  const addon = list.addons.find(item => item.id === id && item.has_page);
  document.title = addon ? `${addon.name} – Veil` : id === 'settings' ? 'Settings – Veil' : 'Veil';
  main.toggleAttribute('data-wide', !!addon);
  try {
    if (addon) await showAddon(addon, path, mine);
    else if (id === 'settings') {
      if (isNew) {
        settings = settingsPage(() => list, { changed: settingsChanged, use: useAddons });
        leave = () => { settings?.stop(); settings = null; };
        fill(main, settings.element);
      }
      settings?.show(path);
      // Links from outside lead to one place, which takes the focus itself.
      if (['updates', 'connect', 'uninstall'].includes(path)) { settling = false; return; }
    } else if (id) {
      fill(main, emptyState({ page: true, icon: 'compass', title: 'There is nothing at this address', text: 'Perhaps the addon that belongs here was switched off. You can switch it on again in the settings.', action: { label: 'Go to the homepage', run: () => { location.hash = '#/'; } } }));
    } else if (isNew) await showHome();
  } catch (error) {
    if (mine === turn) fill(main, emptyState({ page: true, icon: 'triangle-exclamation-point', title: 'This page could not be opened', text: explain(error), action: { label: 'Try again', run: () => { pages.delete(id); fill(main); void show(); } } }));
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
  fill(main, updateNotice(update), list.demo ? demoHome(list) : homePage(list.addons.filter(addon => addon.has_page), list.categories, network, () => { void showHome(); }));
}

/** @param {string} id */
function closePage(id) {
  const entry = pages.get(id);
  entry?.page.hide?.();
  entry?.end();
  pages.delete(id);
}

/** @param {AddonInfo} addon */
function settingsChanged(addon) {
  const open = pages.get(addon.id)?.page;
  if (open?.settingsChanged) open.settingsChanged(); else closePage(addon.id);
}

/** An addon was switched on or off, here or on another device. @param {import('./settings-addons.js').AddonList} next */
function useAddons(next) {
  const before = list.addons.map(addon => addon.id).join();
  const renewed = next.addons.filter(addon => pages.has(addon.id) && addon.frame?.token !== list.addons.find(item => item.id === addon.id)?.frame?.token).map(addon => addon.id);
  // Pages that are open keep their addon, with the settings that they know.
  next.addons = next.addons.map(addon => { const known = list.addons.find(item => item.id === addon.id); return known ? Object.assign(known, addon) : addon; });
  list = next;
  // An addon by others got a new version.
  for (const id of renewed) closePage(id);
  if (renewed.includes(current)) void show();
  if (before === next.addons.map(addon => addon.id).join()) return;
  for (const id of [...pages.keys()]) if (!next.addons.some(addon => addon.id === id)) closePage(id);
  const rail = document.querySelector('.rail');
  rail?.querySelectorAll('.nav-item[data-place]').forEach(link => { if (!['', 'settings'].includes(/** @type {HTMLElement} */ (link).dataset.place || '')) link.remove(); });
  rail?.querySelector('.nav-item')?.after(...addonLinks());
  markPlace();
  if (current === 'settings') settings?.refresh();
  else if (!current) void showHome();
  else if (!next.addons.some(addon => addon.id === current)) location.hash = '#/';
}

const shell = {
  addons: () => list.addons,
  /** @param {string} id @param {import('../components/send-to.js').InputFile[]} files */
  open: (id, files) => { incoming.set(id, files); if (current === id) void show(); else location.hash = `#/${id}`; },
};

/** @param {AddonInfo} addon @param {string} path @param {number} mine */
async function showAddon(addon, path, mine) {
  let entry = pages.get(addon.id);
  if (!entry) {
    const root = h('div', { class: `addon addon-${addon.id}` });
    if (addon.frame) {
      const page = guestPage(addon, root, { switchTab, back });
      entry = { root, page, end: page.end, scroll: 0 };
    } else {
      showLoading(main);
      const module = await loadAddon(addon);
      if (mine !== turn) return; // The newer address waits for the same files, and shows them.
      const host = createHost(addon, root, shell);
      entry = { root, page: module.default(host), end: host.end, scroll: 0 };
    }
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
  const files = (addon.has_style ? loadStyle(`addons/${addon.id}/style.css?v=${list.version}`) : Promise.resolve())
    .then(() => import(`../addons/${addon.id}/index.js`)).finally(() => { loading.delete(addon.id); });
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
  const places = ['', ...list.addons.filter(addon => addon.has_page).map(addon => addon.id), 'settings'];
  const index = places.indexOf(current);
  location.hash = `#/${places[(index + step + places.length) % places.length]}`;
}

function back() {
  if (current === 'settings') location.hash = '#/';
  else if (route().path) location.hash = `#/${current}`;
  else if (current) location.hash = '#/';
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
    back,
  });
  try {
    await ensureSession();
    if (await takeAlong()) reloadPrefs();
    list = await api('/api/addons');
  } catch (error) {
    fill(document.body, h('div', { class: 'empty' }, icon('triangle-exclamation-point'), h('h1', {}, 'Veil does not answer'), h('p', { class: 'soft' }, explain(error)),
      button({ label: 'Try again', kind: 'primary', first: true, onClick: () => location.reload() })));
    return;
  }
  drawShell();
  startEvents();
  followMoves();
  const refresh = () => { api('/api/addons').then(useAddons).catch(() => {}); };
  onNews('addons', refresh);
  onNews('missed', refresh);
  const recolour = () => { refreshTheme().catch(() => {}); };
  onNews('themes', recolour);
  onNews('missed', recolour);
  addEventListener('hashchange', () => { void show(); });
  await show();
}

void start();
