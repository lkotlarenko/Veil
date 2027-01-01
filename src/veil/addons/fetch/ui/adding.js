/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All ways in which links come to Fetch: written or pasted into a dialog, pasted or dropped anywhere on the page, or in a text file.

import { t } from '../../kit/i18n.js';
import { createSites } from './sites.js';

const MAX_TEXT = 2_000_000; // The same as in links.py.

/** Read a text file as the server would. @param {File} file */
async function readText(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const wide = { 'fffe': 'utf-16le', 'feff': 'utf-16be' }[[...bytes.slice(0, 2)].map(byte => byte.toString(16).padStart(2, '0')).join('')];
  return new TextDecoder(wide || 'utf-8').decode(bytes);
}

/** @param {import('./parts.js').Host} host @param {() => void} added The links are in the collector now */
export function createAdding(host, added) {
  const { h, button, textField, openDialog, toast, explain, fill, root } = host;
  const sites = createSites(host);

  /** @param {Record<string, unknown>} data */
  const look = async data => { await host.api('look', data); added(); };
  /** @param {Record<string, unknown>} data */
  const lookNow = async data => { try { await look(data); } catch (error) { toast(explain(error), { problem: true }); } };
  /** @param {File[]} files */
  const lookInto = async files => {
    if (files.some(file => file.size > MAX_TEXT * 2)) { toast(t('This file is too large. Use one with fewer links.'), { problem: true }); return; }
    await lookNow({ text: (await Promise.all(files.map(readText))).join('\n') });
  };

  async function open() {
    const field = textField({ label: t('Links'), multiline: true, rows: 6, maxLength: MAX_TEXT, inputMode: 'url', first: true, placeholder: 'https://', help: t('One or many, also web pages. Any text will do, Fetch finds the links in it and the files behind them.') });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const go = button({ label: t('Look up links'), icon: 'search', kind: 'primary', type: 'submit' });
    /** @type {(() => unknown) | null} */
    let then = null;
    /** @param {() => unknown} next */
    const leave = next => { then = next; dialog.close(); };
    const form = h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      go.disabled = true;
      fill(problem);
      try { await host.api('look', { text: field.input.value }); leave(added); } catch (error) { fill(problem, explain(error)); } finally { go.disabled = false; }
    } } }, field.element, problem,
    h('div', { class: 'row' }, button({ label: t('Open a text file'), icon: 'file-text', onClick: () => leave(async () => {
      const chosen = await host.pickOne(['text'], t('Fetch looks for links in it.'));
      if (chosen) await ('ref' in chosen ? lookNow({ file: chosen.ref }) : lookInto([chosen]));
    }) }), button({ label: t('Sites with a login'), icon: 'key-round', kind: 'quiet', onClick: () => leave(() => sites.open()) })),
    h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), go));
    const dialog = openDialog({ title: t('Add links'), content: [form] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    await /** @type {(() => unknown) | null} */ (then)?.();
  }

  const here = () => root.checkVisibility() && !document.querySelector('dialog[open]');
  /** @param {DataTransfer | null} data */
  const hasLinks = data => !!data && ['Files', 'text/uri-list', 'text/plain'].some(type => data.types.includes(type));
  /** @param {boolean} on */
  const mark = on => { root.classList.toggle('drop-here', on); };
  const { signal } = host;
  document.addEventListener('dragover', event => { if (event.defaultPrevented || !here() || !hasLinks(event.dataTransfer)) return; event.preventDefault(); mark(true); }, { signal });
  document.addEventListener('dragleave', event => { if (!event.relatedTarget) mark(false); }, { signal });
  document.addEventListener('drop', event => {
    mark(false);
    const data = event.dataTransfer;
    if (event.defaultPrevented || !here() || !data || !hasLinks(data)) return;
    event.preventDefault();
    if (data.files.length) void lookInto([...data.files]); else void lookNow({ text: data.getData('text/uri-list') || data.getData('text/plain') });
  }, { signal });
  document.addEventListener('paste', event => {
    const { target, clipboardData: data } = event;
    if (event.defaultPrevented || !here() || !data || (target instanceof Element && target.closest('input, textarea, [contenteditable]'))) return;
    const text = data.getData('text/plain');
    if (!text && !data.files.length) return;
    event.preventDefault();
    if (text) void lookNow({ text }); else void lookInto([...data.files]);
  }, { signal });

  return { open, look: (/** @type {string} */ text) => lookNow({ text }), receive: (/** @type {string} */ ref) => lookNow({ file: ref }) };
}
