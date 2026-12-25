/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Notes: texts for every device on top, and the notes below.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createClips } from './clips.js';
import { createNote } from './note.js';
import { written } from './pictures.js';
import { heardAs } from './sounds.js';

/**
 * @typedef {{ id: number, title: string, excerpt: string, size: number, folder: string, tags: string[], pinned: boolean, changed: number, version: number }} Row
 * @typedef {{ name: string, count: number }} Group
 * @typedef {{ notes: Row[], total: number, folders: Group[], tags: Group[] }} List
 */

const PAUSE = 200;

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, icon, button } = host;
  let search = '';
  let folder = '';
  let tag = '';
  let shown = 1; // Parts of the list.
  /** @type {number | undefined} */
  let timer;

  const clips = createClips(host);
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search in all notes'), 'aria-label': t('Search in all notes'), autocomplete: 'off', data: { search: '' }, on: { input: () => {
    clearTimeout(timer);
    timer = setTimeout(() => { search = field.value.trim(); shown = 1; void live.reload(); }, PAUSE);
  } } });
  const filters = h('div', { class: 'row' });
  const list = h('ul', { class: 'list notes-list' });
  const status = h('p', { class: 'soft', role: 'status' });
  const more = button({ label: t('Show more'), onClick: () => { shown += 1; void live.reload(); } });
  const add = button({ label: t('New note'), icon: 'plus', kind: 'primary', onClick: () => host.go('note/new') });
  const all = h('div', { class: 'stack fill' },
    h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)),
    clips.element,
    h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Your notes')), add), h('div', { class: 'search' }, icon('search'), field), filters, status, list, h('div', {}, more)));
  const single = h('div', { class: 'stack fill', hidden: true });

  /** @param {string} what @param {string} sign @param {Group[]} groups @param {string} value @param {(name: string) => void} use */
  const filter = (what, sign, groups, value, use) => (groups.length || value) && button({ label: `${what}: ${value || t('all')}`, icon: sign, pressed: !!value, onClick: async () => {
    const chosen = await host.choose(what, [{ value: '', label: t('All') }, ...groups.map(group => ({ value: group.name, label: group.name, note: many(group.count, '{n} note', '{n} notes') }))], value);
    if (chosen !== undefined) { use(chosen); shown = 1; await live.reload(); }
    host.focusElement(/** @type {HTMLElement} */ ([...filters.children].find(item => item.textContent?.startsWith(what)) || field));
  } });

  /** @param {Row} note */
  const row = note => h('li', {}, h('a', { class: 'notes-link', href: `#/notes/note/${note.id}`, data: { note: note.id } },
    h('span', { class: 'row' }, note.pinned && icon('pin'), h('strong', { class: 'cut' }, note.title || note.excerpt || t('Empty note'))),
    note.title && note.excerpt && h('span', { class: 'soft notes-excerpt' }, note.excerpt),
    h('span', { class: 'soft small' }, [new Date(note.changed * 1000).toLocaleDateString(LOCALE, { dateStyle: 'medium' }), note.folder, ...note.tags.map(name => `#${name}`)].filter(Boolean).join(' · '))));

  const live = host.live(async () => {
    /** @param {number} start @returns {Promise<List>} */
    const part = start => host.api(`list?${new URLSearchParams({ search, folder, tag, start: String(start) })}`);
    const found = await part(0);
    for (let count = 1; count < shown && found.notes.length < found.total; count += 1) found.notes.push(...(await part(found.notes.length)).notes);
    return found;
  }, ({ notes, total, folders, tags }) => {
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.note : undefined;
    fill(filters, filter(t('Folder'), 'folder', folders, folder, name => { folder = name; }), filter(t('Tag'), 'tag', tags, tag, name => { tag = name; }));
    fill(list, notes.map(row));
    more.hidden = notes.length >= total;
    fill(status, total ? many(total, '{n} note', '{n} notes') : search || folder || tag ? t('Nothing matches.') : t('No notes yet. A note can be a text, a list to tick off, or both.'));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-note="${focused}"]`))?.focus();
  });

  const note = createNote(host, single, () => live.value()?.folders.map(group => group.name) || []);
  fill(host.root, h('div', { class: 'tool notes' }, all, single));
  return {
    show: async path => {
      const [, id] = /^note\/(\d{1,15}|new)$/.exec(path) || [];
      await note.leave();
      all.hidden = !!id;
      single.hidden = !id;
      if (id) { clips.sounds.quiet(); await note.open(id === 'new' ? null : Number(id)); if (!live.value()) void live.reload(); return; }
      await Promise.all([live.reload(), clips.load(path.startsWith('clip/'))]);
    },
    canClose: () => !note.writing(),
    hide: () => { clips.sounds.quiet(); void note.leave(); },
    settingsChanged: () => { void clips.load(); },
    receive: async files => {
      const images = files.filter(file => file.kind === 'image').map(file => file.ref);
      if (images.length) {
        const where = await host.choose(images.length === 1 ? t('Where should the picture go?') : t`Where should the ${images.length} pictures go?`, [
          { value: 'share', label: t('On all your devices'), note: t('They see it at once') }, { value: 'note', label: t('In a new note') }]);
        if (!where) return;
        await host.attempt(async () => {
          const { pictures } = await host.api('bring-pictures', { files: images, share: where === 'share' });
          if (where === 'share') { host.toast(t('Shared with all your devices.')); await clips.load(); return; }
          host.go(`note/${(await host.api('save', { body: pictures.map(written).join('\n') })).note.id}`);
        });
        return;
      }
      const sounds = files.filter(file => file.kind === 'audio').map(file => file.ref);
      if (sounds.length) {
        const where = await host.choose(sounds.length === 1 ? t('Where should the sound go?') : t`Where should the ${sounds.length} sounds go?`, [
          { value: 'share', label: t('On all your devices'), note: t('They hear it at once') }, { value: 'note', label: t('In a new note') }]);
        if (!where) return;
        await host.attempt(async () => {
          const found = await clips.sounds.bring(sounds, where === 'share');
          if (!found.length) return;
          if (where === 'share') { host.toast(t('Shared with all your devices.')); await clips.load(); return; }
          host.go(`note/${(await host.api('save', { body: found.map(heardAs).join('\n') })).note.id}`);
        });
        return;
      }
      let last = 0;
      await host.attempt(async () => { for (const file of files) last = (await host.api('import', { file: file.ref })).note.id; });
      if (last) host.go(files.length > 1 ? '' : `note/${last}`);
    },
  };
}
