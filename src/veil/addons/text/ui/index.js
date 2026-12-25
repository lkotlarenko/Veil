/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Text. The text stays in this page: all work happens in workers of the browser.

import { CATALOG, USUAL } from './catalog.js';
import { createChooser } from './chooser.js';
import { MAX_TEXT } from './convert.js';
import { createDifference } from './difference.js';
import { OPTIONAL } from './hidden.js';
import { createReveal } from './reveal.js';
import { createRunner, Stopped } from './run.js';
import { compareSection, convertSection, findSection, formatSection, hiddenSection, lettersSection, some } from './sections.js';
import { createVersions, decode, TOO_MUCH } from './versions.js';

/**
 * @typedef {import('./catalog.js').Tool} Tool
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

const PAUSE = 250;
const TYPING = 700; // After this pause, typing becomes a step that can be undone.
const PATIENCE = 8000;
const PATTERN_PATIENCE = 2000;
const SHOWN_CHARACTERS = 200;
const ALL = 'all';

/** @param {number} minutes */
const reading = minutes => (minutes < 1 ? 'less than a minute' : `${some(Math.round(minutes), 'minute', 'minutes')}`);
/** @param {number} bytes */
const bytesText = bytes => some(bytes, 'byte', 'bytes');

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, icon, button, toast, explain } = host;
  const tasks = createRunner(PATIENCE, 'This takes too long with this text. Try a smaller part of it.');
  const patterns = createRunner(PATTERN_PATIENCE, 'This pattern takes too long, so Veil stopped it. Try a simpler one.');
  const versions = createVersions({ text: '', from: 0, to: 0 });
  let name = '';
  let windows = false;
  /** The text as it was last opened, copied or saved. */
  let safe = '';
  /** @type {{ finds: import('./hidden.js').Find[], hidden: number } | null} */
  let info = null;
  let revealed = false;

  // --- The text ---

  const area = h('textarea', { class: 'input tx-area', 'aria-label': 'Your text', placeholder: 'Write or paste a text here.', spellcheck: false, autocapitalize: 'none', maxLength: MAX_TEXT, data: { first: '' } });
  const status = h('p', { class: 'small', role: 'status' });
  const say = (/** @type {string} */ text) => fill(status, text);
  /** Say what went wrong. A task that was stopped, because nobody needs it any more, is no problem. @param {unknown} error */
  const tell = error => { if (!(error instanceof Stopped)) say(explain(error)); };
  const undo = button({ label: 'Undo', icon: 'undo-2', iconOnly: true, disabled: true, onClick: () => go(-1) });
  const redo = button({ label: 'Redo', icon: 'redo-2', iconOnly: true, disabled: true, onClick: () => go(1) });
  const counters = h('p', { class: 'small soft tx-counters' });
  const pill = button({ label: '', kind: 'tx-warn', onClick: () => { void choose('hidden'); setReveal(true); } });
  pill.hidden = true;

  const reveal = createReveal(host, { close: () => { setReveal(false); area.focus(); } });
  /** @param {boolean} on */
  const setReveal = on => {
    const inside = area === document.activeElement || reveal.element.contains(document.activeElement);
    revealed = on;
    reveal.element.hidden = !on;
    area.hidden = on;
    if (on) { if (info) reveal.show(area.value, info.finds, info.hidden); else void look(); }
    if (inside || on) host.focusElement(on ? reveal.view : area);
  };

  let typing = 0;
  /** Typing becomes a version before anything else happens. */
  const commit = () => {
    clearTimeout(typing);
    if (area.value !== versions.now().text) versions.add({ text: area.value, from: area.selectionStart, to: area.selectionEnd });
    undo.disabled = !versions.can(-1);
    redo.disabled = !versions.can(1);
  };
  /** @param {import('./versions.js').Version} version */
  const put = ({ text, from, to }) => {
    area.value = text;
    area.setSelectionRange(from, to);
    changed();
  };
  /** @param {string} text @param {number} [from] @param {number} [to] the part that is marked afterwards */
  const set = (text, from = 0, to = 0) => {
    commit();
    versions.add({ text, from, to });
    put(versions.now());
    commit();
  };
  /** @param {1 | -1} way */
  const go = way => {
    commit();
    const version = versions.go(way);
    if (!version) return;
    put(version);
    commit();
    say(way < 0 ? 'Undone.' : 'Done again.');
    // The button may have become useless, and then it loses the focus.
    if ((way < 0 ? undo : redo).disabled && document.activeElement === document.body) host.focusElement(way < 0 && !redo.disabled ? redo : !undo.disabled ? undo : area);
  };
  let timer = 0;
  const changed = () => {
    info = null;
    clearTimeout(timer);
    timer = window.setTimeout(() => { void look(); }, PAUSE);
  };
  area.addEventListener('input', () => {
    clearTimeout(typing);
    typing = window.setTimeout(commit, TYPING);
    undo.disabled = false;
    changed();
  });
  area.addEventListener('blur', commit);
  area.addEventListener('paste', event => {
    const text = event.clipboardData?.getData('text/plain') || '';
    if (area.value.length - (area.selectionEnd - area.selectionStart) + text.length <= MAX_TEXT) return;
    event.preventDefault(); // The browser would silently cut the rest off.
    toast(TOO_MUCH, { problem: true });
  });

  /** Count, and find what is hidden. */
  const look = async () => {
    const text = area.value;
    try {
      const reply = await tasks.run('look', text);
      if (text !== area.value) return;
      info = reply;
      const warn = reply.groups.filter(({ id }) => !OPTIONAL.includes(id)).reduce((sum, group) => sum + group.count, 0);
      fill(counters, [some(reply.characters, 'character', 'characters'), some(reply.words, 'word', 'words'), some(reply.lines, 'line', 'lines'), bytesText(reply.bytes), reply.words > 0 && `${reading(reply.minutes)} to read`].filter(Boolean).join(' · '));
      pill.hidden = !warn;
      fill(pill, icon('triangle-exclamation-point'), `${warn.toLocaleString()} hidden`);
      pill.setAttribute('aria-label', `${some(warn, 'hidden character', 'hidden characters')}. Show them`);
      groups = reply.groups;
      tools.get(current)?.update(groups);
      if (revealed) reveal.show(text, reply.finds, reply.hidden);
    } catch (error) { tell(error); }
  };
  /** @type {import('./hidden.js').Found[]} */
  let groups = [];

  // --- Changing it ---

  /** The marked part, or everything. While hidden characters are shown, nothing can be marked. @returns {[number, number]} */
  const range = () => (revealed || area.selectionStart === area.selectionEnd ? [0, area.value.length] : [area.selectionStart, area.selectionEnd]);

  /**
   * @template T
   * @param {(part: string) => Promise<T>} work
   * @param {(result: T) => string} read
   * @param {(result: T, before: string, after: string) => string} describe
   * @param {boolean} [whole] never only the marked part
   */
  const change = async (work, read, describe, whole = false) => {
    const text = area.value;
    if (!text) { say('There is no text yet.'); return; }
    const [from, to] = whole ? [0, text.length] : range();
    const waiting = setTimeout(() => say('Working…'), PAUSE);
    try {
      const before = text.slice(from, to);
      const result = await work(before);
      if (area.value !== text) { say('The text has changed meanwhile, so nothing was done.'); return; }
      const after = read(result);
      if (after === before) { say('Nothing to change.'); return; }
      const next = text.slice(0, from) + after + text.slice(to);
      if (next.length > MAX_TEXT) throw new Error(TOO_MUCH);
      const part = to - from < text.length;
      set(next, part ? from : 0, part ? from + after.length : 0);
      say(`${describe(result, before, after)}${part ? ' Only the marked part was changed.' : ''}`);
    } catch (error) { tell(error); } finally { clearTimeout(waiting); }
  };
  /** @param {'change' | 'convert'} task @returns {(id: string, label: string) => void} */
  const simple = task => (id, label) => {
    void change(part => tasks.run(task, part, id), result => result.text, (_result, before, after) => {
      const [was, is] = [before, after].map(text => text.split('\n').length);
      return `Done: ${label}.${was > is ? ` ${some(was - is, 'line', 'lines')} less.` : ''}`;
    });
  };
  /** @param {import('./hidden.js').Group[]} keep */
  const clean = keep => change(part => tasks.run('clean', part, keep), result => result.text,
    ({ removed }) => `Cleaned: ${removed.map(group => `${group.name} (${group.count.toLocaleString()})`).join(', ')}.`, true);

  const readClipboard = async () => {
    try { return (await navigator.clipboard.readText()).replace(/\r\n?/g, '\n'); } catch {
      toast('This browser does not let a page read what you copied. Touch the text field and paste there.', { problem: true });
      return null;
    }
  };
  const paste = async () => {
    const text = await readClipboard();
    if (!text) return;
    const [from, to] = revealed ? [area.value.length, area.value.length] : [area.selectionStart, area.selectionEnd];
    const next = area.value.slice(0, from) + text + area.value.slice(to);
    if (next.length > MAX_TEXT) { toast(TOO_MUCH, { problem: true }); return; }
    set(next, from + text.length, from + text.length);
    say('Pasted.');
  };
  const copy = async () => {
    const [from, to] = range();
    if (from === to) { say('There is no text yet.'); return; }
    try {
      await navigator.clipboard.writeText(area.value.slice(from, to));
      if (to - from === area.value.length) safe = area.value;
      say(to - from < area.value.length ? 'Copied the marked part.' : 'Copied.');
    } catch { toast('This browser does not let a page copy. Mark the text and copy it yourself.', { problem: true }); }
  };

  // --- Files ---

  /** @param {File | InputFile | null} file */
  const read = async file => {
    if (!file) return null;
    try { return decode(file instanceof File ? await file.slice(0, MAX_TEXT * 5).arrayBuffer() : await host.bytes('file', { ref: file.ref })); } catch (error) { toast(explain(error), { problem: true }); return null; }
  };
  /** @param {File | InputFile | null} file */
  const openFile = async file => {
    const found = await read(file);
    if (!found || !file) return;
    [name, windows] = [file.name, found.windows];
    set(found.text);
    safe = area.value;
    setReveal(false);
    say(`Opened “${name}”.${versions.can(-1) && versions.now().text !== '' ? ' Undo brings your earlier text back.' : ''}`);
  };
  const open = async () => { try { return await host.pickOne(['text']); } catch (error) { toast(explain(error), { problem: true }); return null; } };

  const save = async () => {
    const text = area.value;
    if (!text) { say('There is no text yet.'); return; }
    /** @type {{ id: string, name: string }[]} */
    let keepers = [];
    try { keepers = await host.keepers(); } catch { /* Then only this device is offered. */ }
    let crlf = windows;
    const field = host.textField({ label: 'Name', value: name || 'Text.txt', maxLength: 200, first: true });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const content = () => (crlf ? text.replace(/\n/g, '\r\n') : text);
    const fileName = () => { const wanted = field.input.value.trim() || 'Text'; return /\.(txt|md|csv|json|log)$/i.test(wanted) ? wanted : `${wanted}.txt`; };
    const done = (/** @type {string} */ message) => { name = fileName(); windows = crlf; if (area.value === text) safe = text; dialog.close(); say(message); };
    const own = button({ label: 'Save on this device', icon: 'download', kind: 'primary', onClick: () => {
      host.saveFile(fileName(), content());
      done(`Saved “${fileName()}” on this device.`);
    } });
    const others = keepers.map(keeper => button({ label: `Save to ${keeper.name}`, icon: 'inbox', onClick: async event => {
      const pressed = /** @type {HTMLButtonElement} */ (event.currentTarget);
      pressed.disabled = true;
      try { done(`Saved “${(await host.api('save', { to: keeper.id, name: fileName(), text: content() })).name}” to ${keeper.name}.`); } catch (error) { fill(problem, explain(error)); pressed.disabled = false; pressed.focus(); }
    } }));
    const dialog = host.openDialog({ title: 'Save as a file', content: [field.element,
      host.choiceField({ label: 'Line breaks', options: [['', 'Usual'], ['crlf', 'For old Windows programs']], value: crlf ? 'crlf' : '', onChange: value => { crlf = !!value; } }), problem, h('div', { class: 'row' }, own, others)] });
    dialog.body.classList.add('fill');
    host.focusElement(own);
  };

  // --- The tools ---

  /** What Veil keeps: the pinned tools and the recipes. Without an answer, the usual ones are there. @type {import('./desk.js').Prefs} */
  let prefs = { pinned: null, recipes: [] };
  /** @type {import('./desk.js').Desk} */
  const desk = {
    host, tasks, patterns, say, tell, set: (text, message) => { set(text); say(message); }, text: () => area.value,
    part: () => { const [from, to] = range(); return area.value.slice(from, to); },
    change: (work, done, whole) => change(work, result => result.text, (_result, before, after) => {
      const [was, is] = [before, after].map(text => text.split('\n').length);
      return `${done}${was !== is ? ` ${some(is, 'line', 'lines')} instead of ${was.toLocaleString()}.` : ''}`;
    }, whole),
    insert: (text, message) => {
      const [from, to] = revealed ? [area.value.length, area.value.length] : [area.selectionStart, area.selectionEnd];
      const next = area.value.slice(0, from) + text + area.value.slice(to);
      if (next.length > MAX_TEXT) { toast(TOO_MUCH, { problem: true }); return; }
      set(next, from, from + text.length);
      say(message);
    },
    jump: (at, length) => {
      if (revealed) setReveal(false);
      area.focus();
      area.setSelectionRange(at, at + length);
      const lines = area.value.slice(0, at).split('\n').length - 1; // Browsers do not scroll to a marked part.
      area.scrollTop = (area.scrollHeight * lines) / Math.max(1, area.value.split('\n').length) - area.clientHeight / 2;
    },
    prefs: () => prefs,
    prefer: async next => { prefs = await host.api('prefs', { prefs: next }); drawTabs(); return true; },
  };
  const pinned = () => (prefs.pinned || USUAL).filter(id => CATALOG.some(entry => entry.id === id));

  const difference = createDifference(host);
  const find = findSection(host, {
    look: search => { if (patterns.busy()) patterns.stop(); return patterns.run('find', area.value, search); },
    replace: search => { void change(part => patterns.run('replace', part, search), result => result.text, ({ count }) => `Replaced ${some(count, 'time', 'times')}.`, true); },
    jump: desk.jump,
  });
  /** What is open or was open. @type {Map<string, Tool>} */
  const tools = new Map(/** @type {[string, Tool][]} */ ([
    ['hidden', hiddenSection(host, { clean: keep => { void clean(keep); }, reveal: () => setReveal(true) })],
    ['format', formatSection(host, simple('change'))],
    ['letters', lettersSection(host, simple('change'))],
    ['find', find],
    ['compare', compareSection(host, {
      open: async () => (await read(await open()))?.text ?? null, paste: readClipboard, now: () => area.value,
      compare: (other, loose) => { tasks.run('compare', other, area.value, loose).then(difference.show, tell); },
    })],
    ['convert', convertSection(host, { convert: simple('convert'), characters: show => { const [from, to] = range(); tasks.run('characters', area.value.slice(from, to), SHOWN_CHARACTERS).then(({ list }) => show(list), tell); } })],
  ]));
  let current = 'hidden';
  const chooser = createChooser(desk, { open: id => { void choose(id).then(() => { if (current === id) host.focusElement(title); }); }, pinned });
  const all = button({ label: 'All tools', icon: 'layout-grid', iconOnly: true, pressed: false, onClick: () => { void choose(current === ALL ? before : ALL); } });
  let before = 'hidden';
  const tabs = h('div', { class: 'choice tx-tabs', role: 'group', 'aria-label': 'Tools' });
  const title = h('h2', { tabIndex: -1, class: 'tx-title' });
  const body = h('div', { class: 'stack fill' });
  /** The pinned tools, and the open one. */
  const shown = () => { const ids = pinned(); const open = current === ALL ? before : current; return ids.includes(open) ? ids : [...ids, open]; };
  const drawTabs = () => {
    const focused = tabs.contains(document.activeElement);
    fill(tabs, shown().map(id => { const { label, sign } = /** @type {import('./catalog.js').Entry} */ (CATALOG.find(entry => entry.id === id)); return h('button', { type: 'button', 'aria-pressed': String(id === current), data: { key: id }, on: { click: () => { void choose(id); } } }, icon(sign), label); }));
    all.setAttribute('aria-pressed', String(current === ALL));
    const item = /** @type {HTMLElement | null} */ (tabs.querySelector('[aria-pressed="true"]'));
    if (item) tabs.scrollLeft = item.offsetLeft - (tabs.clientWidth - item.offsetWidth) / 2;
    if (focused) item?.focus({ preventScroll: true });
  };
  let choice = 0;
  /** @param {string} id */
  const choose = async id => {
    const mine = choice += 1;
    const entry = CATALOG.find(item => item.id === id);
    if (!entry && id !== ALL) return;
    let tool = tools.get(id);
    if (entry?.load && !tool) {
      try { tool = (await entry.load())(desk); } catch (error) { tell(error); return; }
      if (mine !== choice) return;
      tools.set(id, tool);
    }
    tools.get(current)?.stop?.();
    if (id === ALL && current !== ALL) before = current;
    current = id;
    drawTabs();
    fill(title, entry?.label || 'All tools');
    if (id === ALL) chooser.show();
    fill(body, id === ALL ? chooser.element : tool?.element);
    if (info) tool?.update(groups);
  };
  void choose(current);
  const load = host.live(() => host.api('state'), value => { prefs = value; drawTabs(); if (current === ALL) chooser.draw(); });

  // --- The page ---

  const work = h('div', { class: 'tx-work' },
    h('section', { class: 'stack stack-tight fill', 'aria-label': 'Text' },
      h('div', { class: 'row' }, button({ label: 'Paste', icon: 'clipboard-paste', onClick: () => { void paste(); } }), button({ label: 'Copy', icon: 'copy', onClick: () => { void copy(); } }),
        button({ label: 'Open', icon: 'folder-open', onClick: () => { void open().then(openFile); } }), button({ label: 'Save', icon: 'save', onClick: () => { void save(); } }), h('div', { class: 'row' }, undo, redo)),
      area, reveal.element, h('div', { class: 'row row-apart' }, h('div', { class: 'grow' }, counters), pill), status),
    h('section', { class: 'stack fill tx-panel', 'aria-label': 'Tools for the text' }, h('div', { class: 'tx-bar' }, all, tabs), title, body));
  reveal.element.hidden = true;
  fill(host.root, h('div', { class: 'stack fill' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, 'Nothing that you write or paste here leaves this device, unless you save it.')), work, difference.element));

  host.onAction(work, ({ action, y }) => {
    const active = document.activeElement;
    if (action === 'prevTab' || action === 'nextTab') {
      const keys = shown();
      const from = current === ALL ? before : current;
      void choose(keys[(keys.indexOf(from) + (action === 'nextTab' ? 1 : -1) + keys.length) % keys.length]).then(() => { const item = /** @type {HTMLElement | null} */ (tabs.querySelector('[aria-pressed="true"]')); if (item) host.focusElement(item); });
      return true;
    }
    if (action === 'extra') { setReveal(!revealed); return true; }
    if (active === reveal.view && ['zoomIn', 'zoomOut'].includes(action)) { reveal.step(action === 'zoomIn' ? 1 : -1); return true; }
    if ((active === area || active === reveal.view) && ['zoomIn', 'zoomOut', 'pan'].includes(action)) {
      active.scrollBy({ top: action === 'pan' ? y * 24 : (action === 'zoomIn' ? 0.8 : -0.8) * active.clientHeight });
      return true;
    }
    if (action === 'search') { void choose('find'); host.focusElement(/** @type {HTMLElement} */ (find.element.querySelector('input'))); return true; }
    return false;
  });
  host.showPrompts(work, [[['south'], 'Select or write'], [['east'], 'Back'], [['l1', 'r1'], 'Next tool'], [['l2', 'r2'], 'Scroll'], [['west'], 'Show hidden'], [['north'], 'Find']]);
  work.addEventListener('keydown', event => {
    if (event.target !== area || !(event.ctrlKey || event.metaKey) || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key !== 'z' && key !== 'y') return;
    event.preventDefault(); // The own steps also know what the buttons did.
    go(key === 'y' || event.shiftKey ? 1 : -1);
  });
  host.root.addEventListener('dragover', event => { if (event.dataTransfer?.types.includes('Files')) event.preventDefault(); });
  host.root.addEventListener('drop', event => {
    const file = event.dataTransfer?.files[0];
    if (!file) return;
    event.preventDefault();
    void openFile(file);
  });
  addEventListener('beforeunload', event => { if (area.value && area.value !== safe) event.preventDefault(); }, { signal: host.signal });

  return {
    show: path => { void load.reload().catch(() => {}); if (path) void choose(path); if (!info) void look(); },
    canClose: () => !area.value,
    hide: () => { commit(); tools.get(current)?.stop?.(); tasks.stop(); patterns.stop(); },
    receive: files => { if (files.length > 1) toast('One file can be open at a time. This is the first one.'); void openFile(files[0]); },
  };
}
