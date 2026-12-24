/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The settings page with its parts.

import { emptyState } from '../kit/dialog.js';
import { fill, h } from '../kit/dom.js';
import { addonsPart } from './settings-addons.js';
import { appearancePart } from './settings-appearance.js';
import { backupPart } from './settings-backup.js';
import { gamepadPart } from './settings-gamepad.js';
import { homePart } from './settings-home.js';
import { programPart } from './settings-program.js';
import { securityPart } from './settings-security.js';
import { servicesPart } from './settings-services.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ element: HTMLElement, open?: (place: string) => void, stop?: () => void, show?: (list: AddonList) => void }} Part */

const PARTS = [['program', 'Program'], ['addons', 'Addons'], ['appearance', 'Appearance'], ['home', 'Home'], ['gamepad', 'Gamepad & Input'], ['services', 'Services'], ['backup', 'Backup'], ['security', 'Security']];
/** Places that something links to, such as the icon next to the clock. @type {Record<string, string>} */
const PLACES = { updates: 'program', uninstall: 'program', connect: 'security', bar: 'appearance' };

/** @type {(list: AddonList) => HTMLElement} */
const awayPart = ({ demo }) => emptyState({ icon: 'monitor', title: 'This is part of the desktop app', text: 'There you connect your phone, set a password, install updates and add tools by other people. In this demo you can change how Veil looks.',
  action: { label: 'Get Veil', icon: 'download', run: () => { location.assign(demo?.href || ''); } } });

/**
 * @param {() => AddonList} list
 * @param {{ changed: (addon: import('./host.js').AddonInfo) => void, use: (list: AddonList) => void }} shell
 */
export function settingsPage(list, shell) {
  /** @type {Record<string, () => Part>} */
  const make = {
    program: () => programPart(list().version), addons: () => addonsPart(list(), shell),
    appearance: () => appearancePart(list, shell.use), security: securityPart, services: servicesPart, backup: backupPart, gamepad: gamepadPart, home: () => homePart({ list, use: shell.use }),
  };
  let current = '';
  /** @type {Part | null} */
  let part = null;
  const tabs = h('nav', { class: 'choice', 'aria-label': 'Parts of the settings' }, PARTS.map(([name, label]) => h('a', { href: `#/settings/${name}` }, label)));
  const place = h('div');
  const element = h('div', { class: 'settings' }, h('h1', { tabIndex: -1 }, 'Settings'), tabs, place);

  /** @param {string} path */
  const show = path => {
    const name = PLACES[path] || (path in make ? path : 'program');
    if (name !== current) {
      part?.stop?.();
      current = name;
      part = list().demo && !['appearance', 'home', 'gamepad'].includes(name) ? { element: awayPart(list()) } : make[name]();
      fill(place, part.element);
      [...tabs.children].forEach((tab, index) => { if (PARTS[index][0] === name) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    }
    if (path in PLACES) part?.open?.(path);
  };
  return { element, show, stop: () => part?.stop?.(), refresh: () => part?.show?.(list()) };
}
