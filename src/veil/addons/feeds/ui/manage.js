/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Following websites, and changing what is followed.

import { many, t } from '../../kit/i18n.js';

/** @typedef {import('./parts.js').Sources} Sources @typedef {import('./parts.js').Feed} Feed */

const NEW = 'new';

/**
 * @param {import('./parts.js').Host} host
 * @param {{ sources: () => Sources | null, follow: (job: any) => void, reload: () => Promise<unknown> }} options
 */
export function createManaging(host, { sources, follow, reload }) {
  const { h, fill, button } = host;

  /** A choice of a folder, also a new one. @param {number | null} folder */
  const folderChoice = folder => {
    const folders = sources()?.folders || [];
    let value = String(folder || '');
    const name = host.textField({ label: t('Name of the new folder'), maxLength: 60 });
    name.element.hidden = true;
    /** @type {[string, string][]} */
    const options = [['', t('None')], ...folders.map(one => /** @type {[string, string]} */ ([String(one.id), one.name])), [NEW, t('New folder')]];
    return {
      elements: [host.choiceField({ label: t('Folder'), options, value, onChange: next => { value = next; name.element.hidden = next !== NEW; if (next === NEW) name.input.focus(); } }), name.element],
      value: () => (value === NEW ? { folder_name: name.input.value.trim() } : { folder: Number(value) || 0 }),
    };
  };

  /** @param {{ file?: string, content?: string }} given */
  const bring = given => host.attempt(async () => {
    const { added, left, job } = await host.api('import', given);
    host.toast([added ? many(added, 'You follow one more feed.', 'You follow {n} more feeds.') : t('You follow all of these feeds already.'), left > 0 && many(left, 'There was no room for one.', 'There was no room for {n}.')].filter(Boolean).join(' '));
    if (job) follow(job);
    await reload();
  });
  const pickList = async () => {
    const chosen = await host.pickOne(['text'], t('Choose the OPML file that your other reader saved.'));
    if (chosen) await bring('ref' in chosen ? { file: chosen.ref } : { content: await chosen.text() });
  };

  /** @param {(path: string) => void} done */
  const add = done => {
    const field = host.textField({ label: t('Address of the website'), type: 'url', inputMode: 'url', maxLength: 2000, placeholder: 'example.org', autocomplete: 'off', autocapitalize: 'off', spellcheck: false, first: true, help: t('The start page is enough. Veil asks this website for its feed (RSS, Atom or JSON).') });
    field.input.removeAttribute('type');
    const folder = folderChoice(null);
    const problem = h('p', { class: 'problem', role: 'alert' });
    const found = h('div', { class: 'stack fill' });
    const go = button({ label: t('Follow'), icon: 'plus', kind: 'primary', type: 'submit' });
    /** @param {string} path @param {string} address */
    const ask = async (path, address) => {
      go.disabled = true;
      fill(problem);
      try {
        const reply = await host.api(path, { address, ...folder.value() });
        if (reply.feed) { dialog.close(); await reload(); host.toast(reply.known ? t('You follow this already.') : t('You follow this now.')); done(`feed/${reply.feed}`); return; }
        fill(found, h('h3', {}, t('This website has several feeds')), h('ul', { class: 'list' }, reply.found.map((/** @type {{ title: string, address: string }} */ one) => h('li', {}, h('span', { class: 'grow any-name' }, one.title || one.address, one.title && h('span', { class: 'soft small fd-address' }, one.address)), button({ label: t('Follow'), about: one.title || one.address, onClick: () => { void ask('follow', one.address); } })))));
        found.querySelector('button')?.focus();
      } catch (error) { fill(problem, host.explain(error)); field.input.focus(); } finally { go.disabled = false; }
    };
    const dialog = host.openDialog({ title: t('Follow a website'), content: [
      h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); fill(found); if (field.input.value.trim()) void ask('look', field.input.value.trim()); else field.input.focus(); } } }, field.element, folder.elements, problem, h('div', { class: 'row' }, go)), found,
      h('hr'), h('p', { class: 'soft' }, t('You used another reader before? Save your feeds there as an OPML file, and bring them here.')), h('div', { class: 'row' }, button({ label: t('Bring a list of feeds'), icon: 'upload', onClick: () => { dialog.close(); void pickList(); } }))] });
    return dialog.closed;
  };

  /** @param {Feed} feed */
  const change = feed => {
    const name = host.textField({ label: t('Name'), maxLength: 60, value: feed.title });
    const folder = folderChoice(feed.folder);
    let { whole } = feed;
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: t('Change this feed'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      try { await host.api('feed/change', { id: feed.id, title: name.input.value, whole, ...folder.value() }); dialog.close(); await reload(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, name.element, folder.elements, host.switchField({ label: t('Always get the whole text'), help: t('For feeds that only have the beginning of each article. Veil then asks for the web page when you open one.'), checked: whole, onChange: on => { whole = on; } }).element,
    h('p', { class: 'soft small any-name' }, feed.address), problem, h('div', { class: 'row' }, button({ label: t('Save'), icon: 'check', kind: 'primary', type: 'submit' })))] });
  };

  /** @param {Feed} feed @param {() => void} gone */
  const leave = async (feed, gone) => {
    if (!await host.ask({ title: t`Stop following “${feed.title}”?`, text: t('Its articles are deleted from Veil, also those with a star.'), confirm: t('Stop following') })) return;
    if (await host.attempt(() => host.api('feed/remove', { id: feed.id }))) { gone(); await reload(); }
  };
  /** @param {import('./parts.js').Folder} folder */
  const rename = folder => host.askText({ title: t('Rename the folder'), label: t('Name'), value: folder.name, confirm: t('Save'), maxLength: 60 }, async name => { await host.api('folder/change', { id: folder.id, name }); await reload(); });
  /** @param {import('./parts.js').Folder} folder @param {() => void} gone */
  const unfold = async (folder, gone) => {
    if (!await host.ask({ title: t`Delete the folder “${folder.name}”?`, text: t('You go on following the feeds in it.'), confirm: t('Delete the folder') })) return;
    if (await host.attempt(() => host.api('folder/remove', { id: folder.id }))) { gone(); await reload(); }
  };
  const save = () => { h('a', { href: host.url('export'), download: 'feeds.opml' }).click(); };
  return { add, pickList, bring, change, leave, rename, unfold, save };
}
