/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of files that somebody handed to an addon. Choosing them happens outside of the frame.

import { KIND_ICONS, plainList } from '../components/file-picker.js';
import { sizeText } from '../components/job-card.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { many, t } from '../kit/i18n.js';
import { createOrder } from '../kit/order.js';

/** @typedef {import('./host.js').GivenFile} GivenFile */

/**
 * @param {(options: { kinds: string[], endings: string[], most: number }) => Promise<GivenFile[]>} choose
 * @param {{ kinds: string[], endings?: string[], sorted?: boolean, changed: (files: GivenFile[]) => void, most?: number }} options
 */
export function chosenFiles(choose, { kinds, endings = [], sorted = false, changed, most = 100 }) {
  /** @type {GivenFile[]} */
  let files = [];
  /** @param {GivenFile} file */
  const row = file => [icon(KIND_ICONS[file.kind] || 'file'), h('div', { class: 'grow' }, h('p', { class: 'cut' }, file.name), h('p', { class: 'soft small' }, sizeText(file.size))),
    button({ label: t`Remove ${file.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { set(files.filter(item => item !== file)); add.focus(); } })];
  const list = sorted ? createOrder({ label: t('Files'), name: file => file.name, row, changed: next => { files = next; changed(files); } }) : plainList(row);
  const status = h('p', { class: 'soft', role: 'status' });
  const add = button({ label: most === 1 ? t('Choose a file') : t('Choose files'), icon: 'folder-open', kind: 'primary', first: true, onClick: async () => {
    try {
      const found = await choose({ kinds, endings, most: most === 1 ? 1 : most - files.length });
      if (found.length) set(most === 1 ? found : [...files, ...found.filter(file => !files.some(item => item.ref === file.ref))].slice(0, most));
    } catch (error) { toast(explain(error), { problem: true }); }
  } });
  /** @param {GivenFile[]} next */
  const set = next => {
    files = next;
    add.disabled = most > 1 && files.length >= most;
    list.set(files);
    fill(status, files.length ? `${many(files.length, '{n} file', '{n} files')}, ${sizeText(files.reduce((sum, file) => sum + file.size, 0))}` : t('No files chosen yet.'));
    changed(files);
  };
  set([]);
  return { element: h('div', { class: 'stack fill' }, h('div', { class: 'row' }, add, status), list.element), set, files: () => files };
}
