/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The files of the addon as code. The colours lie below a usual text field, so that everything that people know about writing works.

import { t } from '../../kit/i18n.js';
import { pick } from './form.js';
import { pieces } from './highlight.js';

/** @typedef {{ text: string, file: string, line: number }} Found */

const PAUSE = 700;
/** What the Creator writes itself. @type {Record<string, string>} */
const OURS = {
  'ui/builder.js': t('The Addon Creator writes this file again with every change. Put your own code into ui/index.js.'),
  'ui/design.js': t('This is what you arranged on the pages. Changes here appear in the builder, as long as the file only has plain values.'),
};

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View} */
export function createCode(desk) {
  const { host, kit } = desk;
  const { h, fill, button } = host;
  let path = '';
  let timer = 0;
  /** What is in the field, until it is saved. @type {string | null} */
  let dirty = null;
  const files = h('div', { class: 'mk-files' });
  const note = h('p', { class: 'soft small' });
  const problems = h('div', { role: 'status' });
  const numbers = h('div', { class: 'mk-numbers', 'aria-hidden': 'true' });
  const colours = h('pre', { class: 'mk-colours', 'aria-hidden': 'true' });
  const field = h('textarea', { class: 'mk-text', spellcheck: false, autocapitalize: 'none', autocomplete: 'off', wrap: 'off', on: {
    input: () => { dirty = field.value; paint(); clearTimeout(timer); timer = setTimeout(save, PAUSE); },
    keydown: (/** @type {KeyboardEvent} */ event) => {
      if (event.key === 's' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); void save(); return; }
      // Tab writes two spaces. After Escape it leaves the field, as on every page.
      if (event.key === 'Escape') { leaving = true; return; }
      if (event.key === 'Tab' && !event.shiftKey && !leaving && !event.ctrlKey && !event.altKey) { event.preventDefault(); field.setRangeText('  ', field.selectionStart, field.selectionEnd, 'end'); field.dispatchEvent(new Event('input', { bubbles: true })); }
      if (event.key !== 'Tab') leaving = false;
    },
    blur: () => { leaving = false; },
  } });
  let leaving = false;
  const editor = h('div', { class: 'mk-editor' }, numbers, h('div', { class: 'mk-layers' }, colours, field));
  const picture = h('div', {});
  const element = h('div', { class: 'stack fill' }, files, note, editor, picture, problems, h('p', { class: 'soft small' }, t('Everything is saved while you write. Tab writes two spaces. Press Escape first to leave the field with Tab.')));

  function paint() {
    fill(colours, pieces(field.value, path).map(([kind, text]) => (kind ? h('span', { class: `mk-c-${kind}` }, text) : text)), '\n');
    const lines = field.value.split('\n').length;
    if (numbers.childElementCount !== lines) fill(numbers, Array.from({ length: lines }, (_, index) => h('span', {}, String(index + 1))));
  }
  async function save() {
    clearTimeout(timer);
    timer = 0;
    if (dirty === null) return;
    const text = dirty;
    dirty = null;
    if (await desk.send('file', { path, text })) await look();
  }
  /** Say what is wrong in the files, with a way there. */
  async function look() {
    try {
      const { wrong, better } = await host.api('check', { id: desk.project().project.id, icons: kit.icons });
      const marks = /** @type {Found[]} */ ([...wrong, ...better]).filter(item => item.file === path && item.line).map(item => item.line);
      [...numbers.children].forEach((line, index) => line.classList.toggle('mk-wrong', marks.includes(index + 1)));
      fill(problems, wrong.length + better.length === 0 ? h('p', { class: 'row' }, host.icon('circle-check'), t('Nothing is wrong.'))
        : h('ul', { class: 'list' }, [...wrong.map((/** @type {Found} */ item) => [item, true]), ...better.map((/** @type {Found} */ item) => [item, false])].map(([item, bad]) => h('li', {}, host.icon(bad ? 'triangle-exclamation-point' : 'lightbulb'),
          h('div', { class: 'grow' }, h('p', { class: bad ? 'problem' : '' }, item.text), item.file && h('p', { class: 'soft small' }, item.line ? t`${item.file}, line ${item.line}` : item.file)),
          item.file && typeof desk.project().files[item.file] === 'string' && button({ label: t('Go there'), about: item.text, icon: 'arrow-right', iconOnly: true, kind: 'quiet', onClick: () => { open(item.file, item.line); } })))));
    } catch (error) { fill(problems, h('p', { class: 'problem' }, host.explain(error))); }
  }
  /** @param {string} next @param {number} [line] */
  function open(next, line = 0) {
    void save();
    const all = desk.project().files;
    path = next in all ? next : 'ui/index.js' in all ? 'ui/index.js' : Object.keys(all)[0];
    const content = all[path];
    fill(files, h('div', { class: 'mk-field' }, pick(desk, { label: t('File'), options: Object.keys(all).map(name => [name, name]), value: path, changed: name => open(name) }),
      h('div', { class: 'row' }, button({ label: t('New file'), icon: 'file-plus', iconOnly: true, onClick: () => { void add(); } }), button({ label: t('Rename'), about: path, icon: 'pencil', iconOnly: true, kind: 'quiet', disabled: path === 'veil-addon.json' || path in OURS, onClick: () => { void rename(); } }),
        button({ label: t('Delete'), about: path, icon: 'trash', iconOnly: true, kind: 'quiet', disabled: path === 'veil-addon.json' || path in OURS, onClick: () => { void remove(); } }))));
    fill(note, OURS[path] || (desk.project().locked.includes(path) ? t('This step of the database is out already. Add a new one instead of changing it.') : null));
    const text = typeof content === 'string';
    editor.hidden = !text;
    fill(picture);
    if (!text) { void showPicture(path); return; }
    field.value = content;
    field.readOnly = path === 'ui/builder.js';
    field.setAttribute('aria-label', t`The content of ${path}`);
    paint();
    if (line) {
      const at = content.split('\n').slice(0, line - 1).join('\n').length + (line > 1 ? 1 : 0);
      field.focus();
      field.setSelectionRange(at, content.indexOf('\n', at) < 0 ? content.length : content.indexOf('\n', at));
      numbers.children[line - 1]?.scrollIntoView({ block: 'center' });
    }
    void look();
  }
  /** @param {string} name */
  async function showPicture(name) {
    try {
      const { data } = await host.api(`picture?${new URLSearchParams({ id: desk.project().project.id, path: name })}`);
      const kind = name.toLowerCase().endsWith('.svg') ? 'svg+xml' : name.split('.').pop()?.replace('jpg', 'jpeg');
      if (path === name) fill(picture, h('img', { class: 'mk-picture', src: `data:image/${kind};base64,${data}`, alt: name }));
    } catch (error) { fill(picture, h('p', { class: 'soft' }, host.explain(error))); }
  }
  const add = () => host.askText({ title: t('New file'), label: t('Name of the file'), help: t('Such as ui/sums.js. Everything that the page uses is in the folder ui.'), value: 'ui/', confirm: t('Add'), maxLength: 120 }, async name => {
    if (name in desk.project().files) throw new Error(t('There is a file with this name already.'));
    if (await desk.send('file', { path: name, text: '' })) open(name);
  });
  const rename = () => host.askText({ title: t('Rename'), label: t('Name of the file'), value: path, confirm: t('Rename'), maxLength: 120 }, async name => { await save(); if (name !== path && await desk.send('move', { path, to: name })) open(name); });
  const remove = async () => {
    if (!await host.ask({ title: t`Delete “${path}”?`, text: t('This cannot be undone.'), confirm: t('Delete') })) return;
    clearTimeout(timer);
    dirty = null;
    if (await desk.send('file', { path, text: null })) open('');
  };
  return { element, show: wanted => { const [name, line] = wanted.split('@'); open(name || path, Number(line) || 0); }, hide: () => { void save(); } };
}
