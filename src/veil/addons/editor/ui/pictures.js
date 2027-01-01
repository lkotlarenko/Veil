/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The workspace for pictures: edit one or all of them, and export.

import { t } from '../../kit/i18n.js';
import { createBench } from './bench.js';
import { change, createHistory, flip, lookOf, NOTHING, PLAIN, recipeOf, same, turn } from './edits.js';
import { exportSection } from './export.js';
import { createHiding } from './hide.js';
import { createNotes } from './notes.js';
import { createRow } from './row.js';
import { adjustSection, choices, cropSection, effectsSection } from './sections.js';
import { createStage } from './stage.js';

/**
 * @typedef {import('./edits.js').Edits} Edits
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 */

/** Reloading the page keeps the work. It is gone when the tab is closed. */
const KEPT = 'veil.editor.work';
/** @type {[string, string, string][]} */
const SECTIONS = [['crop', t('Crop'), 'crop'], ['adjust', t('Adjust'), 'sliders-horizontal'], ['effects', t('Effects'), 'sparkles'], ['hide', t('Hide'), 'eye-off'], ['notes', t('Notes'), 'pencil'], ['export', t('Export'), 'download']];

/**
 * ``named`` learns what is being edited.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ started: (job: import('../../../web/static/kit/events.js').Job) => void, named: (text: string) => void }} options
 */
