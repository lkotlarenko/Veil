/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people read about an addon by somebody else before they trust it.

import { sizeText } from '../components/job-card.js';
import { openDialog } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { sentences, t } from '../kit/i18n.js';

/**
 * @typedef {{ permission: string, optional: boolean, off: boolean, icon: string, title: string, text: string, new: boolean, strong: boolean, risk: 'low' | 'some' | 'high', risk_name: string }} Want
 * @typedef {{ id: string, name: string, version: string, author: string, license: string, homepage: string, description: string, icon: string, category: string, words: string, listed: boolean,
 *   has_program: boolean, new_program: boolean, wants: Want[], repository: string, address: string }} Facts
 * @typedef {Facts & { sha256: string, size: number, state: 'new' | 'installed' | 'update' | 'other', before: string }} Offer
 */

/** Everything that somebody should know about an addon before trusting it. @param {Facts} addon @param {boolean} [linked] whether its addresses can be opened */
export function factsOf(addon, linked = false) {
  /** @type {[string, string][]} */
  const rows = [[t('Author'), addon.author], [t('Version'), addon.version], [t('Licence'), addon.license], [t('From'), addon.address || t('A file on this device')],
    [t('Kind'), addon.has_program ? t('A page and a program. The program runs locked in, without access to your files. It can learn the name of your account on this computer.') : t('Only a page. It brings no program.')]];
  if (addon.homepage) rows.push([t('Website'), addon.homepage]);
  return [h('dl', { class: 'facts' }, rows.flatMap(([name, value]) => [h('dt', {}, name), h('dd', { class: 'any-name' }, linked && value.startsWith('https://') ? h('a', { class: 'outside', href: value, target: '_blank', rel: 'noopener noreferrer' }, value) : value)])),
    h('h3', {}, t('What it may do')),
    addon.wants.some(want => want.optional) && h('p', { class: 'soft' }, t('You can take most of it away again at any time, in the settings under Addons.')),
    h('ul', { class: 'list wants' }, addon.wants.length ? addon.wants.map(want => h('li', {}, icon(want.icon), h('div', { class: 'grow' },
      h('p', { class: 'title' }, h('strong', {}, want.title), h('span', { class: `badge risk ${want.risk}` }, want.risk_name), want.new && h('span', { class: 'badge warn' }, t('New'))), h('p', { class: `any-name${want.strong ? '' : ' soft'}` }, want.text))))
      : h('li', {}, icon('circle-check'), h('p', {}, t('Nothing besides showing its page.'))))];
}

/** The warning before every installation. @param {Offer} offer @returns {Promise<boolean>} */
export async function confirmInstall(offer) {
  let agreed = false;
  const update = offer.state === 'update';
  const dialog = openDialog({ title: update ? t`Update “${offer.name}” to ${offer.version}?` : t`Install “${offer.name}”?`, className: 'large', content: [
    h('div', { class: 'warning' }, icon('triangle-exclamation-point'), h('div', { class: 'grow' }, h('p', {}, h('strong', {}, t('This addon was made by someone else. It is not part of Veil, and no one at Veil checked it.'))),
      offer.listed && h('p', {}, t('It is in the community list. Automatic checks looked at its description, its licence and its files, but they cannot tell whether it means well.')),
      h('p', {}, t('Only go on if you know and trust its author. Never type passwords of other services into it.')))),
    update && h('p', {}, sentences(t`You have version ${offer.before}.`, offer.new_program && t('The new version also brings a program.'), offer.wants.some(want => want.new) && t('It wants more than before.'))),
    ...factsOf(offer),
    h('details', {}, h('summary', {}, t('Technical details')), h('p', { class: 'small any-name' }, `${sizeText(offer.size)}, SHA-256 ${offer.sha256}`)),
    h('div', { class: 'dialog-actions sticky' }, button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }),
      button({ label: update ? t('Update') : t('Install'), kind: 'danger', onClick: () => { agreed = true; dialog.close(); } }))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return agreed;
}
