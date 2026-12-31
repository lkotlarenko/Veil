/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The last section: what kind of files to make, and where they go.

import { t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { createDetails } from './details.js';
import { choices } from './sections.js';

/**
 * @typedef {import('./edits.js').Edits} Edits
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 */

const INSIDE = t('Edited');
const MAX_EDGE = 16383;
const PAUSE = 400;
/** @type {[string, string][]} */
const SIZES = [['0', t('Unchanged')], ['3840', '3840'], ['2048', '2048'], ['1200', '1200'], ['own', t('Custom size')]];

/**
 * @param {import('./sections.js').Editor} editor
 * @param {{ files: () => InputFile[], edits: () => Edits, started: (job: Job) => void, changed: () => void }} options
 */
export function exportSection({ host, recipe: now, file, set }, { files, edits, started, changed }) {
  const { h, button } = host;
  let format = 'same';
  let own = false;
  const formats = h('div', { class: 'fill' });
  const size = choices(host, { label: t('Longest side in pixels'), options: SIZES, choose: key => {
    own = key === 'own';
    if (own) { update(now()); width.input.focus(); } else set({ size: [Number(key), Number(key)] });
  } });
  const side = (/** @type {string} */ label, /** @type {0 | 1} */ index) => host.textField({ label, type: 'number', min: 0, max: MAX_EDGE, inputMode: 'numeric', placeholder: t('Any'), on: { input: (/** @type {Event} */ event) => {
    const value = Math.max(0, Math.min(MAX_EDGE, Math.round(Number(/** @type {HTMLInputElement} */ (event.target).value) || 0)));
    const next = /** @type {[number, number]} */ ([...now().size]);
    next[index] = value;
    set({ size: next }, `size-${index}`);
  } } });
  const width = side(t('Width up to'), 0);
  const height = side(t('Height up to'), 1);
  const custom = h('div', { class: 'ed-pairs' }, width.element, height.element);
  const measured = h('p', { class: 'soft small', role: 'status' });
  const folder = host.folderField({ inside: INSIDE, both: true });
  const details = createDetails(host, { first: file, files: () => files().map(item => item.ref), fits: name => name !== 'artist' && name !== 'album', remove: true, where: folder.question, started, changed });
  const go = button({ label: t('Export'), icon: 'download', kind: 'primary', onClick: () => { void begin(); } });

  const begin = async () => {
    go.disabled = true;
    try {
      const { shared, own: single } = edits();
      const reply = await host.api('start', { files: files().map(item => item.ref), ...folder.question(), format, ...details.question(), shared, own: single });
      started(reply.job);
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { go.disabled = false; }
  };

  let timer = 0;
  let asked = '';
  const measure = () => {
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      if (element.hidden || !file()) return;
      const question = JSON.stringify({ file: file(), recipe: now() });
      if (question === asked) return;
      asked = question;
      try {
        const { width: across, height: down } = await host.api('measure', JSON.parse(question));
        if (question === asked) host.fill(measured, t`This picture gets ${across} × ${down} pixels. Pictures are never made larger.`);
      } catch { host.fill(measured); asked = ''; }
    }, PAUSE);
  };
  /** @param {import('./edits.js').Recipe} recipe */
  const update = ({ size: [across, down] }) => {
    const known = across === down && SIZES.some(([key]) => key === String(across));
    if (!known) own = true;
    size.set(own ? 'own' : String(across));
    custom.hidden = !own;
    for (const [{ input }, value] of /** @type {const} */ ([[width, across], [height, down]])) if (Number(input.value) !== value) input.value = value ? String(value) : '';
    folder.expect(files().length);
    go.lastChild?.replaceWith(files().length > 1 ? t`Export ${files().length} pictures` : t('Export picture'));
    details.update();
    measure();
  };
  const element = h('div', { class: 'stack fill' }, formats,
    h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Save results to')), folder.element),
    fold(host, t('Size'), size.element, custom), details.element, measured, h('div', {}, go), h('p', { class: 'soft small' }, t('Your original files always stay as they are.')));
  return {
    element, update, written: details.written, setWritten: details.setWritten, format: () => format, load: folder.load, owner: folder.owner,
    /** @param {import('../../../web/static/components/preset-cards.js').Preset[]} list */
    setFormats: list => host.fill(formats, host.presetCards({ label: t('Format'), presets: list, value: format, onChange: id => { format = id; changed(); } })),
  };
}
