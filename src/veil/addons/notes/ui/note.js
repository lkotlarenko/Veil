/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One note: reading, ticking off, and writing. What is written is saved by itself.

import { createPictures, picturesOf, withoutPictures, written } from './pictures.js';
import { continueList, insert, prefix, wrap } from './writing.js';

/** @typedef {{ id: number, title: string, body: string, folder: string, tags: string[], pinned: boolean, created: number, changed: number, version: number, pictures?: import('./pictures.js').Picture[] }} Note */

const PAUSE = 700;
const AGAIN = 5000;
const PARTS = /** @type {const} */ (['title', 'body', 'folder', 'tags']);
/** @returns {Note} */
const fresh = () => ({ id: 0, title: '', body: '', folder: '', tags: [], pinned: false, created: 0, changed: 0, version: 0 });

/**
 * @param {import('../../../web/static/shell/host.js').Host} host @param {HTMLElement} place
 * @param {() => string[]} folders the names of all folders
 */
export function createNote(host, place, folders) {
  const { h, fill, button } = host;
  const pictures = createPictures(host);
  let note = fresh(); // As Veil has it.
  let draft = fresh(); // As it is on the page.
  let active = false;
  let writing = false;
  /** @type {Promise<boolean> | null} */
  let saving = null;
  /** @type {number | undefined} */
  let timer;

  const dirty = () => PARTS.some(name => JSON.stringify(note[name]) !== JSON.stringify(draft[name])) && (note.id > 0 || !!(draft.title.trim() || draft.body.trim()));
  const status = h('p', { class: 'soft small', role: 'status' });
  const heading = h('h1', { tabIndex: -1, class: 'any-name' });
  const text = h('div', { class: 'card fill notes-page' });
  const title = host.textField({ label: 'Title', maxLength: 200, autocapitalize: 'sentences', spellcheck: true, on: { input: () => { draft.title = title.input.value; changed(); } } });
  const body = host.textField({ label: 'Text', multiline: true, rows: 14, maxLength: 400_000, autocapitalize: 'sentences', spellcheck: true, on: {
    input: () => { draft.body = body.input.value; changed(); },
    keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && !event.isComposing && !event.shiftKey && continueList(area)) event.preventDefault(); },
  } });
  const area = /** @type {HTMLTextAreaElement} */ (/** @type {unknown} */ (body.input));
  area.classList.add('notes-area');
  const folder = host.textField({ label: 'Folder', maxLength: 60, autocapitalize: 'sentences', on: { input: () => { draft.folder = folder.input.value.trim(); changed(); } } });
  const known = button({ label: 'Choose a folder', icon: 'folder-open', onClick: async () => {
    const chosen = await host.choose('Folder', [{ value: '', label: 'No folder' }, ...folders().map(name => ({ value: name, label: name }))], draft.folder);
    if (chosen !== undefined) { folder.input.value = chosen; draft.folder = chosen; changed(); }
  } });
  const tags = host.tagInput({ label: 'Tags', placeholder: 'Add a tag', spaces: true, onChange: next => { draft.tags = next.map(tag => tag.toLowerCase().slice(0, 40)).slice(0, 20); changed(); } });
  /** Put pictures where the cursor is. @param {File[]} files */
  const attach = async files => {
    host.toast(files.length === 1 ? 'Adding the picture…' : `Adding ${files.length} pictures…`);
    await pictures.send(files, { sent: picture => insert(area, written(picture)) });
    host.focusElement(area);
  };
  pictures.take(area, files => { void attach(files); });
  /** @param {string} label @param {string} icon @param {() => void} run */
  const sign = (label, icon, run) => button({ label, icon, iconOnly: true, onClick: () => { run(); host.focusElement(area); } });
  const tools = h('div', { class: 'row', role: 'group', 'aria-label': 'Signs' },
    sign('Heading', 'heading-2', () => prefix(area, '## ')), button({ label: 'Bold', onClick: () => { wrap(area, '**'); host.focusElement(area); } }), sign('List', 'list', () => prefix(area, '- ')),
    sign('List to tick off', 'list-checks', () => prefix(area, '- [ ] ')), sign('Code', 'code', () => wrap(area, '`')), pictures.picker('Picture', files => { void attach(files); }));
  const form = h('div', { class: 'card stack fill' }, title.element, tools, body.element, h('div', { class: 'row notes-folder' }, h('div', { class: 'grow' }, folder.element), known), h('div', { class: 'field' }, h('span', { class: 'label' }, 'Tags'), tags.element));

  const name = () => draft.title.trim() || host.plainText(draft.body).trim().split('\n')[0].slice(0, 60) || 'New note';
  const edit = button({ label: 'Edit', icon: 'pencil', kind: 'primary', first: true, onClick: () => { writing = !writing; draw(); host.focusElement(writing ? area : edit); } });
  const pin = button({ label: 'Pin', icon: 'pin', iconOnly: true, pressed: false, onClick: () => host.attempt(async () => {
    if (!(await save()) || !note.id) return;
    take((await host.api('save', { id: note.id, version: note.version, pinned: !note.pinned })).note);
  }) });
  const actions = h('div', { class: 'row' }, edit, pin,
    button({ label: 'Copy', icon: 'copy', iconOnly: true, onClick: () => { void host.copyText(draft.body); } }),
    button({ label: 'Save as a file', icon: 'download', iconOnly: true, onClick: async () => {
      const kind = await host.choose('Save as a file', [{ value: 'md', label: 'Markdown', note: 'With all signs, for other programs for notes' }, { value: 'txt', label: 'Plain text', note: 'Without signs' }]);
      const full = draft.title.trim() ? `# ${draft.title.trim()}\n\n${draft.body}` : draft.body;
      // The pictures lie in Veil, so another program could not find them.
      if (kind) host.saveFile(`${name()}.${kind}`, kind === 'md' ? withoutPictures(full) : host.plainText(full));
      if (kind && picturesOf(full).length) host.toast('The file has the text only. Open a picture to download it.');
    } }),
    host.canSend(['text']) && button({ label: 'Use in another tool', icon: 'wrench', iconOnly: true, onClick: async () => {
      if ((await save()) && note.id) await host.sendTo([{ id: note.id, name: `${name()}.md`, kind: 'text', size: new Blob([note.body]).size, thumb: '' }]);
    } }),
    button({ label: 'Delete', icon: 'trash', iconOnly: true, kind: 'danger', onClick: async () => {
      if (!(await host.ask({ title: `Delete “${name()}”?`, text: 'This cannot be undone.', confirm: 'Delete' }))) return;
      clearTimeout(timer);
      if (saving) await saving;
      const { id } = note;
      active = false; // The news about it are not news here.
      if (await host.attempt(async () => { if (id) await host.api('remove', { ids: [id] }); })) host.go(''); else active = true;
    } }));
  fill(place, h('div', {}, button({ label: 'All notes', icon: 'arrow-left', kind: 'quiet', onClick: () => host.go('') })), heading, actions, status, form, text);

  const draw = () => {
    fill(heading, name());
    fill(edit, host.icon(writing ? 'check' : 'pencil'), writing ? 'Done' : 'Edit');
    pin.setAttribute('aria-pressed', String(note.pinned));
    form.hidden = !writing;
    text.hidden = writing;
    if (!writing) {
      const line = document.activeElement instanceof HTMLElement && text.contains(document.activeElement) ? document.activeElement.dataset.line : undefined;
      const about = [draft.folder, ...draft.tags.map(tag => `#${tag}`)].filter(Boolean).join(' · ');
      fill(text, about && h('p', { class: 'soft small' }, about), draft.body.trim() ? host.markdown(draft.body, { copy: code => { void host.copyText(code); }, picture: (id, title) => pictures.preview(id, title, () => picturesOf(draft.body)), check: (at, done) => { draft.body = host.setCheck(draft.body, at, done); changed(0); draw(); } }) : h('p', { class: 'soft' }, 'This note is empty.'));
      if (line) /** @type {HTMLElement | null} */ (text.querySelector(`[data-line="${line}"]`))?.focus();
    }
  };
  /** Show what Veil has. The cursor stays where it was. @param {Note} next */
  const take = next => {
    pictures.learn(next.pictures || []);
    note = next;
    draft = { ...next, tags: [...next.tags] };
    title.input.value = draft.title;
    if (area.value !== draft.body) {
      const [from, to] = [area.selectionStart, area.selectionEnd];
      area.value = draft.body;
      if (document.activeElement === area) area.setSelectionRange(from, to);
    }
    if (folder.input.value.trim() !== draft.folder) folder.input.value = draft.folder;
    tags.set(draft.tags, true);
    draw();
  };
  /** @param {number} [pause] */
  const changed = (pause = PAUSE) => {
    fill(heading, name());
    fill(status, dirty() ? 'Not saved yet' : '');
    clearTimeout(timer);
    timer = setTimeout(() => { void save(); }, pause);
  };

  /** Save what is new. @returns {Promise<boolean>} whether everything is saved */
  const save = async () => {
    clearTimeout(timer);
    while (saving) await saving;
    if (!dirty()) return true;
    saving = send();
    const done = await saving;
    saving = null;
    return done ? save() : false;
  };
  const send = async () => {
    const sent = Object.fromEntries(PARTS.map(part => [part, draft[part]]));
    try {
      const saved = (await host.api('save', note.id ? { id: note.id, version: note.version, ...sent } : sent)).note;
      const made = !note.id;
      // Veil may have changed something, such as spaces at the end of a title. What was written meanwhile stays.
      for (const part of PARTS) if (JSON.stringify(draft[part]) === JSON.stringify(sent[part])) Object.assign(draft, { [part]: saved[part] });
      note = saved;
      if (made && active) history.replaceState(null, '', `#/notes/note/${note.id}`);
      fill(status, 'Saved');
      return true;
    } catch (error) {
      const code = /** @type {{ code?: string }} */ (error).code;
      if (code === 'changed') return conflict();
      if (code === 'gone') { note = fresh(); fill(status, 'This note was deleted on another device. Your text becomes a new note.'); return true; }
      fill(status, `Not saved: ${host.explain(error)}`);
      if (active) timer = setTimeout(() => { void save(); }, AGAIN);
      return false;
    }
  };
  const conflict = async () => {
    const other = (await host.api(`note?id=${note.id}`)).note;
    const choice = await host.choose('This note was changed on another device', [
      { value: 'both', label: 'Keep both', note: 'Your text becomes a note of its own' }, { value: 'mine', label: 'Keep the text of this device' }, { value: 'other', label: 'Keep the text of the other device' }]);
    if (choice === 'mine') { note = other; return true; }
    if (choice === 'other') { take(other); return true; }
    note = fresh(); // Without an answer, nothing is lost either.
    if (!draft.title.endsWith('(copy)')) draft.title = `${name()} (copy)`;
    title.input.value = draft.title;
    return true;
  };

  host.onChange(async () => {
    if (!active || !note.id || saving || dirty()) return;
    const { id, version } = note;
    try {
      const next = (await host.api(`note?id=${id}`)).note;
      if (active && note.id === id && next.version > version && !saving && !dirty()) take(next);
    } catch (error) { if (/** @type {{ code?: string }} */ (error).code === 'gone' && active && note.id === id && !saving && !dirty()) { active = false; host.toast('This note was deleted on another device.'); host.go(''); } }
  });
  addEventListener('beforeunload', event => { if (active && dirty()) event.preventDefault(); });

  return {
    /** @param {number | null} id */
    open: async id => {
      if (active && id === note.id) return;
      fill(status);
      try { take(id ? (await host.api(`note?id=${id}`)).note : fresh()); } catch (error) { host.toast(host.explain(error), { problem: true }); host.go(''); return; }
      active = true;
      writing = !id;
      draw();
      if (writing) host.focusElement(title.input);
    },
    leave: async () => {
      if (!active) return;
      await save();
      active = false;
    },
  };
}
