/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who made Veil, and what it is made with. People are in credits.json, libraries in licences.js.

import { textField } from '../kit/form.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { many, t } from '../kit/i18n.js';
import { LIBRARIES } from './licences.js';
import { plain } from './settings-map.js';
import { attempt, section } from './settings-parts.js';
import { openNews } from './upkeep.js';

/** @typedef {{ name: string, roles: string[], link?: string }} Person */
/** @typedef {{ source: string, problems: string, people: Person[] }} Credits */

/** What people did. A role without a name here is left out. @type {Record<string, [string, string]>} */
const ROLES = { creator: [t('Made Veil'), 'heart'], code: [t('Code'), 'code'], design: [t('Design'), 'palette'], translation: [t('Translations'), 'languages'],
  addons: [t('Addons'), 'blocks'], writing: [t('Guides and texts'), 'book-open'], testing: [t('Testing'), 'bug'] };
/** @type {[string, string][]} */
const GROUPS = [['included', t('Inside Veil')], ['packages', t('Packages that Veil uses')], ['installers', t('Only in the installers')], ['fetched', t('Set up only if you want them')]];

/** Only real web pages become links. @param {string} [address] */
const safe = address => (address?.startsWith('https://') ? address : '');
/** @param {string} href @param {string} text @param {string} sign @param {string} [about] */
const outside = (href, text, sign, about) => h('a', { class: 'button', href, target: '_blank', rel: 'noopener noreferrer', 'aria-label': about ? `${text}: ${about}` : null }, icon(sign), text);

/** @param {Person} person */
const personItem = ({ name, roles, link }) => h('li', { class: 'stack stack-tight credits-person' },
  h('strong', { class: 'any-name' }, name),
  h('ul', { class: 'row credits-roles', 'aria-label': t`What ${name} did` }, roles.filter(role => Object.hasOwn(ROLES, role)).map(role => h('li', { class: 'row credits-role' }, icon(ROLES[role][1]), ROLES[role][0]))),
  safe(link) && h('div', {}, outside(safe(link), t('Web page'), 'external-link', name)));

/** @param {import('./licences.js').Library} library */
const libraryItem = ({ name, licence, link, text, full }) => h('li', { class: 'stack stack-tight credits-library' },
  h('strong', { class: 'any-name' }, name), h('span', {}, text), h('span', { class: 'soft small any-name' }, licence),
  h('div', { class: 'row' }, safe(link) && outside(safe(link), t('Web page'), 'external-link', name)),
  full && h('details', {}, h('summary', { 'aria-label': t`Licence of ${name}` }, t('Read the licence')), h('p', { class: 'small credits-full', lang: 'en', tabIndex: 0 }, full)));

/** The search and the list of everything that comes from other people. */
function libraries() {
  const list = h('div', { class: 'stack fill' });
  const count = h('p', { class: 'soft', role: 'status' });
  const field = textField({ label: t('Search libraries and licences'), type: 'search', maxLength: 60, on: { input: () => draw() } });
  const draw = () => {
    const words = plain(field.input.value).split(/\s+/).filter(Boolean);
    const found = LIBRARIES.filter(({ name, licence, text }) => { const all = plain(`${name} ${licence} ${text}`); return words.every(word => all.includes(word)); });
    fill(count, found.length ? many(found.length, '{n} library', '{n} libraries') : t('Nothing has this name. Try another word.'));
    fill(list, GROUPS.map(([id, title]) => { const own = found.filter(({ group }) => group === id); return own.length > 0 && h('section', { class: 'stack fill' }, h('h3', {}, title), h('ul', { class: 'credits-list' }, own.map(libraryItem))); }));
  };
  draw();
  return section(t('Libraries and licences'), 'library', h('p', {}, t('Veil stands on the work of many others. Thank you!')), field.element, count, list);
}

/** @param {import('./settings-addons.js').AddonList} list */
export function creditsPart({ version, person, demo }) {
  const people = h('ul', { class: 'credits-list' });
  const links = h('div', { class: 'row' });
  void attempt(async () => {
    const answer = await fetch(new URL(`./credits.json?v=${version}`, import.meta.url));
    const { source, problems, people: all } = /** @type {Credits} */ (await answer.json());
    fill(people, all.map(personItem));
    // The owner has a tool for reports, which leaves out everything private.
    fill(links, outside(source, t('Source code'), 'code'), person.owner && !demo ? h('a', { class: 'button', href: '#/settings/advanced/diagnostics-and-bug-reports' }, icon('bug'), t('Report a problem')) : outside(problems, t('Report a problem'), 'bug'));
  });
  return { element: h('div', { class: 'settings-part' },
    section(t('About Veil'), 'info', h('p', {}, t`Veil ${version}`), h('p', {}, t('Your own toolbox, made with care, free for everybody, and without advertising or anybody watching.')),
      h('p', { class: 'soft' }, t('Free software by Elly and contributors, under the AGPL-3.0.')), links,
      h('div', { class: 'row' }, person.owner && !demo && button({ label: t('What is new'), icon: 'sparkles', onClick: () => { void attempt(openNews); } }), !demo && h('a', { class: 'button', href: '#/welcome' }, icon('compass'), t('Show the first steps again')))),
    section(t('People'), 'heart', h('p', {}, t('These people made Veil what it is.')), people,
      h('p', { class: 'soft' }, t('Would you like to help? Code, translations, addons and good ideas are welcome. The page of the source code says how to begin.'))),
    libraries()) };
}