export function createPictures(host, { started, named }) {
  const { h, button, toast } = host;
  /** @type {InputFile[]} */
  let files = [];
  let ref = '';
  let forAll = true;
  let open = false;
  /** @type {Partial<Recipe> | null} */
  let copied = null;

  const history = createHistory(NOTHING, () => update());
  const recipe = () => recipeOf(history.now(), ref);
  const many = () => files.length > 1;
  /** @param {Partial<Recipe>} values @param {string} [name] */
  const set = (values, name = '') => {
    bench.showBefore(false);
    history.set(change(history.now(), ref, values, forAll || !many()), name && `${name} ${ref} ${forAll}`);
  };
  /** @param {(edits: Edits, ref: string, forAll: boolean) => Edits} step */
  const reshape = step => { bench.showBefore(false); history.set(step(history.now(), ref, forAll || !many())); };

  // --- Parts ---

  const editor = { host, recipe, file: () => ref, format: () => output.format(), set };
  const stage = createStage(host, { cropped: frame => history.set(change(history.now(), ref, { crop: same(frame, [0, 0, 1, 1]) ? null : frame }, false), `crop ${ref}`) });
  // Hidden places and notes belong to one picture: another one shows something else there.
  const alone = { ...editor, set: (/** @type {Partial<Recipe>} */ values, name = '') => { bench.showBefore(false); history.set(change(history.now(), ref, values, false), name && `${name} ${ref}`); } };
  const hiding = createHiding(alone, { visible: stage.visible });
  const notes = createNotes(alone, { visible: stage.visible });
  stage.cover('cover', hiding);
  stage.cover('notes', notes);
  const strip = createRow(host, { label: t('Pictures'), className: 'ed-strip', ask: key => ({ file: key, recipe: recipeOf(history.now(), key), format: output.format() }), choose: key => go(key) });
  const effects = effectsSection(editor);
  const output = exportSection({ ...editor, set: (values, name) => history.set(change(history.now(), ref, values, true), name) }, { files: () => files, edits: () => history.now(), started, changed: () => update() });
  /** @type {Record<string, import('./sections.js').Section>} */
  const parts = {
    crop: cropSection(editor, {
      turn: way => reshape((edits, key, all) => turn(edits, key, all, way)),
      flip: upsideDown => reshape((edits, key, all) => flip(edits, key, all, upsideDown)),
      reset: () => set({ turn: PLAIN.turn, mirror: PLAIN.mirror, angle: PLAIN.angle, crop: PLAIN.crop, ratio: PLAIN.ratio }),
    }),
    adjust: adjustSection(editor), effects, hide: hiding, notes, export: output,
  };

  const copy = button({ label: t('Copy edits'), icon: 'copy', kind: 'quiet', onClick: () => { copied = lookOf(recipe()); update(); toast(t('Edits copied. Go to another picture and paste them.')); } });
  const paste = button({ label: t('Paste edits'), icon: 'clipboard-paste', kind: 'quiet', onClick: () => { if (copied) history.set(change(history.now(), ref, copied, false)); } });
  const resetAll = button({ label: t('Reset everything'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => { history.set(NOTHING); toast(t('All edits are gone. Undo brings them back.')); } });
  let splitting = false;
  const sides = button({ label: t('Before and after side by side'), icon: 'columns-2', iconOnly: true, pressed: false, onClick: () => { splitting = !splitting; sides.setAttribute('aria-pressed', String(splitting)); bench.showBefore(false); stage.split(splitting); } });
  const zoomButtons = h('div', { class: 'ed-zoom' }, sides, button({ label: t('Smaller'), icon: 'zoom-out', iconOnly: true, onClick: () => stage.zoom.zoom(1 / 1.5) }), button({ label: t('Larger'), icon: 'zoom-in', iconOnly: true, onClick: () => stage.zoom.zoom(1.5) }));
  const scope = choices(host, { label: t('Apply changes to'), options: [['all', t('All pictures')], ['one', t('Only this one')]], choose: key => { forAll = key === 'all'; update(); } });
  const differs = h('div', { class: 'stack stack-tight' }, h('p', { class: 'small' }, t('This picture has its own edits.')), h('div', { class: 'row' },
    button({ label: t('Use them for all'), onClick: () => {
      const { shared, own } = history.now();
      const look = lookOf(recipe());
      const shapes = Object.entries(own).map(([key, mine]) => [key, Object.fromEntries(Object.entries(mine).filter(([name]) => !(name in look)))]);
      history.set(change({ shared: { ...shared, ...look }, own: Object.fromEntries(shapes) }, ref, {}, false));
      toast(t('All pictures use these edits now. Undo brings the others back.'));
    } }),
    button({ label: t('Discard them'), onClick: () => { const { shared, own } = history.now(); history.set({ shared, own: Object.fromEntries(Object.entries(own).filter(([key]) => key !== ref)) }); } })));
  const batch = h('div', { class: 'stack fill' }, scope.element, differs);

  const others = h('div', { class: 'row ed-others' }, copy, paste, resetAll);
  const bench = createBench(host, {
    sections: SECTIONS, first: 'effects', parts, steps: history, above: [batch], below: [others], compared: on => stage.compare(on),
    opened: section => {
      const single = section === 'hide' || section === 'notes';
      sides.hidden = single;
      batch.classList.toggle('ed-quiet', section === 'export' || single); // These are always about all of them, or about this one.
      others.classList.toggle('ed-quiet', section === 'export');
      workspace.classList.toggle('cropping', section === 'crop');
      update();
    },
  });
  const view = h('div', { class: 'ed-view' }, h('div', { class: 'ed-frame-area' }, stage.element, zoomButtons), strip.element);
  const workspace = h('div', { class: 'ed-work', hidden: true }, view, bench.panel);

  // --- Files ---

  /** Use other files. Edits of those that stay are kept. @param {InputFile[]} next */
  const take = next => {
    const known = new Set(next.map(file => file.ref));
    const { shared, own } = history.now();
    files = next;
    if (!known.has(ref)) ref = next[0]?.ref || '';
    if (!next.length) { output.setWritten({}); history.start(NOTHING); }
    else if (Object.keys(own).some(key => !known.has(key))) history.start({ shared, own: Object.fromEntries(Object.entries(own).filter(([key]) => known.has(key))) });
    strip.set(files.map(file => ({ key: file.ref, name: file.name })));
    update();
  };

  // --- Showing ---

  const keep = () => {
    try {
      if (files.length) sessionStorage.setItem(KEPT, JSON.stringify({ files, edits: history.now(), ref, tags: output.written() })); else sessionStorage.removeItem(KEPT);
    } catch { /* Then only a reload loses the edits. */ }
  };
  const isOpen = () => open && workspace.checkVisibility();
  const update = () => {
    keep();
    if (!files.length) return;
    const edits = history.now();
    const now = recipe();
    const own = (/** @type {string} */ key) => many() && !!edits.own[key];
    resetAll.disabled = same(edits, NOTHING);
    copy.hidden = paste.hidden = batch.hidden = strip.element.hidden = !many();
    paste.disabled = !copied;
    differs.hidden = !own(ref);
    scope.set(forAll ? 'all' : 'one');
    strip.mark(key => key === ref, own, t('with own edits'));
    for (const part of Object.values(parts)) part.update(now);
    if (!open) return;
    const index = files.findIndex(file => file.ref === ref);
    named(many() ? t`${index + 1} of ${files.length}: ${files[index].name}` : files[index].name);
    const section = bench.section();
    stage.whole(section === 'crop' ? 'crop' : section === 'hide' ? 'cover' : section === 'notes' ? 'notes' : '');
    stage.show({ ref, name: files[index].name, recipe: now, format: output.format() });
    strip.later();
    bench.update(workspace);
  };
  /** @param {string} next @param {boolean} [focus] */
  const go = (next, focus = false) => { if (next !== ref) { ref = next; bench.showBefore(false); update(); } strip.reveal(ref, focus); };
  // --- Keys and gamepad ---

  host.showPrompts(workspace, [[['south'], t('Select')], [['east'], t('Back')], [['l1', 'r1'], t('Next tool or picture')], [['l2', 'r2'], t('Fine step or zoom')], [['west'], t('Before')], [['north'], t('Undo')]]);
  host.onAction(workspace, ({ action, x, y }) => {
    const active = document.activeElement;
    const zoomed = stage.zoom.scale() > 1;
    switch (action) {
      case 'prevTab':
      case 'nextTab': {
        const step = action === 'nextTab' ? 1 : -1;
        if (!many() || !view.contains(active)) { bench.next(step); return true; }
        const index = files.findIndex(file => file.ref === ref);
        go(files[(index + step + files.length) % files.length].ref, strip.element.contains(active));
        return true;
      }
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
      default: return bench.act(action);
    }
  });
  bench.listen(isOpen);

  return {
    element: workspace, bar: bench.bar, take, owner: output.owner, load: output.load,
    /** @param {{ formats: import('../../../web/static/components/preset-cards.js').Preset[], presets: any[] }} options */
    setOptions: ({ formats, presets: list }) => { output.setFormats(formats); effects.show(list); },
    dirty: () => history.canUndo(),
    /** Forget all edits. */
    clear: () => { ref = ''; output.setWritten({}); history.start(NOTHING); },
    /** What was there before the page was loaded again. @returns {{ files: InputFile[], use: () => void } | null} */
    kept: () => {
      try {
        const { files: old, edits, ref: last, tags } = JSON.parse(sessionStorage.getItem(KEPT) || 'null') || {};
        if (!Array.isArray(old) || !old.length) return null;
        return { files: old, use: () => { ref = old.some(file => file.ref === last) ? last : ref; output.setWritten(tags || {}); history.start(edits || NOTHING); } };
      } catch { return null; }
    },
    open: () => { open = true; workspace.hidden = false; bench.open(bench.section()); strip.reveal(ref); },
    close: () => { open = false; workspace.hidden = true; },
    focus: bench.focus,
  };
}
