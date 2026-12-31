/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Give a finished addon to others: the own repository, or the community list that everybody can see in Veil.

import { api, upload } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { saveFile } from '../kit/clipboard.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { openFiles } from '../kit/open-files.js';

const RULES = 'https://github.com/lkotlarenko/Veil/blob/main/docs/community/README.md';
const PLACE = 'https://github.com/lkotlarenko/Veil/upload/main/docs/community/addons';

/** @param {string} href @param {string} text */
const outside = (href, text) => h('a', { class: 'button outside', href, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), text);
/** @param {string} title @param {...(string | Node)} text */
const step = (title, ...text) => h('li', { class: 'stack stack-tight fill' }, h('h3', {}, title), ...text.map(part => (typeof part === 'string' ? h('p', { class: 'soft' }, part) : part)));

/** The form that writes the file for the list. */
function entryForm() {
  /** @type {File | null} */
  let file = null;
  const problem = h('p', { class: 'problem', role: 'alert' });
  const name = h('p', { class: 'any-name', role: 'status' }, t('No file yet.'));
  const input = h('input', { type: 'file', accept: '.veiladdon', hidden: true, 'aria-label': t('Addon file'), on: { change: () => { file = input.files?.[0] || null; input.value = ''; if (file) fill(name, file.name); ready(); } } });
  const address = textField({ label: t('Public address of this file'), placeholder: 'https://github.com/name/repository/raw/main/my-addon-1.0.0.veiladdon', maxLength: 500, inputMode: 'url',
    help: t('On GitHub, open the file, hold “Download raw file” or click it with the right button, and copy the address.'), on: { input: () => ready() } });
  const make = button({ label: t('Make the file for the list'), icon: 'list-checks', kind: 'primary', type: 'submit', disabled: true });
  const ready = () => { make.disabled = !file || !address.input.value.trim(); };
  return h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void attempt(async () => {
    if (!file) return;
    make.disabled = true;
    fill(problem);
    try {
      const { ref } = (await upload('/api/files/upload', file, () => {}, new AbortController().signal)).file;
      try {
        const made = await api('/api/studio/entry', { ref, address: address.input.value.trim() });
        saveFile(made.name, made.text);
        toast(t`The file for ${made.title} is ready.`);
      } finally { void api('/api/files/remove', { ref }).catch(() => {}); }
    } catch (error) { fill(problem, explain(error)); } finally { ready(); }
  }); } } }, h('div', { class: 'row' }, button({ label: t('Choose your package'), icon: 'folder-open', onClick: () => { void openFiles(input); } }), name), input, address.element, problem, h('div', { class: 'row' }, make));
}

/** @param {boolean} demo @returns {{ element: HTMLElement }} */
export function sharePart(demo) {
  return { element: h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('share-2'), t('Two ways to share')),
      h('p', {}, h('strong', {}, t('Your own repository.')), ' ', t('Put your package and its list into a public repository. Anyone who has its address can install your addon right away. No approval is needed.')),
      h('p', {}, h('strong', {}, t('The community list.')), ' ', t('Everyone can find your addon in Veil by its name. Automatic checks and a person look at your proposal first.'))),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('list-checks'), t('Into the community list')),
      h('ol', { class: 'studio-steps' },
        step(t('Publish the source'), t('Put your addon into a public repository, for example on GitHub. It needs an open licence, and its description has to name the address of the repository as its website.')),
        step(t('Publish the package'), t('Upload the finished .veiladdon file to the same repository. Give every version a file of its own, and never change one that is out.')),
        step(t('Make the file for the list'), t('Veil looks at your package like the check on GitHub does, and writes the file for you.'), demo ? h('p', { class: 'soft' }, t('This works in the desktop app.')) : entryForm()),
        step(t('Propose it'), t('Open the list on GitHub, drop the file there, and choose “Propose changes”. You need a free account. The answer of the check appears below your proposal after a few minutes.'), h('div', { class: 'row' }, outside(PLACE, t('Open the list on GitHub')), outside(RULES, t('Read the rules')))),
        step(t('Bring a new version'), t('Do the last three steps again with a higher version. People see the update when they look for one.'))))) };
}
