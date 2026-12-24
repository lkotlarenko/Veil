/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings page with its parts.

import { emptyState } from '../kit/dialog.js';
import { explain, fill, h, loadStyle } from '../kit/dom.js';
import { addonsPart } from './settings-addons.js';
import { appearancePart } from './settings-appearance.js';
import { backupPart } from './settings-backup.js';
import { gamepadPart } from './settings-gamepad.js';
import { homePart } from './settings-home.js';
import { notificationsPart } from './settings-notifications.js';
import { programPart } from './settings-program.js';
import { securityPart } from './settings-security.js';
import { servicesPart } from './settings-services.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ element: HTMLElement, open?: (place: string) => void, stop?: () => void, show?: (list: AddonList) => void }} Part */

const PARTS = [['program', 'Program'], ['addons', 'Addons'], ['appearance', 'Appearance'], ['home', 'Home'], ['gamepad', 'Gamepad & Input'], ['notifications', 'Notifications'], ['services', 'Services'], ['backup', 'Backup'], ['security', 'Security']];
/** A page of its own below a part. It is too much for the list, and most people never need it. */
const STUDIO = 'studio';
/** Places that something links to, such as the icon next to the clock. @type {Record<string, string>} */
const PLACES = { updates: 'program', uninstall: 'program', connect: 'security', bar: 'appearance' };

/** @type {(list: AddonList) => HTMLElement} */
const awayPart = ({ demo }) => h('div', { class: 'stack fill' }, emptyState({ icon: 'monitor', title: 'This is part of the desktop app', text: 'There you connect your phone, set a password, install updates and add tools by other people. In this demo you can change how Veil looks.',
  action: { label: 'Get Veil', icon: 'download', run: () => { location.assign(demo?.href || ''); } } }),
  h('p', { class: 'empty' }, h('a', { href: '#/settings/studio' }, 'See how addons are made')));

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

/**
 * @param {() => AddonList} list
 * @param {{ changed: (addon: import('./host.js').AddonInfo) => void, use: (list: AddonList) => void }} shell
 */
export function settingsPage(list, shell) {
  /** @type {Record<string, () => Part>} */
  const make = {
    program: () => programPart(list().version), addons: () => addonsPart(list(), shell),
    appearance: () => appearancePart(list, shell.use), security: securityPart, services: servicesPart, backup: backupPart, gamepad: gamepadPart, home: () => homePart({ list, use: shell.use }),
    notifications: () => notificationsPart(list, shell.changed),
    [STUDIO]: () => studioPart(list()),
  };
  let current = '';
  /** @type {Part | null} */
  let part = null;
  const tabs = h('nav', { class: 'choice', 'aria-label': 'Parts of the settings' }, PARTS.map(([name, label]) => h('a', { href: `#/settings/${name}` }, label)));
  const place = h('div');
  const element = h('div', { class: 'settings' }, h('h1', { tabIndex: -1 }, 'Settings'), tabs, place);

  /** @param {string} path */
  const show = path => {
    const name = PLACES[path] || (path.split('/')[0] === STUDIO ? STUDIO : path in make ? path : 'program');
    if (name !== current) {
      part?.stop?.();
      current = name;
      part = list().demo && !['appearance', 'home', 'gamepad', STUDIO].includes(name) ? { element: awayPart(list()) } : make[name]();
      fill(place, part.element);
      [...tabs.children].forEach((tab, index) => { if (PARTS[index][0] === (name === STUDIO ? 'program' : name)) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    }
    if (path in PLACES || name === STUDIO) part?.open?.(path);
  };
  return { element, show, stop: () => part?.stop?.(), refresh: () => part?.show?.(list()) };
}
