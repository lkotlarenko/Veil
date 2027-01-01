/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who is who, and how people look.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/** @typedef {import('./settings-addons.js').Person} Person */
/** @typedef {import('./settings-addons.js').AddonList} AddonList */

/** The first letters of the first and the last word. @param {string} name */
export function initials(name) {
  const words = name.split(/[\s-]+/).filter(word => /[\p{L}\p{N}]/u.test(word));
  return [words[0], words.length > 1 ? words[words.length - 1] : ''].map(word => [...(word || '')].find(letter => /[\p{L}\p{N}]/u.test(letter)) || '').join('').toUpperCase() || [...name][0] || '';
}

/** The picture of a person, or the first letters in their colour. The name always stands next to it. @param {Pick<Person, 'name' | 'colour'> & { id?: string, picture?: string }} person */
export function avatar({ id, name, colour, picture }) {
  const letters = h('span', { class: `avatar tag-${colour}`, 'aria-hidden': 'true' }, initials(name));
  if (picture) letters.append(h('img', { src: `/api/people/${id}/${picture}`, alt: '', draggable: false, on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } }));
  return letters;
}

/** End this session. The next page asks who is there. */
async function leaveSession() {
  await api('/api/logout', {});
  location.reload();
}

/** Say who is logged in, and let somebody else in. @param {AddonList} list */
function openPerson({ person }) {
  openDialog({ title: person.name, content: [
    h('p', { class: 'soft' }, person.owner ? t('You are the owner of this Veil. Only you can change how it runs and who may use it.') : t('What you keep in Veil is only for you. The others only see what you share with them.')),
    h('div', { class: 'stack fill' },
      button({ label: t('Switch person'), icon: 'log-out', kind: 'primary', first: true, onClick: () => { leaveSession().catch(error => { toast(explain(error), { problem: true }); }); } }),
      person.owner && h('a', { class: 'button', href: '#/settings/users/people' }, icon('users'), t('People who use this Veil')),
      h('a', { class: 'button', href: '#/shared' }, icon('share-2'), t('Shared things')),
      h('a', { class: 'button', href: '#/settings/users/you' }, icon('user'), t('Name and picture')),
      h('a', { class: 'button', href: '#/settings/security' }, icon('key-round'), t('Password')), h('a', { class: 'button', href: '#/settings/remote' }, icon('smartphone'), t('Devices')))] });
}

/** The button with the own name. As long as there is only one person, nobody needs it. @param {() => AddonList} list */
export function personButton(list) {
  const { person, household } = list();
  if (!household) return null;
  return h('button', { type: 'button', class: 'pill person', 'aria-label': t`You are ${person.name}. Switch person`, on: { click: () => openPerson(list()) } }, avatar(person), h('span', { class: 'cut' }, person.name));
}
