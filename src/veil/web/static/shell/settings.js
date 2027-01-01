/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings page with its parts.

import { emptyState } from '../kit/dialog.js';
import { button, explain, fill, h, icon, loadStyle } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { searchBox } from '../kit/speak.js';
import { addonsPart } from './settings-addons.js';
import { appearancePart } from './settings-appearance.js';
import { backupPart } from './settings-backup.js';
import { foldersPart } from './settings-folders.js';
import { gamepadPart } from './settings-gamepad.js';
import { navigationPart, shapeCard } from './settings-home.js';
import { languageCard } from './settings-language.js';
import { voiceCard } from './settings-voice.js';
import { usersPart } from './settings-users.js';
import { findSettings, GROUPS, MOVED, sectionsFor, slug } from './settings-map.js';
import { notificationsPart } from './settings-notifications.js';
import { advancedPart, programCards } from './settings-program.js';
import { remotePart } from './settings-remote.js';
import { securityPart } from './settings-security.js';
import { servicesPart } from './settings-services.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ element: HTMLElement, open?: (place: string) => void, stop?: () => void, show?: (list: AddonList) => void }} Part */

/** Pages of their own below a part. They are too much for the list, and most people never need them. */
const STUDIO = 'studio';
const STATISTICS = 'statistics';
const TOOL = 'tool'; // Before the id of one tool in the statistics.
const HEALTH = 'health';
const PERMISSIONS = 'permissions';
const INNER = [STUDIO, PERMISSIONS];
/** Places outside that ask for something to be opened, and the part that does it. @type {Record<string, string>} */
const ORDERS = { connect: 'remote', uninstall: 'advanced' };
/** From this width on, measured in letters, the list has room at the side. */
const WIDE = 48;

/** @type {(list: AddonList) => HTMLElement} */
const awayPart = ({ demo }) => h('div', { class: 'stack fill' }, emptyState({ icon: 'monitor', title: t('This is part of the desktop app'), text: t('In the desktop app you can connect your phone, set a password, install updates and add third-party tools. In this demo you can change how Veil looks.'),
  action: { label: t('Get Veil'), icon: 'download', run: () => { location.assign(demo?.href || ''); } } }),
  h('p', { class: 'empty' }, h('a', { href: '#/settings/studio' }, t('See how addons are made'))));

/** A part whose files are only loaded now. @param {string} style @param {() => Promise<() => Part>} load @returns {Part} */
function laterPart(style, load) {
  const element = h('div', {}, h('p', { class: 'soft', role: 'status' }, t('One moment…')));
  /** @type {Part | null} */
  let part = null;
  let over = false;
  let wanted = '';
  Promise.all([load(), style && loadStyle(style)]).then(([make]) => { if (!over) { part = make(); fill(element, part.element); part.open?.(wanted); } })
    .catch(error => fill(element, h('p', { class: 'problem' }, explain(error))));
  return { element, open: path => { wanted = path; part?.open?.(path); }, stop: () => { over = true; part?.stop?.(); } };
}

/** The studio for people who write addons. Its files are only loaded now. @param {AddonList} list @returns {Part} */
function studioPart({ demo, version }) {
  const element = h('div');
  /** @type {ReturnType<typeof import('../studio/index.js').studioPage> | null} */
  let page = null;
  let wanted = '';
  let over = false;
  Promise.all([import('../studio/index.js'), loadStyle(`studio/studio.css?v=${version}`)]).then(([{ studioPage }]) => {
    if (over) return;
    page = studioPage(demo);
    fill(element, page.element);
    return page.open(wanted);
  }).catch(error => fill(element, h('p', { class: 'problem' }, explain(error))));
  return { element, open: path => { wanted = path.split('/')[1] || ''; void page?.open(wanted); }, stop: () => { over = true; page?.stop(); } };
}

