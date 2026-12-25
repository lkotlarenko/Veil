/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One Drop: put files in, and get them on another device. There is the own one, and perhaps one for the whole household.

import { createSender } from './sender.js';

/**
 * @typedef {'here' | 'waiting' | 'sending' | 'both' | 'away'} Place
 * @typedef {{ id: string, name: string, kind: string, size: number, created: number, expires: number | null, service: string, place: Place, sent: number, who: string, mine?: boolean }} DropFile ``who`` added it, in a household. Only files that are ``mine`` can be deleted.
 * @typedef {{ files: DropFile[], used: number, arriving: number, capacity: number, room: number, most: number, service: string, elsewhere: number, problem: string, household?: boolean }} State ``household`` tells whether there is a Drop for everybody.
 * @typedef {import('./sender.js').Sending} Sending
 */

const SEARCH_FROM = 12; // A shorter list needs no search.
const PAUSE = 150;
const INSIDE = 'Dropped';
const HERE = 'They stay on your computer with Veil.';
/** What can be looked at here. */
const SHOWN = ['image', 'video', 'audio'];
/** @type {Record<string, string>} */
const ICONS = { image: 'image', video: 'film', audio: 'file-music', text: 'file-text', deck: 'layers' };

/** @param {number} seconds */
function duration(seconds) {
  for (const [length, name] of /** @type {[number, string][]} */ ([[86400, 'day'], [3600, 'hour'], [60, 'minute']])) {
    const count = Math.round(seconds / length);
    if (count >= 1) return `${count} ${name}${count === 1 ? '' : 's'}`;
  }
  return 'less than a minute';
}

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ together: boolean, learned?: (state: State) => void }} options ``together`` is the Drop of the household
 */
