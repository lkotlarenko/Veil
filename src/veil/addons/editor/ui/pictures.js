/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for pictures: edit one or all of them, and export.

import { change, createHistory, flip, lookOf, NOTHING, PLAIN, recipeOf, same, turn } from './edits.js';
import { exportSection } from './export.js';
import { createRow } from './row.js';
import { choices, colourSection, cropSection, lightSection, markSection, presetSection } from './sections.js';
import { createStage } from './stage.js';

/**
 * @typedef {import('./edits.js').Edits} Edits
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

/** Reloading the page keeps the work. It is gone when the tab is closed. */
const KEPT = 'veil.editor.work';
const SECTIONS = [['presets', 'Presets', 'sparkles'], ['crop', 'Crop', 'crop'], ['light', 'Light', 'sun'], ['colour', 'Colour', 'palette'], ['mark', 'Watermark', 'stamp'], ['export', 'Export', 'download']];

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: import('../../../web/static/kit/events.js').Job) => void }} options
 */
export function createPictures(host, { started }) {
  const { h, button, toast } = host;
  /** @type {InputFile[]} */
  let files = [];
  let ref = '';
  let forAll = true;
  let section = 'presets';
  let before = false;
  let open = false;
  /** @type {Partial<Recipe> | null} */
  let copied = null;

  const history = createHistory(NOTHING, () => update());
  const recipe = () => recipeOf(history.now(), ref);
  const many = () => files.length > 1;
  /** @param {Partial<Recipe>} values @param {string} [name] */
  const set = (values, name = '') => {
    showBefore(false);
    history.set(change(history.now(), ref, values, forAll || !many()), name && `${name} ${ref} ${forAll}`);
  };
  /** @param {(edits: Edits, ref: string, forAll: boolean) => Edits} step */
  const reshape = step => { showBefore(false); history.set(step(history.now(), ref, forAll || !many())); };

  // --- Parts ---

  const editor = { host, recipe, file: () => ref, format: () => output.format(), set };
  const stage = createStage(host, { cropped: frame => history.set(change(history.now(), ref, { crop: same(frame, [0, 0, 1, 1]) ? null : frame }, false), `crop ${ref}`) });
  const strip = createRow(host, { label: 'Pictures', className: 'ed-strip', ask: key => ({ file: key, recipe: recipeOf(history.now(), key), format: output.format() }), choose: key => go(key) });
  const presets = presetSection(editor);
  const output = exportSection({ ...editor, set: (values, name) => history.set(change(history.now(), ref, values, true), name) }, { files: () => files, edits: () => history.now(), started, changed: () => update() });
  /** @type {Record<string, import('./sections.js').Section>} */
  const parts = {
    presets,
    crop: cropSection(editor, {
      turn: way => reshape((edits, key, all) => turn(edits, key, all, way)),
      flip: upsideDown => reshape((edits, key, all) => flip(edits, key, all, upsideDown)),
      reset: () => set({ turn: PLAIN.turn, mirror: PLAIN.mirror, angle: PLAIN.angle, crop: PLAIN.crop, ratio: PLAIN.ratio }),
    }),
    light: lightSection(editor), colour: colourSection(editor), mark: markSection(editor), export: output,
  };

  const undo = button({ label: 'Undo', icon: 'undo-2', iconOnly: true, onClick: () => history.undo() });
  const redo = button({ label: 'Redo', icon: 'redo-2', iconOnly: true, onClick: () => history.redo() });
  const compare = button({ label: 'Before', icon: 'contrast', pressed: false, onClick: () => showBefore(!before) });
  const copy = button({ label: 'Copy edits', icon: 'copy', iconOnly: true, onClick: () => { copied = lookOf(recipe()); update(); toast('Edits copied. Go to another picture and paste them.'); } });
  const paste = button({ label: 'Paste edits', icon: 'clipboard-paste', iconOnly: true, onClick: () => { if (copied) history.set(change(history.now(), ref, copied, false)); } });
  const resetAll = button({ label: 'Reset everything', icon: 'rotate-ccw', iconOnly: true, onClick: () => { history.set(NOTHING); toast('All edits are gone. Undo brings them back.'); } });
  const zoomButtons = h('div', { class: 'ed-zoom' }, button({ label: 'Smaller', icon: 'zoom-out', iconOnly: true, onClick: () => stage.zoom.zoom(1 / 1.5) }), button({ label: 'Larger', icon: 'zoom-in', iconOnly: true, onClick: () => stage.zoom.zoom(1.5) }));
  /** @param {boolean} on */
  const showBefore = on => {
    if (on === before) return;
    before = on;
    compare.setAttribute('aria-pressed', String(on));
    stage.compare(on);
  };

  const scope = choices(host, { label: 'Changes count for', options: [['all', 'All pictures'], ['one', 'Only this one']], choose: key => { forAll = key === 'all'; update(); } });
  const differs = h('div', { class: 'stack stack-tight' }, h('p', { class: 'small' }, 'This picture has its own edits.'), h('div', { class: 'row' },
    button({ label: 'Use them for all', onClick: () => {
      const { shared, own } = history.now();
      const look = lookOf(recipe());
      const shapes = Object.entries(own).map(([key, mine]) => [key, Object.fromEntries(Object.entries(mine).filter(([name]) => !(name in look)))]);
      history.set(change({ shared: { ...shared, ...look }, own: Object.fromEntries(shapes) }, ref, {}, false));
      toast('All pictures use these edits now. Undo brings the others back.');
    } }),
    button({ label: 'Drop them', onClick: () => { const { shared, own } = history.now(); history.set({ shared, own: Object.fromEntries(Object.entries(own).filter(([key]) => key !== ref)) }); } })));
  const batch = h('div', { class: 'stack fill' }, scope.element, differs);

  const tabs = SECTIONS.map(([id, name, symbol]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { section: id }, on: { click: () => openSection(id) } }, host.icon(symbol), name));
  const tabRow = h('div', { class: 'choice ed-tabs', role: 'group', 'aria-label': 'Tools' }, tabs);
  const panel = h('div', { class: 'ed-panel stack fill' }, tabRow, batch, Object.values(parts).map(part => part.element));
  const title = h('p', { class: 'cut grow soft small', role: 'status' });
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, stage.element, zoomButtons), h('div', { class: 'ed-bar', role: 'group', 'aria-label': 'Edits' }, undo, redo, compare, copy, paste, resetAll, title), strip.element);
  const workspace = h('div', { class: 'ed-work', hidden: true }, view, panel);

  // --- Files ---

  /** Use other files. Edits of those that stay are kept. @param {InputFile[]} next */
  const take = next => {
    const known = new Set(next.map(file => file.ref));
    const { shared, own } = history.now();
    files = next;
    if (!known.has(ref)) ref = next[0]?.ref || '';
    if (!next.length) history.start(NOTHING);
    else if (Object.keys(own).some(key => !known.has(key))) history.start({ shared, own: Object.fromEntries(Object.entries(own).filter(([key]) => known.has(key))) });
    strip.set(files.map(file => ({ key: file.ref, name: file.name })));
    update();
  };

  // --- Showing ---

  const keep = () => {
    try {
      if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, edits: history.now(), ref })); else sessionStorage.removeItem(KEPT);
    } catch { /* Then only a reload loses the edits. */ }
  };
  const isOpen = () => open && workspace.checkVisibility();
  const update = () => {
    keep();
    if (!files.length) return;
    const edits = history.now();
    const now = recipe();
    const own = (/** @type {string} */ key) => many() && !!edits.own[key];
    undo.disabled = !history.canUndo();
    redo.disabled = !history.canRedo();
    resetAll.disabled = same(edits, NOTHING);
    copy.hidden = paste.hidden = batch.hidden = strip.element.hidden = !many();
    paste.disabled = !copied;
    differs.hidden = !own(ref);
    scope.set(forAll ? 'all' : 'one');
    strip.mark(key => key === ref, own, 'with own edits');
    for (const part of Object.values(parts)) part.update(now);
    if (!open) return;
    const index = files.findIndex(file => file.ref === ref);
    title.textContent = many() ? `${index + 1} of ${files.length}: ${files[index].name}` : files[index].name;
    stage.crop(section === 'crop');
    stage.show({ ref, name: files[index].name, recipe: now, format: output.format() });
    strip.later();
  };
  /** @param {string} next @param {boolean} [focus] */
  const go = (next, focus = false) => { if (next !== ref) { ref = next; showBefore(false); update(); } strip.reveal(ref, focus); };
  /** @param {string} next */
  const openSection = next => {
    section = next;
    for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.section === next));
    for (const [id, part] of Object.entries(parts)) part.element.hidden = id !== next;
    batch.classList.toggle('ed-quiet', next === 'export'); // That section is always about all of them.
    workspace.classList.toggle('cropping', next === 'crop');
    const tab = tabs.find(item => item.dataset.section === next);
    if (tab) tabRow.scrollTo({ left: tab.offsetLeft - (tabRow.clientWidth - tab.offsetWidth) / 2 });
    update();
  };

  // --- Keys and gamepad ---

  host.showPrompts(workspace, [[['south'], 'Select'], [['east'], 'Back'], [['l1', 'r1'], 'Next tool or picture'], [['l2', 'r2'], 'Fine step or zoom'], [['west'], 'Before'], [['north'], 'Undo']]);
  /** @param {number} step */
  const nextSection = step => {
    const inPanel = panel.contains(document.activeElement);
    const index = SECTIONS.findIndex(([id]) => id === section);
    openSection(SECTIONS[(index + step + SECTIONS.length) % SECTIONS.length][0]);
    if (!inPanel) return;
    const first = tabRow.contains(document.activeElement) ? null : /** @type {HTMLElement[]} */ ([...parts[section].element.querySelectorAll('button:not(:disabled), input')]).find(item => item.checkVisibility() && !item.closest('.slider-head'));
    host.focusElement(first || tabs[SECTIONS.findIndex(([id]) => id === section)]);
  };
  host.onAction(workspace, ({ action, x, y }) => {
    const active = document.activeElement;
    const zoomed = stage.zoom.scale() > 1;
    switch (action) {
      case 'prevTab':
      case 'nextTab': {
        const step = action === 'nextTab' ? 1 : -1;
        if (!many() || !view.contains(active)) { nextSection(step); return true; }
        const index = files.findIndex(file => file.ref === ref);
        go(files[(index + step + files.length) % files.length].ref, strip.element.contains(active));
        return true;
      }
      case 'extra': showBefore(!before); return true;
      case 'search': if (document.documentElement.dataset.input !== 'gamepad') return false; history.undo(); return true;
      case 'zoomIn': stage.zoom.zoom(1.15); return true;
      case 'zoomOut': stage.zoom.zoom(1 / 1.15); return true;
      case 'pan': if (!zoomed) return false; stage.zoom.pan(x * -18, y * -18); return true;
      case 'back': if (!zoomed) return false; stage.zoom.zoom(0); return true;
      case 'left': case 'right': case 'up': case 'down': {
        if (!zoomed || active !== stage.element) return false;
        const [right, down] = /** @type {Record<string, [number, number]>} */ ({ left: [40, 0], right: [-40, 0], up: [0, 40], down: [0, -40] })[action];
        stage.zoom.pan(right, down);
        return true;
      }
      default: return false;
    }
  });
  document.addEventListener('keydown', event => {
    if (!isOpen() || !(event.ctrlKey || event.metaKey) || event.altKey || host.isTextField(event.target) || document.querySelector('dialog[open]')) return;
    const key = event.key.toLowerCase();
    if (key !== 'z' && key !== 'y') return;
    event.preventDefault();
    if (key === 'y' || event.shiftKey) history.redo(); else history.undo();
  });

  return {
    element: workspace, take, owner: output.owner, load: output.load,
    /** @param {{ formats: import('../../../web/static/components/preset-cards.js').Preset[], presets: any[] }} options */
    setOptions: ({ formats, presets: list }) => { output.setFormats(formats); presets.show(list); },
    dirty: () => history.canUndo(),
    /** Forget all edits. */
    clear: () => { ref = ''; history.start(NOTHING); },
    /** What was there before the page was loaded again. @returns {{ files: InputFile[], use: () => void } | null} */
    kept: () => {
      try {
        const { files: old, edits, ref: last } = JSON.parse(sessionStorage.getItem(KEPT) || 'null') || {};
        if (!Array.isArray(old) || !old.length) return null;
        return { files: old, use: () => { ref = old.some(file => file.ref === last) ? last : ref; history.start(edits || NOTHING); } };
      } catch { return null; }
    },
    open: () => { open = true; workspace.hidden = false; openSection(section); strip.reveal(ref); },
    close: () => { open = false; workspace.hidden = true; },
    focus: () => tabs[SECTIONS.findIndex(([id]) => id === section)].focus({ preventScroll: true }),
  };
}
