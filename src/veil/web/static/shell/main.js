/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Starts the page, draws the navigation and shows one addon at a time.

import { perform, setPageActions, startKeyboardAndPointer } from '../input/actions.js';
import { focusFirst } from '../input/focus.js';
import { gamepadLater, keepTyping, keyboardLater } from '../input/later.js';
import { startPrompts } from '../input/prompts.js';
import { api, onLoginNeeded } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { closeAll, currentScope, emptyState, showLoading } from '../kit/dialog.js';
import { button, explain, fill, h, icon, loadStyle } from '../kit/dom.js';
import { learn, newHabits, t } from '../kit/i18n.js';
import { watchOffer } from '../kit/install.js';
import { applyPrefs, reloadPrefs } from '../kit/prefs.js';
import { onNews, startEvents } from '../kit/events.js';
import { createLive } from '../kit/live.js';
import { createBar, inBar } from './bar.js';
import { createHiding } from './bar-hiding.js';
import { homePage } from './home.js';
import { pointAt } from './point.js';
import { useShape } from './home-choices.js';
import { followMoves, takeAlong } from './moving.js';
import { isOld, noteVersion, renew, troubleNotice } from './renew.js';
import { ensureSession } from './session.js';
import { settingsSign, showSigns, watchSigns } from './sign.js';
import { refreshTheme } from './theme-now.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('./settings-addons.js').AddonList} AddonList */

const main = h('main', { id: 'main', tabIndex: -1, data: { region: 'main' } });
/** @type {AddonList} */
let list = { version: '', language: 'auto', languages: {}, categories: {}, addons: [], all: [], person: { id: '', name: '', colour: 'teal', owner: true }, household: false, bar: { mode: 'fixed', order: [], hidden: [], pinned: [] },
  home: { layout: 'grid', greeting: 'question', title: '', subtitle: '', grouped: true, order: [], pinned: [], start: '', widgets: [], density: 'theme', corners: 'theme', pattern: 'none', sidebar: 'device', descriptions: true, bar_side: 'left', bar_hide: 'never', bar_names: true, bar_lines: true, bar_signs: true, surfaces: 'theme', motion: 'system', clock: 'language', week: 'language' } };
/** Files on their way to the page of an addon. @type {Map<string, import('../components/send-to.js').InputFile[]>} */
const incoming = new Map();
/** Addresses for addons. @type {Map<string, string>} */
const links = new Map();
/** Pages stay in memory, so that switching is instant. @type {Map<string, { root: HTMLElement, page: import('./host.js').Page, end: () => void, scroll: number }>} */
const pages = new Map();
/** The files of addons that are being loaded. @type {Map<string, Promise<[{ default: import('./host.js').StartPage }, typeof import('./host.js')]>>} */
const loading = new Map();
let current = '';
/** Counts the changes of the address. Only the last one decides what is shown. */
let turn = 0;
/** Ends the search for the entry of an address in a list that is still loading. */
let stopPointing = () => {};
/** Whether the first view of the current place is not finished yet. */
let settling = false;
/** @type {typeof import('./search.js').openSearch | null} */
let openSearch = null;
let searching = false;
let searchTwice = false;
/** So many pages stay in memory behind the one that is open, if nothing would be lost without them. */
const KEPT = 3;
/** Whether the page shows that it could not be opened. */
let broken = false;
/** @type {() => void} */
let leave = () => {};
/** @type {ReturnType<typeof import('./settings.js').settingsPage> | null} */
let settings = null;
/** @type {ReturnType<typeof import('./shares.js').sharedPage> | null} */
let shared = null;

/** @type {ReturnType<typeof homePage> | null} */
let home = null;

/** @type {ReturnType<typeof createBar>} */
let bar;
/** @type {ReturnType<typeof createHiding>} */
let hiding;
/** The newest order of a bar that follows the use. It is shown on the homepage, not under somebody's finger. @type {AddonList['bar'] | null} */
let nextBar = null;

function drawShell() {
  bar = createBar({ list: () => list, current: () => current });
  hiding = createHiding(bar.element);
  document.body.prepend(h('a', { class: 'button primary skip', href: '#main', on: { click: (/** @type {Event} */ event) => { event.preventDefault(); main.focus(); } } }, t('Skip to the page')),
    h('div', { class: 'shell' }, hiding.pill, bar.element, main), hiding.edge);
  bar.update(); // It measures its room, so it has to be on the page.
}

/** The choices about the homepage that hold everywhere. */
function dress() {
  useShape(list.home);
  document.documentElement.dataset.pattern = list.home.pattern;
}

