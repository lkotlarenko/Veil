/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Songs from web pages. Another addon loads them, and Tunes only says what it wants.

import { many, number, t } from '../../kit/i18n.js';
import { clock, fileOf, songRow } from './parts.js';

/**
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ number: number, url: string, title: string, duration: number, by: string }} Item
 * @typedef {{ url: string, title: string, by: string, duration: number, sound?: unknown, items?: Item[], more?: boolean }} Found
 */

/** @param {import('./parts.js').Kit} kit @returns {import('./parts.js').View} */
export function createBring(kit) {
  const { host, player } = kit;
  const { h, fill, button, icon, explain, toast } = host;
  const element = h('div', { class: 'stack fill tn-page' });
  /** @type {any} */
  let state = null;
  let address = '';
  let busy = false; // Something is on the page that must not go away by itself.

  /** @param {Job} job @param {(job: Job) => import('../../../web/static/kit/dom.js').Child[]} finished */
  const follow = (job, finished) => {
    busy = true;
    const { element: card } = host.jobCard(job, now => (now.state === 'succeeded' ? finished(now) : host.jobProblem(now, { label: t('Back'), run: drawForm })));
    fill(element, card);
    host.focusElement(/** @type {HTMLElement} */ (card.querySelector('button, input')));
  };

  const drawForm = () => {
    busy = false;
    const field = host.textField({ label: t('Address of the page'), type: 'url', inputMode: 'url', value: address, placeholder: 'https://', autocomplete: 'off', maxLength: 2000 });
    const go = button({ label: t('Look for songs'), icon: 'search', kind: 'primary', type: 'submit' });
    fill(element, h('form', { class: 'card stack fill', on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      address = field.input.value.trim();
      go.disabled = true;
      try { follow((await host.api('import/look', { url: address })).job, drawFound); } catch (error) { toast(explain(error), { problem: true }); } finally { go.disabled = false; }
    } } }, h('h2', {}, t('Import songs')), field.element, h('p', { class: 'soft small' }, t('The address of a song, an album or a playlist. Only save what you may copy.')), h('div', {}, go)));
    host.focusElement(field.input);
  };

  /** @param {Item[]} items @param {(count: number) => void} changed */
  const listOf = (items, changed) => {
    const status = h('p', { role: 'status' });
    const rows = items.map(item => {
      const box = /** @type {HTMLInputElement} */ (h('input', { type: 'checkbox', checked: true, 'aria-label': item.title, on: { change: () => { count(); } } }));
      const note = [item.duration ? clock(item.duration) : '', item.by].filter(Boolean).join(' · ');
      return { item, box, element: h('li', {}, h('label', { class: 'row grow tn-choice' }, box, h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, item.title), note && h('span', { class: 'soft small any-name' }, note)))) };
    });
    const chosen = () => rows.filter(({ box }) => box.checked);
    const count = () => { const some = chosen().length; fill(status, many(rows.length, '{0} of {n} song chosen', '{0} of {n} songs chosen', number(some))); changed(some); };
    /** @param {boolean} on */
    const mark = on => { for (const { box } of rows) box.checked = on; count(); };
    count();
    return { element: h('div', { class: 'stack fill' }, status, h('div', { class: 'row' }, button({ label: t('Choose all'), onClick: () => mark(true) }), button({ label: t('Choose none'), onClick: () => mark(false) })), h('ul', { class: 'list tn-found' }, rows.map(row => row.element))),
      value: () => chosen().map(({ item }) => ({ number: item.number, url: item.url, title: item.title })) };
  };

  /** @param {Job} job */
  const drawFound = job => {
    const found = /** @type {Found} */ (job.result);
    const place = host.soundPlaceField({ id: host.addon.id, name: host.addon.name, folders: state.folders, playlists: state.playlists });
    const save = button({ label: t('Import'), icon: 'download', kind: 'primary', onClick: async () => {
      save.disabled = true;
      try {
        const { job: next } = await host.api('import/start', { url: found.url, title: found.title, by: found.by, ...(list ? { items: list.value() } : {}), album: album?.input.checked || false, ...place.value() });
        follow(next, drawSaved);
      } catch (error) { toast(explain(error), { problem: true }); } finally { save.disabled = false; }
    } });
    const list = found.items ? listOf(found.items, count => { save.disabled = !count; }) : null;
    const album = found.items ? host.switchField({ label: t('This is one album'), help: t('The songs then get its name and a number.'), checked: /^album\b/i.test(found.title) }) : null;
    const { import_format: format } = host.addon.values;
    return [h('h2', { class: 'any-name' }, found.title), h('p', { class: 'soft small' }, [found.by, found.duration ? clock(found.duration) : '', new URL(found.url).hostname].filter(Boolean).join(' · ')),
      found.more && h('p', { class: 'row small' }, icon('info'), h('span', { class: 'grow' }, t`This list is longer. Veil shows the first ${number(found.items?.length || 0)} songs.`)),
      list?.element, album?.element, place.element,
      h('p', { class: 'soft small' }, t`Saved as ${String(format)}, with cover and names. You can change this in the settings of Tunes.`),
      h('div', { class: 'row' }, save, button({ label: t('Another address'), kind: 'quiet', onClick: () => { address = ''; drawForm(); } }))];
  };

  /** @param {Job} job */
  const drawSaved = job => {
    /** @type {{ name: string, state: string, note: string, song?: string }[]} */
    const files = job.result.files;
    const ids = files.filter(file => file.state === 'done' && file.song).map(file => Number(file.song));
    const songs = h('ul', { class: 'tn-list', 'aria-label': t('Songs') });
    const further = h('div', { class: 'row' });
    void host.attempt(async () => {
      if (!ids.length) return;
      const { songs: there } = await host.api('describe', { ids: ids.slice(0, 200) });
      player.know(there);
      fill(songs, there.map((/** @type {import('./parts.js').Song} */ song) => songRow(kit, song, { play: () => { void player.playSongs(ids, ids.indexOf(song.id)); } })));
      if (there.length === 1) fill(further, host.openers('audio').map(({ id, icon: sign, action }) => button({ label: action, icon: sign, onClick: () => host.openIn(id, [fileOf(kit, there[0])]) })));
    });
    const failed = files.filter(file => file.state !== 'done');
    return [h('h2', { class: 'row' }, icon('circle-check'), many(files.length, '{0} of {n} song is in your library', '{0} of {n} songs are in your library', number(ids.length))),
      files.length === 1 && files[0].note && h('p', { class: 'soft' }, files[0].note),
      h('div', { class: 'row' }, ids.length > 0 && button({ label: t('Play'), icon: 'play', kind: 'primary', onClick: () => { void player.playSongs(ids); } }),
        job.result.playlist > 0 && button({ label: t('Open the playlist'), icon: 'list-music', onClick: () => host.go(`playlists/${job.result.playlist}`) }),
        button({ label: t('Import more'), onClick: () => { address = ''; drawForm(); } })),
      songs, further, failed.length > 0 && h('ul', { class: 'list' }, failed.map(file => h('li', {}, icon('triangle-exclamation-point'), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, file.name), h('p', { class: 'small problem' }, file.note)))))];
  };

  const begin = async () => {
    if (busy) return;
    state = await host.api('import');
    const loader = state.loader;
    if (!loader) { fill(element, host.emptyState({ icon: 'cloud-download', title: t('An addon is missing for this'), text: t('The Media Downloader saves songs from web pages for Tunes. Switch it on in the settings, under “Addons”.'), action: host.isOwner ? { label: t('Open the settings'), icon: 'settings', run: () => { location.hash = '#/settings/addons'; } } : undefined })); return; }
    if (!loader.ready) { fill(element, host.emptyState({ icon: 'cloud-download', title: t`${loader.name} is not ready yet`, text: t('It saves songs from web pages for Tunes, and is switched off until you want it. Open it once, and follow its first steps. Then come back.'), action: { label: t`Open ${loader.name}`, icon: 'cloud-download', run: () => { location.hash = `#/${loader.id}`; } } })); return; }
    if (!state.folders.length) { fill(element, host.emptyState({ icon: 'folder', title: t('There is no folder for new songs'), text: t('Choose a folder with your music first. New songs are saved there.') })); return; }
    drawForm();
  };
  return { element, load: begin, changed: () => {} };
}
