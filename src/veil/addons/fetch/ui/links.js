/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Paste links, see what is behind them, choose, and put them on the list.

import { many, number, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ url: string, name: string, size: number, page: boolean, error: string, checksum: string }} Link
 * @typedef {{ link: Link, chosen: boolean, name: string, checksum: string, element: HTMLElement, box: HTMLInputElement, draw: () => void }} Row
 * @typedef {{ kind: 'folder' | 'keeper' | 'here', id: string, name: string }} Place
 */

const FILTER_FROM = 6; // A shorter list needs no filter.
const MAX_TEXT = 2_000_000; // The same as in links.py.
const LAST = 'veil.fetch-place';
const ARCHIVE = /\.(zip|tar|tgz|tbz2?|txz|tar\.(gz|bz2|xz))$/i;
/** @type {Place} */
const HERE = { kind: 'here', id: '', name: t('In Fetch') };

/** Read a text file as the server would. @param {File} file */
async function readText(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const wide = { 'fffe': 'utf-16le', 'feff': 'utf-16be' }[[...bytes.slice(0, 2)].map(byte => byte.toString(16).padStart(2, '0')).join('')];
  return new TextDecoder(wide || 'utf-8').decode(bytes);
}

/** @param {string} url */
const hostOf = url => { try { return new URL(url).host; } catch { return url; } };