/** @param {string} id */
async function countUse(id) {
  const smart = list.bar.mode === 'smart';
  if (!smart && !list.counts) return;
  try { const { bar: next } = await api('/api/navigation/opened', { addon: id }); if (smart) nextBar = next; } catch { /* Only the order depends on it. */ }
}

function route() {
  const [, id = '', ...rest] = location.hash.split('/');
  return { id, path: rest.map(decodeURIComponent).join('/') };
}

async function show() {
  const { id, path } = route();
  closeAll();
  hiding?.close();
  stopPointing();
  const mine = turn += 1;
  const isNew = id !== current || broken || !main.childElementCount;
  broken = false;
  if (isNew) {
    const old = pages.get(current);
    if (old) { old.scroll = scrollY; old.page.hide?.(); }
    leave();
    leave = () => {};
    current = id;
    document.documentElement.removeAttribute('data-calm');
    settling = true;
    tidy();
    if (isOld() && canLoadAgain() && renew()) return;
  }
  if (!id && nextBar) { list.bar = nextBar; nextBar = null; bar.update(); }
  bar.mark();
  if (list.demo && list.all.some(item => item.id === id && !item.enabled)) { location.replace(list.demo.href); return; }
  const addon = list.addons.find(item => item.id === id && item.has_page);
  document.title = addon ? t`${addon.name} – Veil` : id === 'settings' ? t('Settings – Veil') : id === 'shared' ? t('Shared things – Veil') : id === 'welcome' ? t('Welcome – Veil') : 'Veil';
  main.toggleAttribute('data-wide', !!addon);
  main.toggleAttribute('data-home', !id);
  if (addon && isNew) void countUse(addon.id);
  try {
    if (addon) await showAddon(addon, path, mine);
    else if (id === 'settings') {
      if (!settings) {
        showLoading(main);
        await learn('shell');
        const { settingsPage } = await import('./settings.js');
        if (mine !== turn) return; // The newer address waits for the same files, and shows them.
        settings = settingsPage(() => list, { changed: settingsChanged, use: useAddons });
        leave = () => { settings?.stop(); settings = null; };
        fill(main, settings.element);
      }
      // An address of one place takes the focus there.
      if (settings?.show(path)) { settling = false; return; }
    } else if (id === 'shared') {
      if (!shared) {
        showLoading(main);
        await learn('shell');
        const { sharedPage } = await import('./shares.js');
        if (mine !== turn) return;
        shared = sharedPage(shell);
        leave = () => { shared?.stop(); shared = null; };
        fill(main, shared.element);
      }
      shared.show(path);
    } else if (id === 'welcome') {
      if (isNew) {
        showLoading(main);
        await learn('shell');
        const { welcomePage } = await import('./welcome.js');
        if (mine !== turn) return;
        const page = welcomePage({ list: () => list, use: useAddons });
        await page.load();
        if (mine !== turn) { page.stop(); return; }
        leave = page.stop;
        fill(main, page.element);
      }
    } else if (id) {
      fill(main, emptyState({ page: true, icon: 'compass', title: t('Page not found'), text: t('Perhaps the addon that belongs here was switched off. You can switch it on again in the settings.'), action: { label: t('Go to the homepage'), run: () => { location.hash = '#/'; } } }));
    } else if (isNew) await showHome();
  } catch (error) {
    if (mine !== turn) return;
    broken = true;
    const notice = await troubleNotice(error, { safe: canLoadAgain, again: () => { closePage(id); void show(); } });
    if (mine !== turn || !notice) return;
    fill(main, notice);
  }
  if (mine !== turn) return;
  const first = settling;
  settling = false;
  if (addon && path) {
    const pointing = pointAt(main, path);
    stopPointing = pointing.stop;
    if (pointing.found) return;
  }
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
  // How Veil is updated is for the owner.
  const [network, update, trouble] = await Promise.all([api('/api/network'), list.person.owner ? api('/api/update') : null, list.person.owner && !list.demo ? api('/api/diagnostics') : null]);
  // A card about updates is rare.
  const notice = update?.notice?.kind ? await learn('shell').then(() => import('./upkeep.js')) : null;
  const offers = list.household && !list.demo ? await learn('shell').then(() => import('./shares.js')) : null;
  const recovery = trouble && (trouble.safe || trouble.news) ? await learn('shell').then(() => import('./diagnostics.js')) : null;
  if (current) return;
  leave();
  const page = homePage({ list: () => list, use: useAddons, search }, network, () => { void showHome(); });
  home = page;
  const offered = offers?.offersNotice(() => list);
  leave = () => { page.stop(); offered?.stop(); home = null; };
  fill(main, offered?.element, recovery && recovery.recoveryNotice(trouble), notice && notice.updateNotice(update), page.element);
}

