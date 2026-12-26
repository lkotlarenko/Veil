/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page on which somebody writes. The browser only types letters into a paragraph by itself. Everything else goes
// through model.js: Veil reads the page, changes the text, and draws the parts that are new.

import { t } from '../../kit/i18n.js';
import * as model from './model.js';
import { leafElements, letterAt, pointOf, readBlock } from './reading.js';
import { nextCell } from './tables.js';

/** @typedef {import('./model.js').Block} Block @typedef {import('./model.js').Marked} Marked @typedef {import('./model.js').State} State */

const MOST_STEPS = 200;
const PAUSE = 1500; // What is written without a longer pause is one step.
const LEVELS = { '#': 'h1', '##': 'h2', '###': 'h3', '####': 'h4' };

/**
 * ``changed`` is called when the text is another one, ``moved`` when the cursor or the marked part is. ``picture`` returns
 * the address of a picture. ``pasted`` gets what the clipboard has, and returns whether it takes care of that.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ text: Awaited<ReturnType<import('../../../web/static/shell/host.js').Host['richText']>>, picture: (key: string) => string, changed: () => void, moved: () => void, pasted: (data: DataTransfer) => boolean }} options
 */
export function createSurface(host, { text, picture, changed, moved, pasted }) {
  const { h } = host;
  /** @type {Block[]} */
  let blocks = [{ t: 'p', r: [] }];
  let marked = model.caret(0, 0);
  /** @type {WeakMap<Block, HTMLElement>} */
  let elements = new WeakMap();
  /** @type {WeakMap<Element, Block>} */
  let known = new WeakMap();
  /** Which parts of the page the browser changed. @type {Set<Node>} */
  const touched = new Set();
  /** @type {State[]} */
  let past = [];
  /** @type {State[]} */
  let future = [];
  let lastTyped = 0;
  /** How the next letters look, if somebody chose that. @type {Record<string, any> | null} */
  let pending = null;
  /** Where a word began that is still being put together, such as on phones. @type {{ leaf: number, at: number } | null} */
  let composing = null;
  let drawing = false;

  const id = `docs-typing-${crypto.randomUUID?.() || Math.floor(performance.now())}`;
  const element = h('div', { class: 'rt docs-text', contentEditable: 'true', role: 'textbox', 'aria-multiline': 'true', 'aria-label': t('Text of the document'), tabIndex: 0, spellcheck: true, data: { typing: id } });
  /** The paragraph with the cursor, for the on-screen keyboard. */
  const field = h('textarea', { id, class: 'hidden-label docs-typing', tabIndex: -1, 'aria-hidden': 'true', 'aria-label': t('Paragraph'), autocomplete: 'off' });

  // --- Drawing and reading ---

  /** @param {Block} block */
  const elementFor = block => {
    const old = elements.get(block);
    if (old) return old;
    const [made] = text.richText([block], { picture, top: 2 });
    for (const leaf of [made, ...made.querySelectorAll('p, h1, h2, h3, h4, h5, h6, pre')]) {
      if (!leaf.matches('p, h1, h2, h3, h4, h5, h6, pre')) continue;
      const last = leaf.lastChild;
      if (!last || last instanceof HTMLBRElement || (leaf.tagName === 'PRE' && leaf.textContent?.endsWith('\n'))) leaf.append(h('br')); // Without it, an empty line has no height.
    }
    for (const box of made.querySelectorAll('.rt-box')) { if (box instanceof HTMLInputElement) { box.disabled = false; box.contentEditable = 'false'; box.tabIndex = -1; } }
    for (const wide of [made, ...made.querySelectorAll('.rt-table')]) if (wide instanceof HTMLElement) wide.removeAttribute('tabindex');
    const singles = model.leavesOf([block]).filter(leaf => !model.isText(leaf.block) && leaf.block.t !== 'pre');
    [made, ...made.querySelectorAll('figure, hr, .rt-page')].filter(leaf => leaf.matches('figure, hr, .rt-page')).forEach((leaf, at) => {
      if (!(leaf instanceof HTMLElement)) return;
      leaf.contentEditable = 'false';
      const about = singles[at].block;
      if (about.t !== 'img') return;
      leaf.dataset.block = JSON.stringify(about);
      if (about.p && leaf.firstElementChild instanceof HTMLElement) leaf.firstElementChild.style.width = `${about.p}%`;
    });
    elements.set(block, made);
    known.set(made, block);
    return made;
  };
  const draw = () => {
    drawing = true;
    const wanted = blocks.map(elementFor);
    wanted.forEach((item, at) => { if (element.children[at] !== item) element.insertBefore(item, element.childNodes[at] || null); });
    while (element.childNodes.length > wanted.length) element.lastChild?.remove();
    observer.takeRecords();
    touched.clear();
    drawing = false;
  };
  /** @param {MutationRecord[]} records */
  const note = records => {
    for (const { target } of records) {
      let node = /** @type {Node | null} */ (target);
      while (node && node.parentNode !== element) node = node.parentNode;
      if (node) touched.add(node);
    }
  };
  const observer = new MutationObserver(note);
  observer.observe(element, { childList: true, characterData: true, subtree: true });
  host.signal.addEventListener('abort', () => observer.disconnect());

  /** Learn what the browser did. Parts that nobody touched stay what they were. */
  const read = () => {
    note(observer.takeRecords());
    let odd = false;
    const next = [...element.childNodes].flatMap(node => {
      const old = node instanceof Element && !touched.has(node) ? known.get(node) : undefined;
      if (old) return [old];
      if (!(node instanceof HTMLElement)) { odd ||= !!node.textContent; const words = node.textContent || ''; return words.trim() ? [{ t: 'p', r: [words] }] : []; }
      const found = readBlock(node);
      const before = known.get(node);
      if (before) elements.delete(before); // Undo needs an element that still shows the old text.
      if (found.length === 1 && before) { known.set(node, found[0]); elements.set(found[0], node); } else odd = true;
      return found;
    });
    touched.clear();
    const same = next.length === blocks.length && next.every((block, at) => block === blocks[at]);
    if (same && !odd) return false;
    blocks = model.normal(next);
    if (odd || blocks.length !== next.length || model.leavesOf(blocks).length !== leafElements(element).length) { const now = selection(); draw(); if (now) { marked = fitting(now); mark(); } }
    return true;
  };

  // --- The cursor ---

  /** @param {Marked} wanted @returns {Marked} */
  const fitting = ({ a, b }) => {
    const leaves = model.leavesOf(blocks);
    const fit = (/** @type {import('./model.js').Place} */ { leaf, at }) => { const now = Math.min(leaf, leaves.length - 1); return { leaf: now, at: Math.min(at, model.size(leaves[now].block)) }; };
    return { a: fit(a), b: fit(b) };
  };
  /** @param {HTMLElement[]} leaves @param {Node} node @param {number} offset @returns {import('./model.js').Place} */
  const placeOf = (leaves, node, offset) => {
    const inside = leaves.findIndex(leaf => leaf === node || leaf.contains(node));
    if (inside >= 0) return { leaf: inside, at: letterAt(leaves[inside], node, offset) };
    const child = node.childNodes[offset];
    const after = child ? leaves.findIndex(leaf => leaf === child || child.contains(leaf) || !!(child.compareDocumentPosition(leaf) & Node.DOCUMENT_POSITION_FOLLOWING)) : -1;
    if (after >= 0) return { leaf: after, at: 0 };
    // Behind everything in this element, so at the end of the leaf before.
    const range = document.createRange();
    range.setStart(node, offset);
    const before = leaves.findLastIndex(leaf => range.comparePoint(leaf, 0) < 0);
    return { leaf: Math.max(0, before), at: before < 0 ? 0 : Infinity };
  };
  /** @returns {Marked | null} */
  const selection = () => {
    const now = getSelection();
    if (!now?.rangeCount || !element.contains(now.anchorNode) || !element.contains(now.focusNode)) return null;
    const range = now.getRangeAt(0);
    const leaves = leafElements(element);
    if (!leaves.length) return null;
    const a = placeOf(leaves, range.startContainer, range.startOffset);
    return { a, b: range.collapsed ? a : placeOf(leaves, range.endContainer, range.endOffset) };
  };
  /** Show the browser where the cursor is. */
  const mark = () => {
    const leaves = leafElements(element);
    const now = getSelection();
    if (!now || !leaves[marked.a.leaf]) return;
    showChosen(leaves);
    if (document.activeElement !== element) return; // The browser would take the focus away from a button.
    const [from, to] = [pointOf(leaves[marked.a.leaf], marked.a.at), pointOf(leaves[marked.b.leaf], marked.b.at)];
    now.setBaseAndExtent(from[0], from[1], to[0], to[1]);
  };
  /** @param {HTMLElement[]} [leaves] */
  const showChosen = (leaves = leafElements(element)) => {
    element.querySelectorAll('.docs-chosen').forEach(item => item.classList.remove('docs-chosen'));
    const single = marked.a.leaf === marked.b.leaf && leaves[marked.a.leaf];
    if (single && single.matches('figure, hr, .rt-page')) single.classList.add('docs-chosen');
  };
  const syncField = () => {
    const block = model.leavesOf(blocks)[marked.a.leaf]?.block;
    const words = block ? model.textOf(block) : '';
    if (field.value !== words) field.value = words;
    field.setSelectionRange(marked.a.at, marked.a.leaf === marked.b.leaf ? marked.b.at : words.length);
  };
  const follow = () => {
    if (drawing || (document.activeElement !== element && !element.contains(document.activeElement))) return;
    const now = selection();
    if (!now) return;
    const next = fitting(now);
    if (JSON.stringify(next) === JSON.stringify(marked)) return;
    marked = next;
    if (!composing) pending = null;
    showChosen();
    syncField();
    moved();
  };
  document.addEventListener('selectionchange', () => { if (!touched.size) follow(); }, { signal: host.signal });

  // --- Steps ---

  /** @param {boolean} [typed] */
  const remember = (typed = false) => {
    const now = performance.now();
    if (!typed || now - lastTyped > PAUSE || !past.length) past = [...past.slice(1 - MOST_STEPS), { blocks, marked }];
    lastTyped = typed ? now : 0;
    future = [];
  };
  /** @param {State} state */
  const take = state => {
    blocks = state.blocks;
    marked = fitting(state.marked);
    draw();
    mark();
    syncField();
    reveal();
    changed();
    moved();
  };
  /** Keep the line with the cursor on the screen. */
  const reveal = () => { leafElements(element)[marked.a.leaf]?.scrollIntoView({ block: 'nearest' }); };
  /**
   * Change the text. ``change`` gets the blocks and what is marked, see model.js.
   * @param {(blocks: Block[], marked: Marked) => State | null} change @param {{ typed?: boolean }} [options]
   */
  const run = (change, { typed = false } = {}) => {
    read();
    const next = change(blocks, marked);
    if (!next || (next.blocks === blocks && next.marked === marked)) return;
    if (next.blocks !== blocks) remember(typed);
    pending = null;
    take(next);
  };
  /** @param {State[]} from @param {State[]} to */
  const step = (from, to) => {
    read();
    const state = from.pop();
    if (!state) return;
    to.push({ blocks, marked });
    lastTyped = 0;
    pending = null;
    take(state);
  };
  const undo = () => step(past, future);
  const redo = () => step(future, past);

  /** Give what is marked a look, or what is written next. @param {string} name @param {string | number} [value] */
  const look = (name, value) => {
    read();
    if (!model.isCaret(marked)) { run((now, place) => model.format(now, place, name, value)); return; }
    const now = pending || model.lookAt(model.leavesOf(blocks)[marked.a.leaf].block, marked.a.at);
    if (name === 'all') pending = {};
    else {
      const set = value === undefined ? (now[name] ? 0 : 1) : value;
      pending = { ...now, [name]: set };
      if (set && name === 'sup') delete pending.sub;
      if (set && name === 'sub') delete pending.sup;
      if (!set) delete pending[name];
    }
    moved();
  };

  /** Signs at the beginning of a line that make a list or a heading of it. @returns {boolean} */
  const shortcut = () => {
    const leaf = model.leavesOf(blocks)[marked.a.leaf];
    if (leaf.block.t !== 'p' || !model.isCaret(marked)) return false;
    const sign = model.textOf(leaf.block).slice(0, marked.a.at);
    const level = /** @type {Record<string, string>} */ (LEVELS)[sign];
    const list = /^[-*•]$/.test(sign) ? 'ul' : /^1[.)]$/.test(sign) ? 'ol' : /^\[ ?\]$/.test(sign) ? 'check' : '';
    if (!level && !list) return false;
    if (list && leaf.way.at(-1)?.block.t === 'list' && list !== 'check') return false;
    run((now, place) => {
      const bare = model.remove(now, { a: { ...place.a, at: 0 }, b: place.a });
      return level ? model.kind(bare.blocks, bare.marked, level) : model.toggleList(bare.blocks, bare.marked, /** @type {'ul' | 'ol' | 'check'} */ (list));
    });
    return true;
  };

  // --- What somebody types ---

  element.addEventListener('beforeinput', event => {
    if (composing && event.inputType === 'insertCompositionText') return;
    read();
    const now = selection();
    if (now) marked = fitting(now);
    const wide = marked.a.leaf !== marked.b.leaf;
    const chosen = model.leavesOf(blocks)[marked.a.leaf].block;
    const single = !model.isText(chosen) && chosen.t !== 'pre';
    const kind = event.inputType;
    /** @param {Parameters<typeof run>[0]} change @param {boolean} [typed] */
    const instead = (change, typed) => { event.preventDefault(); run(change, { typed }); };
    if (kind === 'historyUndo') { event.preventDefault(); undo(); } else if (kind === 'historyRedo') { event.preventDefault(); redo(); } else if (kind === 'insertParagraph') instead(model.split);
    else if (kind === 'insertLineBreak') instead((all, place) => model.write(all, place, '\n'));
    else if (kind.startsWith('format')) {
      event.preventDefault();
      const name = { formatBold: 'b', formatItalic: 'i', formatUnderline: 'u', formatStrikeThrough: 's', formatSuperscript: 'sup', formatSubscript: 'sub', formatRemove: 'all' }[kind];
      if (name) look(name);
      else if (kind === 'formatIndent') run(model.indent);
      else if (kind === 'formatOutdent') run(model.outdent);
    } else if (kind === 'insertFromPaste' || kind === 'insertFromDrop') event.preventDefault();
    else if (kind.startsWith('delete')) {
      if (wide || (single && !model.isCaret(marked))) { instead(model.remove); return; }
      if (!model.isCaret(marked)) { remember(); return; }
      if (kind.endsWith('Backward') && (marked.a.at === 0 || single)) instead(single ? (all, { a }) => model.remove(all, { a: { ...a, at: 0 }, b: { ...a, at: 1 } }) : model.backward);
      else if (kind.endsWith('Forward') && (marked.a.at === model.size(chosen) || single)) instead(single ? (all, { a }) => model.remove(all, { a: { ...a, at: 0 }, b: { ...a, at: 1 } }) : model.forward);
      else remember(true);
    } else if (kind === 'insertText' && event.data) {
      const words = event.data;
      if (words === ' ' && shortcut()) { event.preventDefault(); return; }
      if (single) { instead((all, place) => { const after = model.split(all, place); return model.write(after.blocks, after.marked, words); }); return; }
      if (pending || wide) { const now = pending; instead((all, place) => model.write(all, place, words, now || undefined), true); return; }
      remember(true);
    } else if (kind === 'insertReplacementText' && !wide) remember();
    else if (kind !== 'insertCompositionText') event.preventDefault();
  });
  element.addEventListener('focus', () => mark());
  element.addEventListener('compositionstart', () => {
    read();
    const now = selection();
    if (now) marked = fitting(now);
    if (marked.a.leaf !== marked.b.leaf) run(model.remove); else remember(true);
    composing = marked.a;
  });
  element.addEventListener('compositionend', event => {
    const from = composing;
    const now = pending;
    composing = null;
    read();
    if (now && from && event.data) run((all, place) => { const { blocks: bare, marked: at } = model.remove(all, { a: from, b: place.a.leaf === from.leaf && place.a.at > from.at ? place.a : from }); return model.write(bare, at, event.data, now); }, { typed: true });
    follow();
    changed();
  });
  element.addEventListener('input', () => {
    if (composing) { changed(); return; }
    read();
    follow();
    syncField();
    changed();
  });
  element.addEventListener('keydown', event => {
    if (event.isComposing) return;
    const command = (event.ctrlKey || event.metaKey) && !event.altKey;
    const key = event.key.toLowerCase();
    /** @type {Record<string, () => void>} */
    const keys = {
      z: event.shiftKey ? redo : undo, y: redo, b: () => look('b'), i: () => look('i'), u: () => look('u'), '\\': () => look('all'), ']': () => run(model.indent), '[': () => run(model.outdent),
    };
    if (command && keys[key]) { event.preventDefault(); keys[key](); return; }
    if (event.key === 'Tab' && !command) { // In a table, the next cell. Everywhere else, Tab leaves the text as usual.
      const next = nextCell(blocks, marked, event.shiftKey ? -1 : 1);
      if (next) { event.preventDefault(); marked = next; mark(); }
    }
  });

  // --- The clipboard ---

  /** @param {ClipboardEvent} event @param {boolean} away */
  const copy = (event, away) => {
    read();
    const now = selection();
    if (!now || !event.clipboardData) return;
    marked = fitting(now);
    if (model.isCaret(marked)) return;
    event.preventDefault();
    const part = model.copied(blocks, marked);
    const box = h('div', {}, text.richText(part, { picture: () => '' }));
    box.querySelectorAll('figure').forEach(figure => figure.remove());
    event.clipboardData.setData('text/plain', model.markedText(blocks, marked));
    event.clipboardData.setData('text/html', box.innerHTML);
    event.clipboardData.setData('application/x-veil-docs', JSON.stringify(part));
    if (away) run(model.remove);
  };
  element.addEventListener('copy', event => copy(event, false));
  element.addEventListener('cut', event => copy(event, true));
  element.addEventListener('paste', event => {
    event.preventDefault();
    const data = event.clipboardData;
    if (!data) return;
    const now = selection();
    if (now) marked = fitting(now);
    if (pasted(data)) return;
    pasteText(data.getData('text/plain'));
  });
  /** @param {string} words */
  const pasteText = words => {
    if (!words) return;
    const lines = words.replace(/\r\n?/g, '\n').split('\n');
    run((all, place) => model.insert(all, place, lines.map(line => ({ t: 'p', r: line ? [line] : [] }))));
  };
  element.addEventListener('drop', event => {
    event.preventDefault();
    if (event.dataTransfer?.files.length) pasted(event.dataTransfer);
  });
  element.addEventListener('dragover', event => { if (event.dataTransfer?.types.includes('Files')) event.preventDefault(); });

  // --- Things that are pressed ---

  element.addEventListener('click', event => {
    const target = /** @type {Element} */ (event.target);
    if (target instanceof HTMLInputElement) {
      read();
      const item = target.parentElement?.querySelector('p, h1, h2, h3, h4, h5, h6, pre, figure, hr');
      const leaf = item ? leafElements(element).indexOf(/** @type {HTMLElement} */ (item)) : -1;
      const { checked } = target;
      if (leaf >= 0) {
        const top = model.leavesOf(blocks)[leaf].top;
        known.delete(element.children[top]);
        elements.delete(blocks[top]);
        remember();
        const next = [...blocks];
        next[top] = structuredClone(blocks[top]);
        const holder = model.leavesOf(next)[leaf].way.at(-1)?.holder;
        if (holder) { if (checked) holder.on = 1; else delete holder.on; }
        take({ blocks: next, marked });
      }
      return;
    }
    const single = target.closest('figure, hr, .rt-page');
    if (single instanceof HTMLElement && element.contains(single)) {
      read();
      const leaf = leafElements(element).indexOf(single);
      marked = { a: { leaf, at: 0 }, b: { leaf, at: 1 } };
      mark();
      moved();
      return;
    }
    if (target === element) { // Below the last block: go on writing there.
      const last = blocks.at(-1);
      if (last && !model.isText(last) && event.clientY > (element.lastElementChild?.getBoundingClientRect().bottom || 0)) run(all => { const next = [...all, { t: 'p', r: [] }]; return { blocks: next, marked: model.caret(model.leavesOf(next).length - 1, 0) }; });
    }
  });

  // --- The on-screen keyboard and the gamepad ---

  field.addEventListener('input', () => {
    const block = model.leavesOf(blocks)[marked.a.leaf]?.block;
    if (!block) return;
    const [before, after] = [model.textOf(block), field.value];
    const at = field.selectionStart;
    if (before === after) { run(model.backward); return; }
    let from = 0;
    while (from < Math.min(before.length, after.length, at) && before[from] === after[from]) from += 1;
    let end = 0;
    while (end < Math.min(before.length, after.length) - from && before[before.length - 1 - end] === after[after.length - 1 - end]) end += 1;
    const words = after.slice(from, after.length - end);
    const { leaf } = marked.a;
    marked = { a: { leaf, at: from }, b: { leaf, at: before.length - end } };
    if (words === '\n') run(model.split);
    else if (words === ' ' && shortcut()) return;
    else if (!words) run(model.remove, { typed: true });
    else { const now = pending; run((all, place) => model.write(all, place, words, now || undefined), { typed: true }); }
  });
  field.addEventListener('focus', () => { element.focus({ preventScroll: true }); mark(); });
  /** @param {number} way */
  const go = way => {
    const leaves = model.leavesOf(blocks);
    const leaf = marked.a.leaf + way;
    if (leaf < 0 || leaf >= leaves.length) return false;
    const single = !model.isText(leaves[leaf].block) && leaves[leaf].block.t !== 'pre';
    marked = single ? { a: { leaf, at: 0 }, b: { leaf, at: 1 } } : model.caret(leaf, Math.min(marked.a.at, model.size(leaves[leaf].block)));
    mark();
    reveal();
    syncField();
    moved();
    return true;
  };
  host.onAction(element, ({ action }) => {
    if (action === 'up') return go(-1);
    if (action === 'down') return go(1);
    if (action !== 'left' && action !== 'right') return false;
    const { leaf, at } = action === 'left' ? marked.a : marked.b;
    const next = at + (action === 'left' ? -1 : 1);
    if (next < 0 || next > model.size(model.leavesOf(blocks)[leaf].block)) return true;
    marked = model.caret(leaf, next);
    mark();
    syncField();
    moved();
    return true;
  });
  host.showPrompts(element, [[['south'], t('Write')], [['up', 'down'], t('Paragraph')], [['west'], t('Tools')], [['east'], t('Back')]]);

  return {
    element, field, run, look, undo, redo, pasteText,
    canUndo: () => past.length > 0,
    canRedo: () => future.length > 0,
    /** The text as it is now. */
    blocks: () => { read(); return blocks; },
    marked: () => marked,
    /** How the marked part looks, or what is written next. */
    looks: () => pending || model.lookOf(blocks, marked),
    /** Show another text. With ``keep``, the cursor stays and the steps back, too. @param {Block[]} next @param {{ keep?: boolean }} [options] */
    set: (next, { keep = false } = {}) => {
      const focused = document.activeElement === element;
      blocks = model.normal(next);
      if (!keep) { past = []; future = []; elements = new WeakMap(); known = new WeakMap(); marked = model.caret(0, 0); }
      marked = fitting(marked);
      pending = null;
      draw();
      if (focused) mark();
      syncField();
      moved();
    },
    /** Mark a place, and go there. @param {Marked} next */
    mark: next => { marked = fitting(next); element.focus({ preventScroll: true }); mark(); syncField(); moved(); },
    focus: () => { element.focus({ preventScroll: true }); mark(); reveal(); },
  };
}
