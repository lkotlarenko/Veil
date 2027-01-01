/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Veil with a window and an icon of its own on this device, made by the browser.

import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { checkApp, install, onOffer, wayToInstall } from '../kit/install.js';
import { attempt } from '../kit/attempt.js';
import { openCertificateGuide, thisDevice } from './connect.js';
import { section } from './settings-parts.js';

/** @returns {string[]} */
function steps() {
  const agent = navigator.userAgent;
  const device = thisDevice();
  if (device === 'iphone') return [t('Open this page in Safari.'), t('Tap the button for sharing.'), t('Choose “Add to Home Screen”.')];
  if (device === 'android' || device === 'firefox') return [t('Open the menu of the browser.'), t('Choose “Install app” or “Add to Home screen”.')];
  if (device === 'mac' && agent.includes('Safari/') && !agent.includes('Chrome/')) return [t('Open the menu “File”.'), t('Choose “Add to Dock”.')];
  if (agent.includes('Firefox/')) return [t('This browser cannot turn pages into apps. A bookmark works just as well, or open this page in Chrome, Edge or Brave.')];
  return [t('Open the menu of the browser, or look for the small sign for installing at the end of the address.'), t('Choose “Install Veil”. In some browsers it is under “Save and share”.')];
}

/** @type {Record<import('../kit/install.js').Check['name'], [string, string, string]>} what is checked, and what it means if it is fine or not */
const CHECKS = {
  secure: [t('Trusted connection'), t('This device trusts Veil.'), t('This device does not trust Veil yet. Whoever only tapped “Proceed” at the warning gets a bookmark and not an app.')],
  about: [t('Description of the app'), t('The browser can read it.'), t('The browser could not read it. Load this page again.')],
  pictures: [t('Icons'), t('All sizes are there.'), t('Some could not be loaded. Load this page again.')],
  offer: [t('Offer of the browser'), t('The browser is ready to install Veil.'), t('The browser has not offered it yet. Chrome waits until you have tapped the page and used it for about half a minute. It also says nothing if Veil is installed already. The menu of the browser works at any time.')],
};

/** What a browser wants before it makes an app, and what this device already has. */
function checks() {
  const list = h('ul', { class: 'stack', 'aria-live': 'polite' });
  const look = async () => {
    const found = await checkApp();
    fill(list, found.map(({ name, fine }) => {
      const [title, good, bad] = CHECKS[name];
      return h('li', { class: 'row', data: { check: name, fine: String(fine) } }, icon(fine ? 'circle-check' : name === 'offer' ? 'clock' : 'triangle-exclamation-point'),
        h('div', { class: 'grow' }, h('strong', {}, title), h('p', { class: 'soft small' }, fine ? good : bad)));
    }), thisDevice() === 'android' && !found[0].fine && h('li', { class: 'stack' },
      h('p', {}, t('On Android, the certificate belongs to the settings of the device: search there for “CA certificate”, choose “Install anyway” and pick the file veil.crt. Android wants a screen lock for that. Close Chrome completely afterwards and open Veil again.')),
      h('div', {}, button({ label: t('Show all steps'), icon: 'shield-check', onClick: () => { void attempt(openCertificateGuide); } }))));
  };
  return h('div', { class: 'stack' }, h('div', {}, button({ label: t('Check this device'), icon: 'list-checks', onClick: () => attempt(look) })), list);
}

export function appCard() {
  const area = h('div', { class: 'stack fill' });
  const draw = async () => {
    const way = await wayToInstall();
    const had = area.contains(document.activeElement);
    if (way === 'app') fill(area, h('p', { class: 'row' }, icon('circle-check'), h('span', { class: 'grow' }, t('You are using Veil as an app on this device.'))));
    else if (way === 'offer') fill(area, h('div', {}, button({ label: t('Install Veil as an app'), icon: 'download', kind: 'primary', onClick: () => { void attempt(install); } })));
    else if (way === 'secure') {
      fill(area, h('p', {}, t('First this device has to trust Veil. That takes a few steps, only once. Then come back here.')),
        h('div', {}, button({ label: t('Remove the browser warning'), icon: 'shield-check', onClick: () => { void attempt(openCertificateGuide); } })));
    } else {
      const list = steps();
      fill(area, list.length > 1 ? h('ol', { class: 'steps' }, list.map(step => h('li', {}, h('span', {}, step)))) : h('p', {}, list[0]));
    }
    if (had) area.querySelector('button')?.focus();
  };
  void draw();
  onOffer(() => { void draw(); });
  return { element: section(t('Veil as an app'), 'smartphone', h('p', { class: 'soft' }, t('Veil gets its own icon and window on this device. It still talks to the same Veil, and keeps nothing on the device.')), area, checks()), stop: () => onOffer(null) };
}