/** The list of all parts, with a search. @param {() => AddonList} list */
function createRail(list) {
  const input = h('input', { class: 'input', type: 'search', placeholder: t('Search the settings'), 'aria-label': t('Search the settings'), autocomplete: 'off', spellcheck: false, on: { input: () => draw() } });
  const found = h('div', { class: 'stack stack-tight fill', role: 'status' });
  const items = sectionsFor(list()).map(({ id, name, icon: sign, text, cards, group }) => {
    const inner = h('ul', { id: `cards-${id}`, hidden: true }, cards.map(({ title }) => h('li', {}, h('a', { class: 'rail-card', href: `#/settings/${id}/${slug(title)}` }, title))));
    const toggle = button({ label: t`What is in ${name}`, icon: 'chevron-down', iconOnly: true, kind: 'quiet', onClick: () => open(!inner.hidden) });
    const open = (/** @type {boolean} */ closed) => { inner.hidden = closed; toggle.setAttribute('aria-expanded', String(!closed)); };
    toggle.setAttribute('aria-controls', inner.id);
    open(true);
    const link = h('a', { class: 'rail-part', href: `#/settings/${id}`, 'aria-label': name, 'aria-describedby': `about-${id}` }, icon(sign), h('span', { class: 'grow' }, h('span', { class: 'name' }, name), h('span', { class: 'soft small about', id: `about-${id}` }, text)));
    return { id, open, link, group, element: h('li', {}, h('div', { class: 'rail-line' }, link, toggle), inner) };
  });
  const parts = h('div', { class: 'rail-groups' }, GROUPS.map(({ id, name }) => ({ id, name, inside: items.filter(item => item.group === id) })).filter(({ inside }) => inside.length)
    .map(({ id, name, inside }) => h('section', { 'aria-labelledby': `group-${id}` }, h('h2', { class: 'rail-title', id: `group-${id}` }, name), h('ul', { class: 'rail-parts' }, inside.map(item => item.element)))));
  const draw = () => {
    const query = input.value.trim();
    parts.hidden = !!query;
    const places = findSettings(list(), query);
    fill(found, !query ? null : places.length ? h('ul', { class: 'rail-parts' }, places.map(place => h('li', {}, h('a', { class: 'rail-part found', href: `#/settings/${place.path}`, on: { click: () => { input.value = ''; draw(); } } }, icon(place.icon), h('span', { class: 'grow' }, h('span', { class: 'name' }, place.title), h('span', { class: 'soft small about' }, place.where))))))
      : h('p', { class: 'soft' }, t('No matches. Try another word.')));
  };
  return {
    element: h('nav', { class: 'settings-rail', 'aria-label': t('Parts of the settings'), data: { region: 'parts' } }, searchBox(input), found, parts),
    /** @param {string} id */
    mark: id => { for (const item of items) { const here = item.id === id; if (here) { item.link.setAttribute('aria-current', 'page'); item.link.dataset.first = ''; } else { item.link.removeAttribute('aria-current'); delete item.link.dataset.first; } item.open(!here); } },
  };
}

/** Bring a card, or one thing in it, into view and select it. It may still be loading. @param {HTMLElement} place @param {string[]} path */
function reveal(place, [card, ...rest]) {
  const look = () => {
    const found = /** @type {HTMLElement | null} */ (place.querySelector(`[data-card="${CSS.escape(card)}"]`));
    if (!found) return false;
    let target = found;
    for (const step of rest) {
      const inside = /** @type {HTMLElement | null} */ (target.querySelector(`[data-option="${CSS.escape(step)}"]`))
        || /** @type {HTMLElement[]} */ ([...target.querySelectorAll('.label, .switch .text > span:first-child, .slider-head > .grow, label, button, a, summary')]).find(item => slug(item.textContent || '') === step);
      if (!inside) return false;
      target = inside;
    }
    for (let item = /** @type {HTMLElement | null} */ (target); item && item !== place; item = item.parentElement) if (item instanceof HTMLDetailsElement) item.open = true;
    const area = target === found || target.dataset.option ? target : /** @type {HTMLElement} */ (target.closest('.field, .switch, .slider') || target);
    const control = target !== found && /** @type {HTMLElement | null} */ (area.matches('button, a, summary') ? area : area.querySelector('[aria-pressed="true"], input, select, textarea') || area.querySelector('button'));
    if (!control) area.tabIndex = -1;
    (control || area).focus({ preventScroll: true });
    area.scrollIntoView({ block: target === found ? 'start' : 'center' });
    return true;
  };
  if (look()) return () => {};
  const watcher = new MutationObserver(() => { if (look()) stop(); });
  watcher.observe(place, { childList: true, subtree: true });
  const late = setTimeout(() => { stop(); if (rest.length) reveal(place, [card]); }, 4000);
  const stop = () => { watcher.disconnect(); clearTimeout(late); };
  return stop;
}

/**
 * @param {() => AddonList} list
 * @param {{ changed: (addon: import('./host.js').AddonInfo) => void, use: (list: AddonList) => void }} shell
 */
