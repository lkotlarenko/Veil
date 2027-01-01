/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Looks for mistakes, and then installs the addon, saves it as a file or prepares it for the community list.

import { LANGUAGE, number, t } from '../../kit/i18n.js';

/** @typedef {import('./desk.js').Item} Item */
const RULES = 'https://github.com/lkotlarenko/Veil/blob/main/docs/community/README.md';
const PLACE = 'https://github.com/lkotlarenko/Veil/upload/main/docs/community/addons';

/** @param {import('./desk.js').Desk} desk @param {(path: string) => void} go @returns {import('./desk.js').View} */
export function createShare(desk, go) {
  const { host, kit } = desk;
  const { h, fill, button, icon } = host;
  const names = new Intl.DisplayNames([LANGUAGE], { type: 'language' });
  const found = h('div', { class: 'stack fill', role: 'status' });
  const actions = [
    button({ label: t('Install into my Veil'), icon: 'download', kind: 'primary', onClick: () => host.attempt(async () => { const { name, data } = await make(); if (await kit.install(name, bytes(data))) host.toast(t('Your addon is installed.')); }) }),
    button({ label: t('Save as a file'), icon: 'package', onClick: () => host.attempt(async () => { const { name, data } = await make(); host.saveFile(name, new Blob([bytes(data)])); }) }),
  ];
  const address = host.textField({ label: t('Public address of this file'), type: 'url', inputMode: 'url', maxLength: 500, placeholder: 'https://github.com/name/repository/raw/main/my-addon-1.0.0.veiladdon', help: t('On GitHub, open the file, hold “Download raw file” or click it with the right button, and copy the address.') });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const checksum = h('p', { class: 'soft small any-name' });
  const entry = h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); fill(problem); void host.api('entry', { id: desk.project().project.id, address: address.input.value.trim() })
    .then(made => { host.saveFile(made.name, made.text); host.toast(t`The file for ${made.title} is ready.`); }).catch(error => fill(problem, host.explain(error))); } } }, address.element, problem, h('div', {}, button({ label: t('Make the file for the list'), icon: 'list-checks', type: 'submit' })));
  const step = (/** @type {string} */ title, /** @type {import('../../kit/dom.js').Child[]} */ ...rest) => h('li', { class: 'stack stack-tight fill' }, h('h3', {}, title), rest);
  const outside = (/** @type {string} */ href, /** @type {string} */ text) => h('a', { class: 'button', href, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), text);
  const element = h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Is everything right?')), found),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Use it')), h('p', { class: 'soft' }, t('Installed, it is one of your tools. The file works in every other Veil, too.')), h('div', { class: 'row' }, actions), checksum),
    h('details', { class: 'card' }, h('summary', {}, h('strong', {}, t('Give it to everybody'))), h('ol', { class: 'mk-steps' },
      step(t('Publish the source'), h('p', { class: 'soft' }, t('Put your addon into a public repository, for example on GitHub. Write its address under “About” as the website.'))),
      step(t('Publish the file'), h('p', { class: 'soft' }, t('Save the file above, and upload it to the same repository. Give every version a file of its own, and never change one that is out.'))),
      step(t('Make the file for the list'), h('p', { class: 'soft' }, t('Veil checks your addon like the community list does, and writes its checksum and all facts for you.')), entry),
      step(t('Propose it'), h('p', { class: 'soft' }, t('Open the list, drop the file there, and choose “Propose changes”. You need a free account. Automatic checks and a person look at it.')), h('div', { class: 'row' }, outside(PLACE, t('Open the list')), outside(RULES, t('Read the rules')))))));

  /** @param {string} data */
  const bytes = data => Uint8Array.from(atob(data), letter => letter.charCodeAt(0));
  async function make() {
    await desk.done();
    const made = await host.api('package', { id: desk.project().project.id });
    fill(checksum, `SHA-256 ${made.facts.sha256}`);
    return made;
  }
  /** @param {boolean} bad @param {string} text @param {string} [where] @param {string} [path] */
  const line = (bad, text, where, path) => h('li', {}, icon(bad ? 'triangle-exclamation-point' : 'lightbulb'), h('div', { class: 'grow' }, h('p', { class: bad ? 'problem' : '' }, text), where && h('p', { class: 'soft small' }, where)),
    path && button({ label: t('Go there'), about: text, icon: 'arrow-right', onClick: () => go(path) }));
  async function look() {
    fill(found, h('p', { class: 'soft' }, t('One moment…')));
    await desk.done();
    try {
      const { wrong, better, flaws, untranslated } = await host.api('check', { id: desk.project().project.id, icons: kit.icons });
      const pages = new Map(desk.design().pages.map(page => [page.id, page.title]));
      actions.forEach(item => { item.disabled = wrong.length > 0; });
      const where = (/** @type {Item} */ hint) => (hint.file ? (hint.line ? t`${hint.file}, line ${hint.line}` : hint.file) : '');
      const lines = [...wrong.map((/** @type {Item} */ hint) => line(true, hint.text, where(hint), hint.file && `code/${hint.file}@${hint.line}`)),
        ...flaws.map((/** @type {Item} */ flaw) => line(false, flaw.text, pages.get(flaw.page), `pages/${flaw.page}/${flaw.part}`)),
        ...better.map((/** @type {Item} */ hint) => line(false, hint.text, where(hint), hint.file && `code/${hint.file}@${hint.line}`)),
        ...Object.entries(untranslated).filter(([, count]) => count).map(([language, count]) => line(false, t`Some texts are not translated yet: ${number(Number(count))}`, names.of(language), 'words'))];
      fill(found, h('p', {}, h('strong', {}, wrong.length ? t('This has to be repaired first.') : lines.length ? t('It works. Some things could be better.') : t('Everything is right.'))), lines.length > 0 && h('ul', { class: 'list' }, lines));
    } catch (error) { fill(found, h('p', { class: 'problem' }, host.explain(error))); }
  }
  return { element, show: () => { void look(); } };
}