/** @param {string} id */
function closePage(id) {
  const entry = pages.get(id);
  entry?.page.hide?.();
  entry?.end();
  pages.delete(id);
}

/** Whether loading the whole page again would lose nothing. */
const canLoadAgain = () => !incoming.size && !links.size && [...pages.values()].every(({ page }) => page.canClose?.());

/** Close pages that nobody has looked at for the longest time. Those with unsaved things stay. */
function tidy() {
  const open = pages.get(current);
  if (open) { pages.delete(current); pages.set(current, open); } // The last one was used last.
  const old = [...pages].filter(([id, { page }]) => id !== current && page.canClose?.());
  for (const [id] of old.slice(0, Math.max(0, old.length - KEPT))) closePage(id);
}

/** @param {AddonInfo} addon */
function settingsChanged(addon) {
  const open = pages.get(addon.id)?.page;
  if (open?.settingsChanged) open.settingsChanged(); else closePage(addon.id);
}

/** An addon was switched on or off, here or on another device. @param {AddonList} next */
function useAddons(next) {
  noteVersion(next.version);
  const before = list.addons.map(addon => addon.id).join();
  const arranged = JSON.stringify(list.bar) !== JSON.stringify(next.bar);
  const dressed = JSON.stringify(list.home) !== JSON.stringify(next.home);
  const news = list.update !== next.update;
  const renewed = next.addons.filter(addon => pages.has(addon.id) && addon.frame?.token !== list.addons.find(item => item.id === addon.id)?.frame?.token).map(addon => addon.id);
  // Pages that are open keep their addon, with the settings that they know.
  next.addons = next.addons.map(addon => { const known = list.addons.find(item => item.id === addon.id); return known ? Object.assign(known, addon) : addon; });
  list = next;
  showSigns([...list.addons, settingsSign(list)]);
  if (dressed) dress();
  // An addon by others got a new version.
  for (const id of renewed) closePage(id);
  if (renewed.includes(current)) void show();
  if (before === next.addons.map(addon => addon.id).join()) {
    if (arranged) { nextBar = null; bar.update(); }
    if (arranged || dressed) settings?.refresh();
    if (dressed || news) home?.draw();
    return;
  }
  for (const id of [...pages.keys()]) if (!next.addons.some(addon => addon.id === id)) closePage(id);
  nextBar = null;
  bar.update();
  if (current === 'settings') settings?.refresh();
  else if (!current) void showHome();
  else if (!next.addons.some(addon => addon.id === current)) location.hash = '#/';
}

const shell = {
  addons: () => list.addons,
  list: () => list,
  /** Ask for the tools again, for a page that just added one. */
  reload: async () => { useAddons(await api('/api/addons')); },
  /** @param {string} id @param {import('../components/send-to.js').InputFile[]} files */
  open: (id, files) => { incoming.set(id, files); if (current === id) void show(); else location.hash = `#/${id}`; },
  /** @param {string} id @param {string} url */
  openLink: (id, url) => { links.set(id, url); if (current === id) void show(); else location.hash = `#/${id}`; },
};

/** @param {AddonInfo} addon @param {string} path @param {number} mine */
async function showAddon(addon, path, mine) {
  let entry = pages.get(addon.id);
  if (!entry) {
    const root = h('div', { class: `addon addon-${addon.id}` });
    if (addon.frame) {
      await learn('shell');
      const { guestPage } = await import('./guest.js');
      if (mine !== turn) return;
      const page = guestPage(addon, root, { ...shell, switchTab, back, search });
      entry = { root, page, end: page.end, scroll: 0 };
    } else {
      showLoading(main);
      const [module, { createHost }] = await loadAddon(addon);
      if (mine !== turn) return; // The newer address waits for the same files, and shows them.
      const host = createHost(addon, root, shell);
      try { entry = { root, page: module.default(host), end: host.end, scroll: 0 }; } catch (error) { host.end(); throw error; }
    }
    pages.set(addon.id, entry);
  }
  if (entry.root.parentElement !== main) fill(main, entry.root);
  await entry.page.show(path);
  const files = incoming.get(addon.id);
  incoming.delete(addon.id);
  if (files) entry.page.receive?.(files);
  const link = links.get(addon.id);
  links.delete(addon.id);
  if (link) entry.page.receiveLink?.(link);
}

