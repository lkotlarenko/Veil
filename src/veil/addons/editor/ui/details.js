/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What a file says about itself: see all of it, change the usual parts, or remove everything.
// The same for pictures, videos and sound.

import { t } from '../../kit/i18n.js';
import { fold } from './bench.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {'title' | 'artist' | 'album' | 'author' | 'description' | 'copyright' | 'date'} Field
 * @typedef {Partial<Record<Field, string>>} Tags
 * @typedef {{ groups: { name: string, rows: { name: string, value: string }[] }[], more: number, fields: Tags, place: { latitude: number, longitude: number } | null, allowed: Field[], can_copy: boolean }} About
 */

/** @type {[Field, string, Record<string, any>][]} */
const FIELDS = [
  ['title', t('Title'), {}], ['artist', t('Artist'), { autocapitalize: 'words' }], ['album', t('Album'), {}], ['author', t('Author'), { autocapitalize: 'words' }],
  ['description', t('Description'), { multiline: true, rows: 3, maxLength: 2000 }], ['copyright', t('Copyright'), {}],
  ['date', t('Date'), { maxLength: 19, placeholder: t('For example 2026-05-24'), help: t('Year, month and day. A time can follow, such as 14:30.') }],
];
const KEPT = 20;

/**
 * ``first`` is the file whose details are shown, ``files`` are all of them. ``fits`` tells what the result can hold. ``note`` is said first.
 * @param {Host} host
 * @param {{ first: () => string, files: () => string[], fits: (field: Field) => boolean, remove: boolean, where: () => { folder: string, download: string }, started: (job: Job) => void, changed: () => void, note?: string }} options
 */
export function createDetails(host, { first, files, fits, remove, where, started, changed, note }) {
  const { h, button } = host;
  /** What the user wrote. Everything else stays as it is in each file. @type {Tags} */
  let written = {};
  /** @type {Map<string, About>} */
  const known = new Map();
  let asked = '';

  const strip = host.switchField({ label: t('Remove all details'), help: t('Leaves out the place, the camera, the date, the names and everything else that was noted in the file. Keep this on for files that you share.'), checked: remove, onChange: () => { update(); changed(); } });
  const inputs = FIELDS.map(([name, label, options]) => ({ name, ...host.textField({ label, maxLength: 200, autocapitalize: 'sentences', ...options, on: { input: (/** @type {Event} */ event) => { written = { ...written, [name]: /** @type {HTMLInputElement} */ (event.target).value }; changed(); } } }) }));
  const about = h('p', { class: 'soft small' });
  const place = h('p', { class: 'row small', hidden: true }, host.icon('triangle-exclamation-point'), h('span', { class: 'grow' }, t('This file tells where it was made. Everyone who gets it can see that.')));
  const problem = h('p', { class: 'problem small', role: 'alert' });
  const look = button({ label: t('Show everything in the file'), icon: 'info', onClick: () => { void showAll(); } });
  const copy = button({ label: t('Save with these details only'), icon: 'copy', onClick: () => { void save(); } });
  const only = h('div', { class: 'stack stack-tight' }, h('div', {}, copy), h('p', { class: 'soft small' }, t('Changes nothing but the details, and leaves out all other edits. That is quick, and picture and sound stay exactly as they are.')));

  /** @param {string} ref @returns {Promise<About>} */
  const read = async ref => {
    const old = known.get(ref);
    if (old) return old;
    const next = /** @type {About} */ (await host.api('details/look', { file: ref }));
    known.set(ref, next);
    for (const key of known.keys()) { if (known.size <= KEPT) break; known.delete(key); }
    return next;
  };
  const showAll = async () => {
    try {
      const { groups, more, place: spot } = await read(first());
      const dialog = host.openDialog({ title: t('Everything in the file'), content: [
        spot && h('div', { class: 'card stack stack-tight' }, h('h3', { class: 'row' }, host.icon('triangle-exclamation-point'), t('This file tells where it was made')),
          h('p', {}, t`Latitude ${spot.latitude}, longitude ${spot.longitude}`),
          h('p', { class: 'soft small' }, t('Everyone who gets this file can find that place on a map. “Remove all details” leaves it out.'))),
        !groups.length && h('p', {}, t('There are no details in this file.')),
        ...groups.map(({ name, rows }) => h('section', { class: 'stack stack-tight fill' }, h('h3', {}, name), h('dl', { class: 'ed-facts' }, rows.map(row => h('div', {}, h('dt', {}, row.name), h('dd', { class: 'any-name' }, row.value)))))),
        more > 0 && h('p', { class: 'soft small' }, t`${more} more are not shown here. They are removed with the others.`),
      ] });
      dialog.body.classList.add('fill');
    } catch (error) { host.toast(host.explain(error), { problem: true }); }
  };
  const save = async () => {
    copy.disabled = true;
    try {
      const { job } = await host.api('details/start', { files: files(), ...where(), ...question(true) });
      started(job);
    } catch (error) { host.fill(problem, host.explain(error)); } finally { copy.disabled = false; }
  };
  /** ``whole`` also asks for fields that only the original has a place for. @param {boolean} [whole] */
  const question = (whole = false) => {
    const allowed = known.get(first())?.allowed;
    const usable = Object.entries(written).filter(([name]) => (whole ? !allowed || allowed.includes(/** @type {Field} */ (name)) : fits(/** @type {Field} */ (name))));
    return { details: !strip.input.checked, tags: /** @type {Tags} */ (Object.fromEntries(usable)) };
  };

  const element = /** @type {HTMLDetailsElement} */ (fold(host, t('Details inside the file'), note ? h('p', { class: 'soft small' }, note) : null, strip.element, place, h('div', {}, look), h('div', { class: 'stack fill' }, inputs.map(field => field.element)), about, problem, only));
  element.addEventListener('toggle', () => update());

  const update = () => {
    host.fill(problem);
    const ref = first();
    const now = known.get(ref);
    const count = new Set(files()).size;
    const keeps = !strip.input.checked;
    place.hidden = !now?.place || !keeps;
    for (const { name, element: field, input } of inputs) {
      field.hidden = !fits(name);
      // This is what the result will say. Several files keep their own words.
      const text = written[name] ?? (keeps && count < 2 && now?.fields[name] || '');
      if (input.value !== text) input.value = text;
    }
    only.hidden = !now?.can_copy;
    host.fill(about, count > 1 ? t`What you write here counts for all ${count} files. Empty fields change nothing.` : keeps ? t('Empty a field to remove only this one.') : t('Only what you write here gets into the new file.'));
    if (!element.open || !element.checkVisibility() || now || !ref || asked === ref) return;
    asked = ref;
    read(ref).then(() => update(), error => host.fill(problem, host.explain(error))).finally(() => { if (asked === ref) asked = ''; });
  };
  return {
    element, update, question,
    written: () => written,
    /** @param {Tags} tags */
    setWritten: tags => { written = tags; },
  };
}