export function settingsPage(list, shell) {
  const homeShell = { list, use: shell.use };
  const generalPart = () => {
    const program = list().demo ? null : programCards(list());
    return { element: h('div', { class: 'settings-part' }, languageCard(homeShell), voiceCard(() => list().person.owner), program?.elements), stop: () => { program?.stop(); } };
  };
  const charts = () => `kit/chart.css?v=${list().version}`;
  /** @type {Record<string, () => Part>} */
  const all = {
    credits: () => laterPart('', async () => { const { creditsPart } = await import('./credits.js'); return () => creditsPart(list()); }),
    general: generalPart, appearance: () => appearancePart(shapeCard(homeShell)), users: () => usersPart(homeShell), navigation: () => navigationPart(homeShell), addons: () => addonsPart(list(), shell),
    notifications: () => notificationsPart(list, shell.changed), services: servicesPart, folders: () => foldersPart({ list, changed: shell.changed }),
    backup: () => backupPart(list()), gamepad: gamepadPart, remote: () => remotePart(list()), security: () => securityPart(list()), advanced: () => advancedPart(list, shell.use),
    [STATISTICS]: () => laterPart(charts(), async () => (await import('./statistics.js')).statisticsPart),
    [HEALTH]: () => laterPart(charts(), async () => (await import('./health.js')).healthPage),
    [PERMISSIONS]: () => laterPart('', async () => { const { safetyPart } = await import('./safety.js'); return () => safetyPart({ use: shell.use }); }), [STUDIO]: () => studioPart(list()),
  };
  const make = Object.fromEntries(Object.entries(all).filter(([name]) => (INNER.includes(name) ? list().person.owner : sectionsFor(list()).some(({ id }) => id === name))));
  let current = '';
  let wide = true;
  let path = '';
  let stopLooking = () => {};
  /** @type {Part | null} */
  let part = null;
  const rail = createRail(list);
  const title = h('h1', { tabIndex: -1 }, t('Settings'));
  const back = h('a', { class: 'button quiet icon-only', href: '#/settings', 'aria-label': t('All settings'), title: t('All settings') }, icon('arrow-left'));
  const place = h('div', { class: 'settings-place', data: { region: 'part' } });
  const partTitle = h('h2', {});
  const partText = h('p', { class: 'soft' });
  const partHead = h('header', { class: 'settings-about' }, partTitle, partText);
  const element = h('div', { class: 'settings' }, h('div', { class: 'row settings-head' }, back, title), h('div', { class: 'settings-body' }, rail.element, h('div', { class: 'settings-main' }, partHead, place)));

  const measure = () => { const now = element.clientWidth >= WIDE * parseFloat(getComputedStyle(document.documentElement).fontSize); const changed = now !== wide; wide = now; return changed; };
  const size = new ResizeObserver(() => { if (element.isConnected && measure()) draw(); });

  const draw = () => {
    const [first, ...rest] = path.split('/');
    const name = first in make ? first : wide ? 'general' : '';
    const section = sectionsFor(list()).find(item => item.id === (name === PERMISSIONS ? 'addons' : INNER.includes(name) ? 'advanced' : name));
    element.toggleAttribute('data-wide', wide);
    rail.element.hidden = !wide && !!name;
    back.hidden = wide || !name;
    title.textContent = name === PERMISSIONS ? t('Security & permissions') : wide || !section ? t('Settings') : section.name;
    partHead.hidden = !section || INNER.includes(name);
    partTitle.hidden = !wide; // On a phone, it is the title of the page.
    partTitle.textContent = section?.name || '';
    partText.textContent = section?.text || '';
    rail.mark(section?.id || '');
    stopLooking();
    if (name !== current) {
      part?.stop?.();
      current = name;
      part = !name ? null : list().demo && !['general', 'appearance', 'navigation', 'gamepad', 'statistics', 'credits', STUDIO].includes(name) ? { element: awayPart(list()) } : make[name]();
      fill(place, part?.element);
    }
    const inside = name === STUDIO || name === STATISTICS;
    if (inside) part?.open?.(path);
    if (name !== STUDIO && rest.length && rest[0] !== TOOL && first in make) stopLooking = reveal(place, rest);
  };
  /**
   * Show the place of an address. The answer says whether that place takes the focus itself.
   * @param {string} wanted
   */
  const show = wanted => {
    const order = ORDERS[wanted];
    const [first, ...rest] = wanted.split('/');
    path = order || MOVED[wanted] || (rest.length && (MOVED[`${first}/${rest[0]}`] || MOVED[first]) ? [MOVED[`${first}/${rest[0]}`] || MOVED[first], ...rest.slice(MOVED[`${first}/${rest[0]}`] ? 1 : 0)].join('/') : wanted);
    measure();
    draw();
    size.observe(element);
    if (order) part?.open?.(wanted);
    return !!order || (!INNER.includes(current) && path.includes('/'));
  };
  return { element, show, stop: () => { size.disconnect(); stopLooking(); part?.stop?.(); }, refresh: () => part?.show?.(list()),
    /** Where the way back leads from here. */
    up: () => (current === PERMISSIONS ? '#/settings/addons' : INNER.includes(current) ? '#/settings/advanced' : path.startsWith(`${STATISTICS}/${TOOL}/`) ? '#/settings/statistics' : !wide && current ? '#/settings' : '#/') };
}
