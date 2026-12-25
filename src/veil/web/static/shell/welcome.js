/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The first minutes with Veil: a picture, and a few good first steps. All of it is also in the settings.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { install, onOffer, wayToInstall } from '../kit/install.js';
import { avatar } from './person.js';
import { choosePicture } from './profile.js';
import { slug } from './settings-map.js';

/** @typedef {import('./settings-addons.js').AddonList} AddonList */
/** @typedef {{ icon: string, title: string, text: string, run: () => unknown, done?: boolean }} Step */

/** @param {{ list: () => AddonList, use: (next: AddonList) => void }} shell */
export function welcomePage({ list, use }) {
  const face = h('div', { class: 'row portrait-row' });
  const steps = h('ul', { class: 'first-steps', 'aria-label': t('Good first steps') });
  /** What this page did already. @type {Set<string>} */
  const done = new Set();
  let stopped = false;

  /** @param {string} picture */
  const keep = async picture => {
    const { person } = await api('/api/me/picture', { picture });
    use({ ...list(), person });
    drawFace();
    face.querySelector('button')?.focus();
  };
  const drawFace = () => {
    const { person } = list();
    fill(face, avatar(person), h('div', { class: 'stack stack-tight' }, h('p', { class: 'soft' }, person.picture ? t('This is how the others see you.') : t('Without a picture, Veil shows your initials.')),
      h('div', { class: 'row' }, button({ label: person.picture ? t('Another picture') : t('Choose a picture'), icon: 'image', onClick: () => attempt(async () => { const picture = await choosePicture(); if (picture) await keep(picture); }) }),
        person.picture && button({ label: t('Remove'), icon: 'trash', kind: 'quiet', onClick: () => attempt(() => keep('')) }))));
  };

  const go = (/** @type {string} */ place) => () => { location.hash = `#/settings/${place}`; };
  const draw = async () => {
    const { addons, person } = list();
    const [desktop, network, way] = await Promise.all([person.owner ? api('/api/desktop-icon') : { state: 'unavailable' }, api('/api/network'), wayToInstall()]);
    if (stopped) return;
    /** @type {(Step | false)[]} */
    const all = [
      // Tools that show what is in folders of this computer are empty without them.
      ...(person.owner ? addons.flatMap(addon => addon.settings.filter(setting => setting.kind === 'folders').map(setting => ({ icon: addon.icon, title: setting.label, text: t`For ${addon.name}. Veil only uses the folders that you choose.`,
        done: !!addon.values[setting.name]?.length, run: go(`addons/built-in-addons/${addon.id}/${slug(setting.label)}`) }))) : []),
      { icon: 'smartphone', title: t('Connect a phone'), text: t('Use Veil on your phone, tablet or TV in the same Wi-Fi.'), done: network.enabled, run: () => attempt(async () => { await (await import('./connect.js')).openConnect(() => { void draw(); }); }) },
      desktop.state !== 'unavailable' && { icon: 'monitor', title: t('Put Veil on the desktop'), text: t('An icon that opens Veil on this computer.'), done: desktop.state === 'on', run: () => attempt(async () => { await api('/api/desktop-icon', { enabled: true }); toast(t('The icon is on the desktop.')); await draw(); }) },
      (way === 'offer' || done.has('app')) && { icon: 'download', title: t('Use Veil as an app'), text: t('With its own window, like any other program.'), done: way === 'app' || done.has('app'), run: () => attempt(async () => { if (await install()) done.add('app'); await draw(); }) },
      { icon: 'archive', title: t('Bring back a backup'), text: t('If you used Veil before, or on another computer.'), run: go('backup/restore') },
    ];
    const at = [...steps.children].findIndex(item => item.contains(document.activeElement));
    fill(steps, all.filter(step => !!step).map(({ icon: sign, title, text, run, done: ready }) => h('li', {}, h('button', { type: 'button', class: 'first-step', on: { click: run } },
      icon(ready ? 'circle-check' : sign), h('span', { class: 'grow' }, h('strong', {}, title), h('span', { class: 'soft small' }, text), ready && h('span', { class: 'hidden-label' }, t('Done'))), icon('chevron-right')))));
    if (at >= 0) steps.children[Math.min(at, steps.children.length - 1)]?.querySelector('button')?.focus({ preventScroll: true });
  };
  onOffer(() => { void draw(); });
  drawFace();
  const element = h('div', { class: 'welcome stack' }, h('header', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, t`Welcome, ${list().person.name}`), h('p', { class: 'soft' }, t('Veil is ready. You can do these things now or later. All of them are in the settings, too.'))),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Your picture')), face),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Good first steps')), steps),
    h('div', {}, button({ label: t('Start using Veil'), icon: 'house', kind: 'primary', first: true, onClick: () => { location.hash = '#/'; } })));
  return { element, load: draw, stop: () => { stopped = true; onOffer(null); } };
}
