/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who is who in a household.

import { api } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';

/** @typedef {import('./settings-addons.js').Person} Person */
/** @typedef {import('./settings-addons.js').AddonList} AddonList */

/** The first letter of a name in the colour of a person. The name always stands next to it. @param {Pick<Person, 'name' | 'colour'>} person */
export const avatar = ({ name, colour }) => h('span', { class: `avatar tag-${colour}`, 'aria-hidden': 'true' }, [...name][0]?.toUpperCase() || '');

/** End this session. The next page asks who is there. */
export async function leaveSession() {
  await api('/api/logout', {});
  location.reload();
}

/** Say who is logged in, and let somebody else in. @param {AddonList} list */
function openPerson({ person }) {
  openDialog({ title: person.name, content: [
    h('p', { class: 'soft' }, person.owner ? t('You are the owner of this Veil. Only you can change how it runs and who may use it.') : t('What you keep in Veil is only for you. The other people who use this Veil do not see it.')),
    h('div', { class: 'stack fill' },
      button({ label: t('Switch person'), icon: 'log-out', kind: 'primary', first: true, onClick: () => { leaveSession().catch(error => { toast(explain(error), { problem: true }); }); } }),
      person.owner && h('a', { class: 'button', href: '#/settings/household' }, icon('users'), t('People in your household')),
      h('a', { class: 'button', href: '#/settings/security' }, icon('key-round'), t('Password and devices')))] });
}

/** The button with the own name. As long as there is only one person, nobody needs it. @param {() => AddonList} list */
export function personButton(list) {
  const { person, household } = list();
  if (!household) return null;
  return h('button', { type: 'button', class: 'pill person', 'aria-label': t`You are ${person.name}. Switch person`, on: { click: () => openPerson(list()) } }, avatar(person), h('span', { class: 'cut' }, person.name));
}
