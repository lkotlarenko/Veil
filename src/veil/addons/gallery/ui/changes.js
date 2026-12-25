/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything that changes files or what is known about them.

import { chooseAlbum, filesText, finished } from './parts.js';
import { placeFields } from './place-fields.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

const DAYS = 30;

/**
 * Every function returns whether something was changed.
 * @param {import('./parts.js').Host} host
 * @param {{ library: () => import('./parts.js').Library, learned: (library: import('./parts.js').Library) => void, moved: () => void, here: () => number[] }} options
 *   ``learned`` gets new tags and albums, ``moved`` runs when files have another place, and ``here`` is the way to the open folder
 */
export function createChanges(host, { library, learned, moved, here }) {
  const { h, button, toast, explain, fill } = host;
  const ids = (/** @type {GalleryItem[]} */ items) => items.map(item => item.id);
  const own = (/** @type {GalleryItem[]} */ items) => items.filter(item => !item.web);
  /** Whether there is a folder for new files. */
  const hasPlace = () => library().folders.some(folder => folder.change);

  /** @param {GalleryItem[]} items @param {Record<string, unknown>} change */
  const mark = async (items, change) => { learned(await host.api('mark', { ids: ids(items), ...change })); };

  /** A dialog with a form that stays open until its work is done. @param {string} title @param {string} confirm @param {any[]} content @param {() => Promise<unknown>} work */
  const form = async (title, confirm, content, work) => {
    let done = false;
    const problem = h('p', { class: 'problem', role: 'alert' });
    const submit = button({ label: confirm, type: 'submit', kind: 'primary' });
    const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      submit.disabled = true;
      try { await work(); done = true; dialog.close(); } catch (error) { fill(problem, explain(error)); submit.disabled = false; }
    } } }, content, problem, h('div', { class: 'dialog-actions' }, submit))] });
    dialog.body.classList.add('fill');
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('[tabindex="0"], button, input, textarea'))?.focus();
    await dialog.closed;
    return done;
  };

  /** Put moved files back. @param {string} job what moved them */
  const takeBack = job => host.attempt(async () => { await follow((await host.api('move/undo', { job })).job, 'The files are back in their old folders.'); });

  /** Say how a job with several files went. @param {import('./parts.js').Job} started @param {string} good */
  const follow = async (started, good) => {
    const job = await finished(host, started);
    moved();
    const { failed, failures, undo } = job.result || {};
    const back = undo ? { action: { label: 'Undo', run: () => { void takeBack(undo); } } } : {};
    if (job.state !== 'succeeded') return; // The shell explains it.
    if (failed) toast(`${filesText(failed)} could not be used. ${failures[0].error}`, { problem: true, ...back });
    else toast(good, back);
  };

  /** @param {GalleryItem[]} items @param {boolean} copy */
  const move = async (items, copy) => {
    const files = own(items);
    if (!files.length) { toast('These are only links. Save them to a folder first.'); return false; }
    if (!copy && files.some(item => !item.change)) { toast('Some of these files are in a folder in which you can only look. You can copy them.'); return false; }
    const place = placeFields(host, library(), here());
    return form(copy ? 'Copy to a folder' : 'Move to a folder', copy ? `Copy ${filesText(files.length)}` : `Move ${filesText(files.length)}`,
      [place.element, h('p', { class: 'soft small' }, 'Veil never replaces a file. If there is one with the same name, the new one gets a number.')], async () => {
        const { job } = await host.api('move', { ids: ids(files), copy, ...place.read() });
        void follow(job, copy ? 'The files are copied.' : 'The files are moved.');
      });
  };

  /** @param {string[]} back */
  const restore = back => host.attempt(async () => {
    const { count } = await host.api('deleted/change', { ids: back });
    toast(count === back.length ? `${filesText(count)} came back.` : `${filesText(count)} came back. The others no longer exist.`);
    moved();
  });

  return {
    mark, move, hasPlace,
    save: (/** @type {GalleryItem[]} */ items, /** @type {boolean} */ saved) => host.attempt(async () => {
      await host.api('saved/change', { ids: ids(items), saved });
      toast(saved ? 'Saved.' : 'Removed from saved.');
    }),

    rate: async (/** @type {GalleryItem[]} */ items) => {
      const stars = await host.choose(`Stars for ${filesText(items.length)}`, [5, 4, 3, 2, 1, 0].map(value => ({ value, label: value ? `${value} ${value === 1 ? 'star' : 'stars'}` : 'No stars', icon: value ? 'star' : 'x' })));
      return stars !== undefined && host.attempt(async () => { await mark(items, { stars }); toast('Done.'); });
    },

    tag: async (/** @type {GalleryItem[]} */ items) => {
      let remove = false;
      const field = host.tagInput({ label: 'Tags', placeholder: 'Type a tag', spaces: true });
      field.input.maxLength = 500;
      const known = library().tags.slice(0, 30);
      return form(`Tags for ${filesText(items.length)}`, 'Done', [
        host.choiceField({ label: 'What to do', options: [['add', 'Add tags'], ['remove', 'Remove tags']], value: 'add', onChange: next => { remove = next === 'remove'; } }),
        field.element, h('p', { class: 'soft small' }, 'Put a comma between two tags. Tags are kept in Veil. Your files do not change.'),
        known.length > 0 && h('div', { class: 'field wide' }, h('span', { class: 'label' }, 'Tags that you use'), h('div', { class: 'chips' }, known.map(({ tag }) => h('button', { type: 'button', class: 'chip', on: { click: () => field.set([...field.tags(), tag]) } }, tag)))),
      ], async () => {
        field.take();
        if (!field.tags().length) throw new Error('Type a tag first.');
        await mark(items, remove ? { remove: field.tags() } : { add: field.tags() });
      });
    },

    putIntoAlbum: async (/** @type {GalleryItem[]} */ items) => {
      const album = await chooseAlbum(host, library());
      return !!album && host.attempt(async () => { await mark(items, { album: album.id }); toast(`Added to “${album.name}”.`); });
    },

    rename: async (/** @type {GalleryItem} */ item) => {
      const dot = item.name.lastIndexOf('.');
      const ending = dot > 0 ? item.name.slice(dot) : '';
      return host.askText({ title: 'Rename', label: 'New name', value: item.name.slice(0, item.name.length - ending.length), confirm: 'Rename', maxLength: 180, help: `The ending ${ending} stays. The file gets this name on your computer too.` }, async name => {
        item.name = (await host.api('rename', { id: item.id, name })).name;
      });
    },

    remove: async (/** @type {GalleryItem[]} */ items) => {
      if (items.some(item => !item.change)) { toast('Some of these files are in a folder in which you can only look.'); return false; }
      const files = own(items).length;
      const sure = await host.ask(files ? {
        title: `Delete ${filesText(items.length)}?`, confirm: 'Delete',
        text: `You can bring ${items.length === 1 ? 'it' : 'them'} back for ${DAYS} days under “Recently deleted”. After that, Veil deletes ${items.length === 1 ? 'it' : 'them'} for good.${files < items.length ? ' Links are forgotten at once.' : ''}`,
      } : { title: items.length === 1 ? 'Forget this link?' : `Forget ${items.length} links?`, confirm: 'Forget', text: 'Nothing changes on the web. You can add the address again later.' });
      return sure && host.attempt(async () => {
        const reply = await host.api('delete', { ids: ids(items) });
        if (reply.problem) toast(`${filesText(items.length - reply.deleted)} could not be deleted. ${reply.problem}`, { problem: true });
        else toast(files ? `${filesText(items.length)} deleted.` : 'Done.', reply.ids.length ? { action: { label: 'Undo', run: () => { void restore(reply.ids); } } } : {});
      });
    },

    /** Save files that are only links. @param {GalleryItem[]} items */
    download: async items => {
      const links = items.filter(item => item.web);
      const place = placeFields(host, library(), here());
      return form('Save to a folder', `Save ${filesText(links.length)}`, [place.element], async () => {
        const { job } = await host.api('links/save', { ids: ids(links), ...place.read() });
        void follow(job, 'Saved to your folder.');
      });
    },

    /** Add pictures and videos from the web. @param {number} album the album that is open */
    addFromWeb: async album => {
      const folders = hasPlace();
      let keep = folders ? 'file' : 'link';
      const field = host.textField({ label: 'Addresses', multiline: true, rows: 4, first: true, inputMode: 'url', placeholder: 'https://…', help: 'One address in each line. It has to lead to the picture or video itself, not to a page around it.' });
      const place = placeFields(host, library(), here());
      const target = h('div', { class: 'fill', hidden: !folders }, place.element);
      const progress = h('p', { class: 'soft small', role: 'status' });
      const added = await form('Add from the web', 'Add', [
        field.element,
        folders && host.choiceField({ label: 'What to keep', options: [['file', 'Save the file'], ['link', 'Only the link']], value: keep, onChange: next => { keep = next; target.hidden = next !== 'file'; } }),
        target,
        h('p', { class: 'soft small' }, 'Veil opens the address for you, so the site never sees this device. A link only works as long as the site keeps the file. Please add only what you are allowed to use.'),
        progress,
      ], async () => {
        const addresses = field.input.value.split(/\s+/).filter(Boolean);
        if (!addresses.length) throw new Error('Paste an address first.');
        if (keep === 'file') {
          const { job } = await host.api('links/save', { addresses, album, ...place.read() });
          void follow(job, 'Saved to your folder.');
          return;
        }
        /** @type {string[]} */
        const left = [];
        let problem = '';
        for (const [index, address] of addresses.entries()) {
          progress.textContent = addresses.length > 1 ? `${index + 1} of ${addresses.length}…` : 'Opening the address…';
          try { await host.api('links/add', { address, album }); } catch (error) { left.push(address); problem = explain(error); }
        }
        progress.textContent = '';
        if (left.length < addresses.length) moved();
        if (!left.length) return;
        field.input.value = left.join('\n'); // Only what did not work is still there.
        throw new Error(left.length === 1 ? problem : `${left.length} addresses did not work. ${problem}`);
      });
      if (added && keep === 'link') toast('Added to your Gallery.');
      return added;
    },

    /** Show what was deleted in the last days. */
    openDeleted: async () => {
      const list = h('ul', { class: 'list' });
      const dialog = host.openDialog({ title: 'Recently deleted', content: [h('p', { class: 'soft' }, `Files stay here for ${DAYS} days. Until then they still need space in your folders.`), list] });
      dialog.body.classList.add('fill');
      /** @param {{ id: string, name: string, place: string, size: number, deleted: number, ends: number }[]} files */
      const draw = files => {
        fill(list, files.map(file => h('li', {}, h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, file.name),
          h('span', { class: 'soft small' }, `${file.place} · ${host.sizeText(file.size)} · ${new Date(file.deleted * 1000).toLocaleDateString()}`)),
        button({ label: `Bring back ${file.name}`, icon: 'undo-2', iconOnly: true, onClick: () => change(file, false) }),
        button({ label: `Delete ${file.name} for good`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => change(file, true) }))),
        !files.length && h('li', { class: 'soft' }, 'There is nothing here.'));
      };
      /** @param {{ id: string, name: string }} file @param {boolean} forever */
      const change = async (file, forever) => {
        if (forever && !await host.ask({ title: 'Delete for good?', text: `“${file.name}” cannot be brought back afterwards.`, confirm: 'Delete for good' })) return;
        await host.attempt(async () => {
          draw((await host.api('deleted/change', { ids: [file.id], forever })).files);
          /** @type {HTMLElement | null} */ (dialog.element.querySelector('li button, button'))?.focus();
          moved();
        });
      };
      host.showLoading(list);
      if (await host.attempt(async () => draw((await host.api('deleted')).files))) /** @type {HTMLElement | null} */ (list.querySelector('button'))?.focus();
      await dialog.closed;
    },
  };
}
/** @typedef {ReturnType<typeof createChanges>} Changes */
