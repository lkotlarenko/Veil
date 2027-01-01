/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One note: reading, ticking off, and writing. What is written is saved by itself.

import { bare, t } from '../../kit/i18n.js';
import { createPictures, picturesOf, withoutFiles, written } from './pictures.js';
import { createSounds, heardAs, soundsOf } from './sounds.js';
import { continueList, insert, insertBelow, insertHere, prefix, takeAway, wrap } from './writing.js';

/** @typedef {{ id: number, title: string, body: string, folder: string, tags: string[], pinned: boolean, created: number, changed: number, version: number, pictures?: import('./pictures.js').Picture[], sounds?: import('./sounds.js').Sound[] }} Note */

const PAUSE = 700;
const AGAIN = 5000;
const LONGEST = 400_000; // Characters of a note.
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
  const sounds = createSounds(host, { put: (sound, words) => putText(sound, words) });
  let note = fresh(); // As Veil has it.
  let draft = fresh(); // As it is on the page.
  let active = false;
  let writing = false;
  const visit = { current: 0 }; // Grows with every note that is opened.
  /** @type {Promise<boolean> | null} */
  let saving = null;
  /** @type {number | undefined} */
  let timer;

  const dirty = () => PARTS.some(name => JSON.stringify(note[name]) !== JSON.stringify(draft[name])) && (note.id > 0 || !!(draft.title.trim() || draft.body.trim()));
  const status = h('p', { class: 'soft small', role: 'status' });
  const heading = h('h1', { tabIndex: -1, class: 'any-name' });
  const text = h('div', { class: 'card fill notes-page' });
  const title = host.textField({ label: t('Title'), maxLength: 200, autocapitalize: 'sentences', spellcheck: true, on: { input: () => { draft.title = title.input.value; changed(); } } });
  const body = host.textField({ label: t('Text'), multiline: true, rows: 14, maxLength: LONGEST, autocapitalize: 'sentences', spellcheck: true, on: {
    input: () => { draft.body = body.input.value; changed(); },
    keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && !event.isComposing && !event.shiftKey && continueList(area)) event.preventDefault(); },
  } });
  const area = /** @type {HTMLTextAreaElement} */ (/** @type {unknown} */ (body.input));
  area.classList.add('notes-area');
  const folder = host.textField({ label: t('Folder'), maxLength: 60, autocapitalize: 'sentences', on: { input: () => { draft.folder = folder.input.value.trim(); changed(); } } });
  const known = button({ label: t('Choose a folder'), icon: 'folder-open', onClick: async () => {
    const chosen = await host.choose(t('Folder'), [{ value: '', label: t('No folder') }, ...folders().map(name => ({ value: name, label: name }))], draft.folder);
    if (chosen !== undefined) { folder.input.value = chosen; draft.folder = chosen; changed(); }
  } });
  const tags = host.tagInput({ label: t('Tags'), placeholder: t('Add a tag'), spaces: true, onChange: next => { draft.tags = next.map(tag => tag.toLowerCase().slice(0, 40)).slice(0, 20); changed(); } });
  /** Put pictures where the cursor is. @param {File[]} files */
  const attach = async files => {
    host.toast(files.length === 1 ? t('Adding the picture…') : t`Adding ${files.length} pictures…`);
    await pictures.send(files, { sent: picture => insert(area, written(picture)) });
    host.focusElement(area);
  };
  /** Put sounds where the cursor is. If the note was closed meanwhile, they get one of their own. @param {File[]} files */
  const attachSounds = async files => {
    const { current } = visit;
    await sounds.send(files, { sent: async sound => {
      if (active && visit.current === current) { if (!writing) { writing = true; draw(); } insert(area, heardAs(sound)); return; }
      if (await host.attempt(() => host.api('save', { body: heardAs(sound) }))) host.toast(t`“${sound.name}” is in a new note.`);
    } });
    if (active && visit.current === current) host.focusElement(area);
  };
  pictures.take(area, files => { void attach(files); }, files => { void attachSounds(files); });
  /** Write a day where the cursor is, in the way that a calendar understands. */
  const addDay = async () => {
    const now = new Date();
    const today = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(part => String(part).padStart(2, '0')).join('-');
    const day = await host.askDay({ title: t('Which day?'), value: today, today });
    if (day) insertHere(area, day);
    host.focusElement(area);
  };
  /** @param {string} label @param {string} icon @param {() => void} run */
  const sign = (label, icon, run) => button({ label, icon, iconOnly: true, onClick: () => { run(); host.focusElement(area); } });
  const tools = h('div', { class: 'row', role: 'group', 'aria-label': t('Signs') },
    sign(t('Heading'), 'heading-2', () => prefix(area, '## ')), button({ label: t('Bold'), onClick: () => { wrap(area, '**'); host.focusElement(area); } }), sign(t('List'), 'list', () => prefix(area, '- ')),
    sign(t('Checklist'), 'list-checks', () => prefix(area, '- [ ] ')), button({ label: t('Day'), icon: 'calendar', iconOnly: true, onClick: () => { void addDay(); } }), sign(t('Code'), 'code', () => wrap(area, '`')), pictures.picker(t('Picture'), files => { void attach(files); }), sounds.picker(files => { void attachSounds(files); }));
  const heard = h('section', { class: 'stack fill', hidden: true });
  const form = h('div', { class: 'card stack fill' }, title.element, tools, sounds.progress, body.element, heard, h('div', { class: 'row notes-folder' }, h('div', { class: 'grow' }, folder.element), known), h('div', { class: 'field' }, h('span', { class: 'label' }, t('Tags')), tags.element));

  /** What was just written into the note, with a way back. */
  const news = h('div', { class: 'card row row-apart notes-news', role: 'status', hidden: true });
  const forget = () => { news.hidden = true; fill(news); };

  const name = () => draft.title.trim() || host.plainText(draft.body).trim().split('\n')[0].slice(0, 60) || t('New note');
  const edit = button({ label: t('Edit'), icon: 'pencil', kind: 'primary', first: true, onClick: () => { writing = !writing; draw(); host.focusElement(writing ? area : edit); } });
  const pin = button({ label: t('Pin'), icon: 'pin', iconOnly: true, pressed: false, onClick: () => host.attempt(async () => {
    if (!(await save()) || !note.id) return;
    take((await host.api('save', { id: note.id, version: note.version, pinned: !note.pinned })).note);
  }) });
  const actions = h('div', { class: 'row' }, edit, pin,
    button({ label: t('Copy'), icon: 'copy', iconOnly: true, onClick: () => { void host.copyText(draft.body); } }),
    button({ label: t('Save as a file'), icon: 'download', iconOnly: true, onClick: async () => {
      const kind = await host.choose(t('Save as a file'), [{ value: 'md', label: 'Markdown', note: t('With all signs, for other programs for notes') }, { value: 'txt', label: t('Plain text'), note: t('Without formatting') }]);
      const full = draft.title.trim() ? `# ${draft.title.trim()}\n\n${draft.body}` : draft.body;
      // The pictures lie in Veil, so another program could not find them.
      if (kind) host.saveFile(`${name()}.${kind}`, kind === 'md' ? withoutFiles(full) : host.plainText(full));
      if (kind && (picturesOf(full).length || soundsOf(full).length)) host.toast(t('The file has the text only. Pictures and sounds have a download of their own.'));
    } }),
    host.canSend(['text']) && button({ label: t('Use in another tool'), icon: 'wrench', iconOnly: true, onClick: async () => {
      if ((await save()) && note.id) await host.sendTo([{ id: note.id, name: `${name()}.md`, kind: 'text', size: new Blob([note.body]).size, thumb: '' }]);
    } }),
    host.canShare && button({ label: t('Share with someone'), icon: 'share-2', iconOnly: true, onClick: async () => { if ((await save()) && note.id) await host.share('note', note.id, name()); } }),
    button({ label: t('Delete'), icon: 'trash', iconOnly: true, kind: 'danger', onClick: async () => {
      if (!(await host.ask({ title: t`Delete “${name()}”?`, text: t('This cannot be undone.'), confirm: t('Delete') }))) return;
      clearTimeout(timer);
      if (saving) await saving;
      const { id } = note;
      active = false; // The news about it are not news here.
      if (await host.attempt(async () => { if (id) await host.api('remove', { ids: [id] }); })) host.go(''); else active = true;
    } }));
  fill(place, h('div', {}, button({ label: t('All notes'), icon: 'arrow-left', kind: 'quiet', onClick: () => host.go('') })), heading, actions, status, news, form, text);

  /** Put what was said below its sound. @param {import('./sounds.js').Sound} sound @param {string} words */
  const putText = (sound, words) => {
    if (!active || !soundsOf(draft.body).includes(sound.id)) return;
    if (!words.trim()) { host.toast(t('Veil heard no speech in this sound.')); return; }
    if (draft.body.length + words.length + 4 > LONGEST) { host.toast(t('This note would get too long. Use “More” next to the sound to copy the text or to save it.'), { problem: true }); return; }
    const piece = insertBelow(area, `](sound:${sound.id})`, words);
    draft.body = area.value;
    changed(0);
    draw();
    const undo = button({ label: t('Undo'), icon: 'undo-2', onClick: () => {
      if (!takeAway(area, piece)) { host.toast(t('The text was changed since then. You can delete it by hand.')); return; }
      draft.body = area.value;
      changed(0);
      draw();
      forget();
      host.focusElement(writing ? area : edit);
    } });
    fill(news, h('span', { class: 'grow' }, t`The text of “${sound.name}” is in your note.`), h('div', { class: 'row' }, undo,
      button({ label: t('Clean up the text'), icon: 'wand-sparkles', onClick: () => { void sounds.clean(sound); } }), button({ label: t('Close'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { forget(); host.focusElement(edit); } })));
    news.hidden = false;
  };

  /** The sounds of the note, while it is written. */
  const drawSounds = () => {
    const there = soundsOf(draft.body).flatMap(id => sounds.known(id) || []);
    sounds.only(there.map(sound => sound.id));
    heard.hidden = !writing || !there.length;
    if (!writing) return;
    const now = there.map(sound => sounds.view(sound.id, sound.name));
    if (now.length === heard.childElementCount - 1 && now.every((element, at) => heard.children[at + 1] === element)) return;
    fill(heard, there.length > 0 && h('h2', {}, there.length === 1 ? t('Sound in this note') : t('Sounds in this note')), now);
  };
  const draw = () => {
    fill(heading, name());
    fill(edit, host.icon(writing ? 'check' : 'pencil'), writing ? t('Done') : t('Edit'));
    pin.setAttribute('aria-pressed', String(note.pinned));
    drawSounds();
    form.hidden = !writing;
    text.hidden = writing;
    if (!writing) {
      // Sounds stay as they are, so what had the focus there gets it back.
      const inside = document.activeElement instanceof HTMLElement && text.contains(document.activeElement) && document.activeElement.closest('.notes-sound') ? document.activeElement : null;
      /** The page has one player for each sound, however often the note names it. @type {Set<string>} */
      const shown = new Set();
      const line = document.activeElement instanceof HTMLElement && text.contains(document.activeElement) ? document.activeElement.dataset.line : undefined;
      const about = [draft.folder, ...draft.tags.map(tag => `#${tag}`)].filter(Boolean).join(' · ');
      fill(text, about && h('p', { class: 'soft small' }, about), draft.body.trim() ? host.markdown(draft.body, { copy: code => { void host.copyText(code); }, picture: (id, title) => pictures.preview(id, title, () => picturesOf(draft.body)), sound: (id, title) => (shown.has(id) ? title : shown.add(id) && sounds.view(id, title)), check: (at, done) => { draft.body = host.setCheck(draft.body, at, done); changed(0); draw(); } }) : h('p', { class: 'soft' }, t('This note is empty.')));
      if (inside) inside.focus({ preventScroll: true });
      if (line) /** @type {HTMLElement | null} */ (text.querySelector(`[data-line="${line}"]`))?.focus();
    }
  };
  /** Show what Veil has. The cursor stays where it was. @param {Note} next */
  const take = next => {
    pictures.learn(next.pictures || []);
    sounds.learn(next.sounds || []);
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
    fill(status, dirty() ? t('Not saved yet') : '');
    drawSounds();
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
      fill(status, t('Saved'));
      return true;
    } catch (error) {
      const code = /** @type {{ code?: string }} */ (error).code;
      if (code === 'changed') return conflict();
      if (code === 'gone') { note = fresh(); fill(status, t('This note was deleted on another device. Your text becomes a new note.')); return true; }
      fill(status, t`Not saved: ${host.explain(error)}`);
      if (active) timer = setTimeout(() => { void save(); }, AGAIN);
      return false;
    }
  };
  const conflict = async () => {
    const other = (await host.api(`note?id=${note.id}`)).note;
    const choice = await host.choose(t('This note was changed on another device'), [
      { value: 'both', label: t('Keep both'), note: t('Your text becomes a note of its own') }, { value: 'mine', label: t('Keep the text of this device') }, { value: 'other', label: t('Keep the text of the other device') }]);
    if (choice === 'mine') { note = other; return true; }
    if (choice === 'other') { take(other); return true; }
    note = fresh(); // Without an answer, nothing is lost either.
    if (!draft.title.endsWith('(copy)')) draft.title = bare(t`${name()} (copy)`);
    title.input.value = draft.title;
    return true;
  };

  host.onChange(async () => {
    if (!active || !note.id || saving || dirty()) return;
    const { id, version } = note;
    try {
      const next = (await host.api(`note?id=${id}`)).note;
      if (active && note.id === id && next.version > version && !saving && !dirty()) take(next);
    } catch (error) { if (/** @type {{ code?: string }} */ (error).code === 'gone' && active && note.id === id && !saving && !dirty()) { active = false; host.toast(t('This note was deleted on another device.')); host.go(''); } }
  });
  addEventListener('beforeunload', event => { if (active && dirty()) event.preventDefault(); }, { signal: host.signal });

  return {
    /** Whether a note is open that is not saved. */
    writing: () => active,
    /** @param {number | null} id */
    open: async id => {
      if (active && id === note.id) return;
      fill(status);
      forget();
      visit.current += 1;
      try { take(id ? (await host.api(`note?id=${id}`)).note : fresh()); } catch (error) { host.toast(host.explain(error), { problem: true }); host.go(''); return; }
      active = true;
      writing = !id;
      draw();
      if (writing) host.focusElement(title.input);
    },
    leave: async () => {
      if (!active) return;
      sounds.quiet();
      await save();
      active = false;
    },
  };
}
