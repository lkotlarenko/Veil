/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The list of files that somebody handed to an addon. Choosing them happens outside of the frame.

import { KIND_ICONS } from '../components/file-picker.js';
import { sizeText } from '../components/job-card.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';

/** @typedef {import('./host.js').GivenFile} GivenFile */

/**
 * @param {(options: { kinds: string[], most: number }) => Promise<GivenFile[]>} choose
 * @param {{ kinds: string[], changed: (files: GivenFile[]) => void, most?: number }} options
 */
export function chosenFiles(choose, { kinds, changed, most = 100 }) {
  /** @type {GivenFile[]} */
  let files = [];
  const list = h('ul', { class: 'list files' });
  const status = h('p', { class: 'soft', role: 'status' });
  const add = button({ label: most === 1 ? 'Choose a file' : 'Choose files', icon: 'folder-open', kind: 'primary', first: true, onClick: async () => {
    try {
      const found = await choose({ kinds, most: most === 1 ? 1 : most - files.length });
      if (found.length) set(most === 1 ? found : [...files, ...found.filter(file => !files.some(item => item.ref === file.ref))].slice(0, most));
    } catch (error) { toast(explain(error), { problem: true }); }
  } });
  /** @param {GivenFile[]} next */
  const set = next => {
    files = next;
    add.disabled = most > 1 && files.length >= most;
    fill(list, files.map(file => h('li', {}, icon(KIND_ICONS[file.kind] || 'file'), h('div', { class: 'grow' }, h('p', { class: 'cut' }, file.name), h('p', { class: 'soft small' }, sizeText(file.size))),
      button({ label: `Remove ${file.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { set(files.filter(item => item !== file)); add.focus(); } }))));
    fill(status, files.length ? `${files.length} ${files.length === 1 ? 'file' : 'files'}, ${sizeText(files.reduce((sum, file) => sum + file.size, 0))}` : 'No files chosen yet.');
    changed(files);
  };
  set([]);
  return { element: h('div', { class: 'stack fill' }, h('div', { class: 'row' }, add, status), list), set, files: () => files };
}