/** @param {import('../../../web/static/shell/host.js').Host} host @param {() => void} added */
export function createLinks(host, added) {
  const { h, fill, button, icon, textField, switchField, toast, explain, sizeText, choose, askText, attempt, jobCard, jobProblem } = host;
  const element = h('div', { class: 'stack fill' });
  let text = '';
  /** @type {Place} */
  let place = HERE;

  // --- Paste ---

  /** @param {boolean} [focus] */
  function drawForm(focus = true) {
    const field = textField({ label: t('Links'), multiline: true, rows: 3, value: text, maxLength: MAX_TEXT, inputMode: 'url', first: true, placeholder: 'https://', help: t('One or many. Any text will do, Fetch finds the links in it.') });
    const go = button({ label: t('Look up links'), icon: 'search', kind: 'primary', type: 'submit' });
    const file = button({ label: t('Open a text file'), icon: 'file-text', onClick: async () => {
      const chosen = await host.pickOne(['text'], t('Fetch looks for links in it.'));
      if (!chosen) return;
      if ('ref' in chosen) { await look({ file: chosen.ref }); return; }
      if (chosen.size > MAX_TEXT * 2) { toast(t('This file is too large. Use one with fewer links.'), { problem: true }); return; }
      await attempt(async () => { text = await readText(chosen); await look({ text }); });
    } });
    /** @param {Record<string, unknown>} data */
    const look = async data => {
      go.disabled = true;
      try { follow((await host.api('look', data)).job); } catch (error) { toast(explain(error), { problem: true }); } finally { go.disabled = false; }
    };
    fill(element, h('form', { class: 'card stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); text = field.input.value; void look({ text }); } } },
      h('h2', {}, t('Add links')), field.element, h('div', { class: 'row' }, go, file)));
    if (focus) host.focusElement(field.input);
  }

  /** @param {Job} job */
  function follow(job) {
    const card = jobCard(job, now => {
      if (now.state !== 'succeeded') return jobProblem(now, { label: t('Back'), run: () => { drawForm(); } });
      void review(now.result.links);
      return [h('p', { class: 'soft' }, t('One moment…'))];
    });
    fill(element, card.element);
    host.focusElement(/** @type {HTMLElement} */ (card.element.querySelector('button')));
  }

  // --- Choose ---

  /** @param {Link[]} links */
  async function review(links) {
    /** @type {Place[]} */
    let places = [HERE];
    const loadPlaces = async () => {
      const reply = await host.api('places');
      places = [...reply.folders.map((/** @type {{ id: string, name: string }} */ item) => ({ kind: 'folder', ...item })), ...reply.keepers.filter((/** @type {{ kinds?: string[] }} */ { kinds }) => !kinds || links.every(({ name }) => kinds.includes(host.kindOf(name)))).map((/** @type {{ id: string, name: string }} */ { id, name }) => ({ kind: 'keeper', id, name })), HERE];
    };
    await attempt(loadPlaces);
    const last = host.memory.getItem(LAST);
    place = places.find(item => `${item.kind}:${item.name}` === last) || places[0];

    let filter = '';
    const head = h('h2', { tabIndex: -1 });
    const plain = h('p', { class: 'row small' }, icon('info'), h('span', { class: 'grow' }, t('Some of these links begin with http://. Others in between could see or change such files. If the website shows a checksum, add it.')));
    const list = h('ul', { class: 'list fetch-links' });
    const none = h('p', { class: 'soft', role: 'status' });
    const rows = links.map(link => createRow(link, () => { count(); }));
    const shown = () => rows.filter(row => !filter || `${row.name} ${hostOf(row.link.url)}`.toLowerCase().includes(filter));

    const title = textField({ label: t('Name of this group'), value: '', maxLength: 100, placeholder: t('For example: Holiday pictures'), autocapitalize: 'sentences' });
    const unpack = switchField({ label: t('Unpack archives'), help: t('ZIP and TAR files are also unpacked into a folder next to them.'), checked: false });
    const where = h('div', { class: 'row fetch-place' });
    const drawPlace = () => {
      fill(where, icon({ folder: 'folder', keeper: 'inbox', here: 'folder-down' }[place.kind]), h('span', { class: 'grow' }, h('strong', { class: 'any-name' }, place.name), h('span', { class: 'soft small block' }, { folder: t('Veil never replaces a file there.'), keeper: t('As soon as a file is complete.'), here: t('You can save it on any device from there.') }[place.kind])),
        button({ label: t('Change'), about: t('Where the files go'), icon: 'folder', onClick: async () => { await changePlace(); drawPlace(); count(); where.querySelector('button')?.focus(); } }));
    };
    const changePlace = async () => {
      const add = host.isOwner ? [{ value: 'add', label: t('Add a folder…'), icon: 'plus' }] : [];
      const next = await choose(t('Where should the files go?'), [...places.map((item, index) => ({ value: String(index), label: item.name, icon: { folder: 'folder', keeper: 'inbox', here: 'folder-down' }[item.kind] })), ...add], String(places.indexOf(place)));
      if (next === undefined) return;
      if (next === 'add') {
        const known = new Set(places.map(item => item.id));
        if (!await host.addFolder('folders')) return;
        await attempt(loadPlaces);
        place = places.find(item => item.kind === 'folder' && !known.has(item.id)) || place;
      } else place = places[Number(next)];
      host.memory.setItem(LAST, `${place.kind}:${place.name}`);
    };

    const download = button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => { void add(true); } });
    const later = button({ label: t('Only add to the list'), onClick: () => { void add(false); } });
    /** @param {boolean} start */
    const add = async start => {
      const chosen = rows.filter(row => row.chosen);
      download.disabled = later.disabled = true;
      try {
        await host.api('add', {
          links: chosen.map(({ link, name, checksum }) => ({ url: link.url, name, size: link.size, checksum })), name: title.input.value, start,
          folder: place.kind === 'folder' ? place.id : '', keeper: place.kind === 'keeper' ? place.id : '', unpack: !unpack.element.hidden && unpack.input.checked,
        });
        text = '';
        drawForm(false);
        added();
      } catch (error) { toast(explain(error), { problem: true }); count(); }
    };

    const count = () => {
      const chosen = rows.filter(row => row.chosen);
      const known = chosen.filter(row => row.link.size >= 0).reduce((sum, row) => sum + row.link.size, 0);
      fill(head, chosen.length ? `${many(rows.length, '{0} of {n} file chosen', '{0} of {n} files chosen', number(chosen.length))}${known ? `, ${chosen.some(row => row.link.size < 0) ? t`at least ${sizeText(known)}` : sizeText(known)}` : ''}` : t('Choose what to download'));
      download.disabled = later.disabled = !chosen.length;
      plain.hidden = !chosen.some(row => row.link.url.toLowerCase().startsWith('http:'));
      unpack.element.hidden = place.kind !== 'folder' || !chosen.some(row => ARCHIVE.test(row.name));
      title.element.hidden = chosen.length < 2;
      const visible = shown().length;
      fill(none, visible ? '' : t('No link fits this filter.'));
    };
    const drawList = () => { const now = shown(); fill(list, now.map(row => row.element)); count(); };
    const field = h('input', { class: 'input', type: 'search', placeholder: t('Filter by name or website'), 'aria-label': t('Filter by name or website'), autocomplete: 'off', on: { input: () => { filter = field.value.trim().toLowerCase(); drawList(); } } });
    /** @param {boolean} chosen */
    const mark = chosen => { for (const row of shown()) if (!row.link.error) { row.chosen = chosen; row.draw(); } count(); };

    fill(element, h('section', { class: 'card stack fill' }, head,
      rows.length >= FILTER_FROM && h('div', { class: 'search fill' }, icon('search'), field),
      rows.length > 1 && h('div', { class: 'row' }, button({ label: t('Choose all'), onClick: () => mark(true) }), button({ label: t('Choose none'), onClick: () => mark(false) })),
      list, none, plain, title.element, h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('Where the files go')), where), unpack.element,
      h('div', { class: 'row' }, download, later, button({ label: t('Back'), kind: 'quiet', onClick: () => { drawForm(); } }))));
    drawPlace();
    drawList();
    host.focusElement(download.disabled ? head : download);
  }

  /** @param {Link} link @param {() => void} changed @returns {Row} */
  function createRow(link, changed) {
    const name = h('span', { class: 'any-name' });
    const note = h('span', { class: 'soft small any-name' });
    /** @type {Row} */
    const row = { link, name: link.name, checksum: link.checksum, chosen: !link.error && !link.page, element: h('li', { class: link.page ? 'with-tools' : '' }), box: h('input', { type: 'checkbox', on: { change: () => { row.chosen = row.box.checked; changed(); } } }), draw: () => {
      fill(name, row.name);
      row.box.checked = row.chosen;
      row.box.disabled = !!link.error;
      row.box.setAttribute('aria-label', row.name);
      note.classList.toggle('problem', !!link.error);
      fill(note, link.error || [link.page ? t('A web page, not a file') : link.size >= 0 ? sizeText(link.size) : t('Unknown size'), hostOf(link.url), row.checksum && t('With checksum')].filter(Boolean).join(' · '));
    } };
    const tools = link.page ? host.linkTools() : [];
    const more = !link.error && button({ label: t('More'), about: link.name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: async () => {
      const next = await choose(row.name, [{ value: 'name', label: t('Rename'), icon: 'pencil' }, { value: 'sum', label: row.checksum ? t('Change the checksum') : t('Add a checksum'), icon: 'shield-check', note: t('If the website shows one, Fetch makes sure that the file is right.') }]);
      if (next === 'name') await askText({ title: t('Rename'), label: t('Name of the file'), value: row.name, confirm: t('Rename'), maxLength: 200 }, async value => { if (!value.trim()) throw new Error(t('Give the file a name.')); row.name = value.trim(); });
      if (next === 'sum') await askSum(host, row.checksum, async value => { row.checksum = value; });
      row.draw();
      changed();
    } });
    fill(row.element, h('label', { class: 'row grow fetch-choice' }, row.box, h('span', { class: 'grow stack stack-none' }, name, note)),
      tools.map(tool => button({ label: tool.action, icon: tool.icon, onClick: () => { host.openLink(tool.id, link.url); } })), more);
    row.draw();
    return row;
  }

  drawForm(false);
  return {
    element, look: (/** @type {string} */ ref) => { void attempt(async () => { follow((await host.api('look', { file: ref })).job); }); },
    /** Go on after the page was loaded again. */
    resume: () => { const job = host.runningJob('look'); if (job && !element.querySelector(`[aria-label="${CSS.escape(job.title)}"]`)) follow(job); },
  };
}

/** @param {import('../../../web/static/shell/host.js').Host} host @param {string} value @param {(value: string) => Promise<unknown>} save */
export function askSum(host, value, save) {
  return host.askText({ title: t('Checksum'), label: t('SHA-256 or MD5'), value, confirm: t('Use it'), maxLength: 200, help: t('A long row of digits and letters from a to f. Copy it from the website that offers the file.') }, async text => {
    const sum = text.trim().toLowerCase();
    if (!/^([0-9a-f]{64}|[0-9a-f]{32})$/.test(sum)) throw new Error(t('This is not a SHA-256 or MD5 checksum. They have 64 or 32 characters: digits, and letters from a to f.'));
    await save(sum);
  });
}