/** Fetch the favourite tools of this person once the page has nothing else to do. @param {string[]} favourites */
function getReady(favourites) {
  const wait = window.requestIdleCallback || (work => setTimeout(work, 1500));
  wait(async () => {
    for (const id of favourites) {
      const addon = list.addons.find(item => item.id === id && item.has_page && !item.frame);
      if (addon && !pages.has(id)) try { await loadAddon(addon); } catch { return; } // Whoever opens it sees what is wrong.
    }
  });
}

/** Load the files of an addon once, however often somebody asks. @param {AddonInfo} addon */
function loadAddon(addon) {
  const known = loading.get(addon.id);
  if (known) return known;
  // What all addons share comes with the first one.
  const styles = Promise.all([loadStyle(`kit/viewer.css?v=${list.version}`), addon.has_style && loadStyle(`addons/${addon.id}/style.css?v=${list.version}`)]);
  /** @type {Promise<[{ default: import('./host.js').StartPage }, typeof import('./host.js')]>} */
  const files = Promise.all([learn('shell'), learn(addon.id)]).then(() => Promise.all([import(`../addons/${addon.id}/index.js`), import('./host.js'), styles])).then(([page, host]) => /** @type {[any, any]} */ ([page, host])).finally(() => { loading.delete(addon.id); });
  loading.set(addon.id, files);
  return files;
}

/** @param {number} step */
function switchTab(step) {
  const places = ['', ...inBar(list).map(addon => addon.id), 'settings'];
  const index = Math.max(0, places.indexOf(current)); // From a tool that is not in the bar, it goes on from the homepage.
  location.hash = `#/${places[(index + step + places.length) % places.length]}`;
}

/** Search in everything. An address that is open already is shown again. */
function search() {
  if (!main.isConnected) return;
  const inside = { list: () => list, go: (/** @type {string} */ path) => { if (location.hash === `#/${path}`) void show(); else location.hash = `#/${path}`; } };
  if (openSearch) { openSearch(inside); return; }
  if (searching) { searchTwice = true; return; }
  searching = true;
  const typing = keepTyping(); // Nobody waits for the field before they type.
  void attempt(async () => {
    try { await learn('shell'); ({ openSearch } = await import('./search.js')); } finally {
      searching = false;
      const begun = typing.stop();
      openSearch?.(inside, begun);
      // Pressed twice, the same button means the search of the page.
      if (openSearch && searchTwice) perform('search');
      searchTwice = false;
    }
  });
}

function back() {
  if (current === 'settings') location.hash = settings?.up() || '#/';
  else if (current === 'shared') location.hash = route().path ? '#/shared' : '#/';
  else if (route().path) location.hash = `#/${current}`;
  else if (current) location.hash = '#/';
}

async function start() {
  watchOffer();
  applyPrefs();
  startKeyboardAndPointer();
  keyboardLater();
  startPrompts();
  gamepadLater();
  onLoginNeeded(ensureSession);
  setPageActions({
    switchTab,
    search,
    menu: () => { if (!hiding?.reveal()) location.hash = '#/settings'; },
    back: () => { if (!hiding?.close()) back(); },
  });
  try {
    await ensureSession();
    if (await takeAlong()) reloadPrefs();
    list = await api('/api/addons?start=1');
  } catch (error) {
    fill(document.body, h('div', { class: 'empty' }, icon('triangle-exclamation-point'), h('h1', {}, t('Veil does not answer')), h('p', { class: 'soft' }, explain(error)),
      button({ label: t('Try again'), kind: 'primary', first: true, onClick: () => location.reload() })));
    return;
  }
  const ready = list.ready || []; // Later answers do not say it again.
  dress();
  if (newHabits()) { location.reload(); return; } // Chosen on another device.
  // Only somebody who opens Veil without an address begins with a favourite. "Home" always leads to the homepage.
  if (list.home.start && !location.hash) history.replaceState(null, '', `#/${list.home.start}`);
  drawShell();
  startEvents(list.last_event);
  followMoves();
  const { reload } = createLive({ load: () => api('/api/addons'), draw: useAddons, failed: () => {} });
  let asked = 0;
  const refresh = async () => { asked += 1; await reload(); asked -= 1; };
  onNews('addons', refresh);
  // An answer that was on its way when a sign changed may still have the old one.
  watchSigns(() => list.addons, () => { if (asked) void refresh(); });
  // Whatever kept a page from opening may be over, now that Veil answers again.
  onNews('missed', async () => { await refresh(); if (broken) void show(); });
  const recolour = () => { refreshTheme().catch(() => {}); };
  onNews('themes', recolour);
  onNews('missed', recolour);
  recolour();
  addEventListener('hashchange', () => { void show(); });
  await show();
  if (ready.length) getReady(ready);
}

void start();