export function createShelf(host, { together, learned }) {
  const { h, fill, icon, button, sizeText, toast, ask, explain } = host;
  const base = together ? 'household/' : '';
  /** The name of a file for other tools. @param {{ id: string }} file */
  const nameOutside = file => `${together ? 'household-' : ''}${file.id}`;
  /** @type {State | null} */
  let state = null;
  let search = '';
  let shown = false;

  // --- Sending ---

  const input = h('input', { type: 'file', multiple: true, hidden: true, 'aria-label': 'Files to send', on: { change: () => { add([...input.files || []]); input.value = ''; } } });
  const choose = button({ label: 'Drop files', icon: 'upload', kind: 'primary', first: true, onClick: () => input.click() });
  const goal = h('span', {}, together ? 'Everybody in your household can see and get them.' : HERE);
  const zone = h('div', { class: 'drop-zone' }, choose, h('p', { class: 'soft' }, 'Choose files', h('span', { class: 'drag-hint' }, ', or drag them onto this page'), '. ', goal), input);
  const sendingHead = h('h2', { 'aria-live': 'polite' });
  const sendingList = h('ul', { class: 'list' });
  const stopAll = button({ label: 'Stop all', icon: 'x', onClick: () => { sender.stop([...sender.entries()]); } });
  const sending = h('section', { class: 'card stack fill', hidden: true }, h('div', { class: 'row row-apart' }, sendingHead, stopAll), sendingList);

  /** @type {Map<Sending, { element: HTMLElement, update: () => void }>} */
  const sendingRows = new Map();
  /** @param {Sending} entry */
  const sendingRow = entry => {
    const bar = h('progress', { class: 'progress', max: Math.max(1, entry.file.size), value: 0, 'aria-label': `Sending ${entry.file.name}` });
    const text = h('p', { class: 'small soft' });
    const again = button({ label: 'Try again', onClick: () => { sender.again(entry); stop.focus(); } });
    const stop = button({ label: `Stop sending ${entry.file.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { sender.stop([entry]); } });
    const element = h('li', {}, h('div', { class: 'grow stack stack-tight fill' }, h('p', { class: 'cut' }, entry.file.name), bar, text), again, stop);
    const update = () => {
      const left = entry.file.size - entry.done;
      bar.value = entry.done;
      bar.hidden = entry.state === 'failed';
      again.hidden = entry.state !== 'failed';
      text.className = `small ${entry.state === 'failed' ? 'problem' : 'soft'}`;
      fill(text, {
        waiting: `Waiting · ${sizeText(entry.file.size)}`,
        lost: `${sizeText(entry.done)} of ${sizeText(entry.file.size)} · The connection was lost. Trying again…`,
        failed: entry.problem,
        sending: [`${sizeText(entry.done)} of ${sizeText(entry.file.size)}`, entry.speed && left ? `${sizeText(entry.speed)} per second` : '', entry.speed && left ? `${duration(left / entry.speed)} left` : ''].filter(Boolean).join(' · '),
      }[entry.state]);
    };
    return { element, update };
  };

  const sender = createSender(host, base, entry => {
    if (entry && sendingRows.has(entry)) { sendingRows.get(entry)?.update(); countSending(); return; }
    const entries = sender.entries();
    const focused = sending.contains(document.activeElement);
    for (const [old, { element }] of sendingRows) if (!entries.includes(old)) { element.remove(); sendingRows.delete(old); }
    for (const item of entries) {
      if (sendingRows.has(item)) continue;
      const row = sendingRow(item);
      sendingRows.set(item, row);
      row.update();
      sendingList.append(row.element);
    }
    countSending();
    // The button with the focus disappears together with its file.
    if (focused && (sending.hidden || !sending.contains(document.activeElement))) host.focusElement(/** @type {HTMLElement} */ ((!sending.hidden && sendingList.querySelector('button:not([hidden])')) || choose));
  });
  const countSending = () => {
    const entries = sender.entries();
    const left = entries.filter(entry => entry.state !== 'failed').length;
    const title = left ? `Sending ${left} ${left === 1 ? 'file' : 'files'}` : `${entries.length} ${entries.length === 1 ? 'file was' : 'files were'} not sent`;
    if (sendingHead.textContent !== title) fill(sendingHead, title); // Screen readers read every change.
    stopAll.hidden = entries.length < 2;
    sending.hidden = !entries.length;
  };

  /** @param {File[]} files */
  const add = files => {
    const most = state?.most || files.length;
    if (files.length > most) toast(`Drop holds up to ${most} files. The rest was left out.`, { problem: true });
    if (files.length) sender.add(files.slice(0, most));
  };

  // --- What is there ---

  const meter = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': 'Used room in Drop' });
  const usage = h('p', { class: 'grow' });
  const tight = h('p', { class: 'small soft', hidden: true });
  const elsewhere = h('p', { class: 'small soft', hidden: true });
  const badge = h('span', { class: 'drop-badge' });
  const problemText = h('p', { class: 'problem grow' });
  const problem = h('div', { class: 'row', role: 'status', hidden: true }, problemText, button({ label: 'Try again', onClick: () => { host.api('again', {}).then(load).catch(error => { toast(explain(error), { problem: true }); }); } }));
  const count = h('h2');
  const clear = button({ label: 'Clear all', icon: 'trash', kind: 'danger', onClick: () => { void clearAll(); } });
  const field = h('input', { class: 'input', type: 'search', placeholder: 'Search by name', 'aria-label': 'Search by name', autocomplete: 'off', on: { input: () => { search = field.value.trim().toLowerCase(); draw(); } } });
  const searchArea = h('div', { class: 'search', hidden: true }, icon('search'), field);
  const list = h('ul', { class: 'list drop-files' });
  const nothing = h('p', { class: 'soft', role: 'status' });
  const files = h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, count, clear), searchArea, nothing, list);

  /** @type {Map<string, { element: HTMLElement, note: HTMLElement }>} */
  const rows = new Map();
  /** @param {DropFile} file */
  const placeText = file => ({
    here: '', away: `At ${file.service || 'a service that was removed'}`, both: `At ${file.service || 'a service that was removed'}`,
    waiting: `Waits for ${file.service}`, sending: `${sizeText(file.sent)} are at ${file.service}`,
  }[file.place]);
  /** @param {DropFile} file */
  const note = file => [together && `From ${file.who || 'somebody who is not here any more'}`, sizeText(file.size), placeText(file), new Date(file.created * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }),
    file.expires && `Deleted in ${duration(Math.max(0, file.expires - Date.now() / 1000))}`].filter(Boolean).join(' · ');
  /** @param {DropFile} file */
  const makeRow = file => {
    const details = h('p', { class: 'small soft' });
    return { note: details, element: h('li', { data: { item: `${base}file/${file.id}` } }, icon(ICONS[file.kind] || 'file'), h('div', { class: 'grow' }, h('p', { class: 'name', title: file.name }, file.name), details),
      h('div', { class: 'row actions' },
        SHOWN.includes(file.kind) && button({ label: `Open ${file.name}`, icon: file.kind === 'image' ? 'eye' : 'play', iconOnly: true, kind: 'quiet', onClick: () => { void open(file); } }),
        (SHOWN.includes(file.kind) || (file.kind && host.canSend([file]))) && button({ label: `Use ${file.name}`, icon: 'wand-sparkles', iconOnly: true, kind: 'quiet', onClick: () => { void use(latest(file)); } }),
        h('a', { class: 'button icon-only', href: host.url(`${base}download/${file.id}`), download: file.name, 'aria-label': `Download ${file.name}`, title: 'Download' }, icon('download')),
        file.mine !== false && button({ label: `Delete ${file.name}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void remove(file); } }))) };
  };

  /** Change only what is different, so that the focus stays where it is. */
  const draw = () => {
    if (!state) return;
    const { files: all, used, arriving, capacity, room } = state;
    meter.max = capacity;
    meter.value = used + arriving;
    fill(usage, h('strong', {}, sizeText(used)), ` of ${sizeText(capacity)} used${arriving ? ` · ${sizeText(arriving)} arriving` : ''}`);
    const fits = Math.max(0, capacity - used - arriving);
    tight.hidden = room >= fits;
    const { service } = state;
    if (!together) fill(goal, service ? `They are kept at ${service}.` : HERE);
    fill(badge, icon(service ? 'cloud' : 'hard-drive'), service || 'This computer');
    elsewhere.hidden = !state.elsewhere;
    fill(elsewhere, `${sizeText(state.elsewhere)} more are in another place, because Drop kept its files there before.`);
    problem.hidden = !state.problem;
    const words = state.problem && `${state.problem} Until it works, the files wait on this computer.`;
    if (problemText.textContent !== words) fill(problemText, words);
    fill(tight, `The disk of the computer is almost full, so only ${sizeText(room)} more fit.`);
    fill(count, all.length ? `${all.length.toLocaleString()} ${all.length === 1 ? 'file' : 'files'}` : 'Nothing here yet');
    clear.hidden = !all.some(file => file.mine !== false);
    searchArea.hidden = all.length <= SEARCH_FROM && !search;
    const visible = all.filter(file => file.name.toLowerCase().includes(search));
    nothing.hidden = !!visible.length;
    fill(nothing, all.length ? 'Nothing matches.' : together ? 'Drop a file here to pass it to the others. It appears at once for everybody in your household.' : 'Drop a file on one device. It appears here at once on every other device that is logged in.');
    const kept = new Set(visible.map(file => file.id));
    const focused = [...rows.values()].findIndex(({ element }) => element.contains(document.activeElement));
    for (const [id, { element }] of rows) if (!kept.has(id)) { element.remove(); rows.delete(id); }
    let next = list.firstElementChild;
    for (const file of visible) {
      let row = rows.get(file.id);
      if (!row) { row = makeRow(file); rows.set(file.id, row); }
      fill(row.note, note(file));
      if (row.element === next) next = next.nextElementSibling; else list.insertBefore(row.element, next);
    }
    if (focused >= 0 && document.activeElement === document.body) {
      const row = list.children[Math.min(focused, list.children.length - 1)];
      host.focusElement(/** @type {HTMLElement} */ (row?.querySelector('a') || choose));
    }
  };

  let request = 0;
  const load = async () => {
    request += 1;
    const mine = request;
    const reply = await host.api(`${base}files`);
    if (mine === request) { state = reply; draw(); learned?.(reply); }
  };
  let timer = 0;
  // Several files often change together.
  const reload = () => { clearTimeout(timer); timer = window.setTimeout(() => { if (shown) load().catch(() => {}); }, PAUSE); };
  host.onChange(reload);

  /** @param {string[]} ids */
  const removeAll = async ids => {
    try { await host.api(`${base}remove`, { ids }); await load(); } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** @param {DropFile} file */
  const remove = async file => {
    if (await ask({ title: 'Delete this file?', text: `“${file.name}” is removed from Drop${together ? ' for everybody' : ''}. Copies on your devices stay.`, confirm: 'Delete' })) await removeAll([file.id]);
  };
  const clearAll = async () => {
    // Only what the owner sees now. Another device may be adding files meanwhile.
    const ids = state?.files.filter(file => file.mine !== false).map(file => file.id) || [];
    const every = ids.length === state?.files.length;
    if (await ask({ title: !every ? `Delete what you added? (${ids.length})` : ids.length === 1 ? 'Delete the file in Drop?' : `Delete all ${ids.length} files in Drop?`, text: `${together ? 'It is gone for everybody. ' : ''}Copies on your devices stay.`, confirm: every ? 'Delete all' : 'Delete' })) await removeAll(ids);
  };

  // --- Other addons ---

  /** Other tools need the file on this computer. @param {DropFile} file @returns {Promise<boolean>} whether it is there */
  const bring = async file => {
    if (!file.service) return true;
    try {
      const { job } = await host.api('fetch', { id: file.id });
      if (!job) return true;
      toast(`Getting “${file.name}” from ${file.service}…`);
      return await new Promise(resolve => {
        const stop = host.watchJob(job, now => {
          if (['queued', 'running'].includes(now.state)) return;
          stop();
          if (now.state === 'failed') toast(now.error, { problem: true });
          resolve(now.state === 'succeeded');
        });
      });
    } catch (error) { toast(explain(error), { problem: true }); return false; }
  };
  /** @param {DropFile} file */
  const save = async file => {
    if (!await bring(file)) return;
    try {
      const target = await host.chooseSharedFolder({ inside: INSIDE });
      if (!target) return;
      const { job } = await host.api('save', { files: [`${host.addon.id}:${nameOutside(file)}`], folder: target.folder.id });
      const stop = host.watchJob(job, now => {
        if (['queued', 'running'].includes(now.state)) return;
        stop();
        if (now.state === 'succeeded') toast(`Saved in “${now.result.folder} / ${now.result.inside}”.`); else if (now.state === 'failed') toast(now.error, { problem: true });
      });
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** What is known about a file now. A row stays, while its file may have moved to a service. @param {DropFile} file */
  const latest = file => state?.files.find(({ id }) => id === file.id) || file;
  /** Look at a picture, or play a video or sound. @param {DropFile} file */
  const open = async file => {
    const media = (state?.files || []).filter(item => SHOWN.includes(item.kind));
    const start = media.indexOf(latest(file));
    if (start < 0) { toast('This file is not in Drop any more.', { problem: true }); return; }
    const last = await host.openViewer({
      count: () => media.length,
      item: index => {
        const { id, name, kind } = media[index];
        return { name, ref: `${host.addon.id}:${nameOutside(media[index])}`, sources: [{ url: host.url(`${base}media/${id}`), kind }], download: host.url(`${base}download/${id}`) };
      },
    }, start);
    const row = rows.get(media[last].id)?.element;
    if (last !== start) row?.querySelector('button')?.focus();
  };
  /** @param {DropFile} file */
  const use = async file => { if (await bring(file)) await pass(file); };
  /** @param {DropFile} file */
  const pass = file => host.sendTo([{ ...file, id: nameOutside(file), thumb: '' }], !SHOWN.includes(file.kind) ? [] : [{ icon: 'folder-down', action: 'Save to a folder', description: 'Keep it in one of the folders of your Gallery.', run: () => { void save(file); } }]);

  // --- Dragging, anywhere on the page ---

  /** @param {boolean} over */
  const mark = over => zone.classList.toggle('over', over);
  /** @param {DragEvent} event */
  const dragOver = event => {
    if (!event.dataTransfer?.types.includes('Files')) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    mark(true);
  };
  /** @param {DragEvent} event */
  const dragLeave = event => { if (!event.relatedTarget) mark(false); };
  /** @param {DragEvent} event */
  const dropped = event => {
    mark(false);
    if (!event.dataTransfer?.files.length) return;
    event.preventDefault();
    const folders = new Set([...event.dataTransfer.items].map(item => item.webkitGetAsEntry?.()).filter(entry => entry?.isDirectory).map(entry => entry?.name));
    if (folders.size) toast('Folders cannot be sent. Put them into a ZIP file first.', { problem: true });
    add([...event.dataTransfer.files].filter(file => !folders.has(file.name)));
  };
  /** @param {BeforeUnloadEvent} event */
  const leaving = event => { if (sender.active()) event.preventDefault(); };
  addEventListener('beforeunload', leaving, { signal: host.signal });

  const element = h('div', { class: 'stack fill' }, zone, sending, h('section', { class: 'stack stack-tight fill', 'aria-label': 'Room' }, h('div', { class: 'row' }, usage, badge), meter, tight, elsewhere, problem), files);

  return {
    show: async () => {
      if (!shown) { document.addEventListener('dragover', dragOver); document.addEventListener('dragleave', dragLeave); document.addEventListener('drop', dropped); }
      shown = true;
      await load();
    },
    hide: () => {
      shown = false;
      document.removeEventListener('dragover', dragOver);
      document.removeEventListener('dragleave', dragLeave);
      document.removeEventListener('drop', dropped);
    },
    element, load,
    /** Whether files are on their way. */
    busy: () => sender.active(),
  };
}
