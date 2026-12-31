/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One PDF with everything that somebody puts onto its pages. The PDF itself never changes.

import { t } from '../../kit/i18n.js';
import { createForm } from './form.js';
import { round, upright } from './geometry.js';
import { createLeaves } from './leaves.js';
import { askFolder, createMaking } from './making.js';
import { createPanel, MARKS, swatches } from './panel.js';
import { createSaver } from './saver.js';
import { askSignature } from './sign.js';
import { createStage } from './stage.js';

/** @typedef {import('./geometry.js').Item} Item @typedef {import('./geometry.js').Point} Point @typedef {import('./leaves.js').Leaf} Leaf */
/** @typedef {{ id: string, name: string, sizes: Point[], form: boolean }} Source @typedef {Record<string, import('./form.js').Values>} Values */
/** @typedef {{ id: number, title: string, folder: string, pinned: boolean, version: number, pages: Leaf[], values: Values, sources: Source[] }} Paper @typedef {{ pages: Leaf[], values: Values }} State */

const MOST_STEPS = 100;
const TOGETHER = 1200; // Changes of the same kind within this time are one step.
const NAMES = /** @type {Record<string, string>} */ ({ image: t('Picture'), ink: t('Drawing'), mark: t('Highlight'), rect: t('Rectangle'), oval: t('Circle'), line: t('Line'), arrow: t('Arrow') });

/** @param {import('../../../web/static/shell/host.js').Host} host @param {{ leave: () => void, folders: () => string[] }} options */
export function createPaper(host, { leave, folders }) {
  const { h, fill, button } = host;
  const making = createMaking(host);
  /** @type {Paper} */
  let saved = { id: 0, title: '', folder: '', pinned: false, version: 0, pages: [], values: {}, sources: [] };
  /** @type {State} */
  let state = { pages: [], values: {} };
  let clean = state;
  let title = '';
  let folder = '';
  /** @type {State[]} */
  let past = [];
  /** @type {State[]} */
  let future = [];
  let last = { key: '', time: 0 };
  let at = 0;
  let chosen = -1;
  let tab = 'page';
  let active = false;
  let visit = 0;
  /** @type {'' | 'ink' | 'mark'} */
  let mode = '';
  let pen = { c: '1c1f1e', width: 2 };
  let marker = MARKS[0][0];
  let started = 0;

  const page = () => state.pages[at];
  const sources = () => new Map(saved.sources.map(source => [source.id, source]));
  /** @param {Leaf} leaf @returns {Point} */
  const sizeOf = leaf => leaf.size || sources().get(leaf.s)?.sizes[leaf.at] || [595.28, 841.89];
  /** @param {Leaf} leaf @param {'small' | 'large'} size */
  const pictureOf = (leaf, size) => (leaf.s ? host.url('paper/page', { source: leaf.s, at: String(leaf.at), size }) : '');
  const name = () => title.trim() || t('Document');

  const dirty = () => saved.id > 0 && (state !== clean || title.trim() !== saved.title || folder !== saved.folder);
  const saver = createSaver(host, {
    dirty,
    send: async () => {
      const now = visit;
      const sent = state;
      const next = await host.api('paper/save', { id: saved.id, version: saved.version, title, folder, ...(sent.pages !== clean.pages && { pages: sent.pages }), ...(sent.values !== clean.values && { values: sent.values }) });
      if (now !== visit) return;
      saved = { ...saved, version: next.version, title: next.title, folder };
      if (title.trim() !== next.title) title = next.title;
      clean = sent;
    },
    conflict: async () => {
      const other = (await host.api(`paper?id=${saved.id}`)).paper;
      const choice = await host.choose(t('This PDF was changed on another device'), [{ value: 'mine', label: t('Keep what is on this device') }, { value: 'other', label: t('Keep what is on the other device') }]);
      if (choice === 'mine') { saved = { ...other, title: saved.title, folder: saved.folder }; clean = { pages: [], values: {} }; return true; }
      if (choice === 'other') { take(other); return true; }
      return false;
    },
    gone: async () => { active = false; saver.use(false); host.toast(t('This PDF was deleted on another device.'), { problem: true }); leave(); return false; },
  });

  // --- Changing ---

  /** @param {State} next @param {string} [key] */
  const remember = (next, key = '') => {
    const now = Date.now();
    if (!key || key !== last.key || now - last.time > TOGETHER) past = [...past, state].slice(-MOST_STEPS);
    last = { key, time: now };
    future = [];
    state = next;
    saver.changed();
  };
  /** @param {Item[]} items @param {string} [key] */
  const setItems = (items, key) => remember({ ...state, pages: state.pages.map((leaf, index) => (index === at ? { ...leaf, items } : leaf)) }, key);
  /** @param {Item} item */
  const put = item => { setItems([...page().items, item]); chosen = page().items.length - 1; draw(); stage.focus(chosen); };
  /** Something new lies upright in the middle of what somebody sees. @param {Omit<Item, 'x' | 'y'>} item */
  const middle = item => {
    const [x, y] = stage.middle();
    const turn = upright((item.r || 0) - page().turn);
    return /** @type {Item} */ ({ ...item, x: round(x - item.w / 2), y: round(y - item.h / 2), ...(turn && { r: turn }) });
  };
  /** @param {State[]} from @param {State[]} to */
  const step = (from, to) => {
    const next = from.pop();
    if (!next) return;
    to.push(state);
    state = next;
    last = { key: '', time: 0 };
    chosen = -1;
    saver.changed();
    draw(true);
  };

  const stage = createStage(host, {
    nameOf: item => (item.k === 'text' ? t`Text: ${(item.text || '').slice(0, 80)}` : NAMES[item.k === 'shape' ? item.f || 'rect' : item.k]),
    change: (index, item, done) => { setItems(page().items.map((old, place) => (place === index ? item : old)), `move-${index}`); if (done) tools(); panel.show(item, `${visit}-${at}-${index}`); },
    choose: index => { chosen = index; side(); },
    write: () => panel.write(),
    drawn: item => {
      // What somebody draws in one go belongs together, such as the letters of a word.
      const before = page().items[page().items.length - 1];
      if (started && before?.k === 'ink' && before.c === item.c && before.width === item.width && page().items.length === started) setItems([...page().items.slice(0, -1), joined(before, item)]);
      else setItems([...page().items, item]);
      started = page().items.length;
      draw();
    },
    marked: box => { setItems([...page().items, { k: 'mark', c: marker, ...Object.fromEntries(Object.entries(box).map(([key, value]) => [key, round(value)])) }].map(item => /** @type {Item} */ (item))); draw(); },
  });
  const panel = createPanel(host, {
    change: (values, key) => {
      const item = { ...page().items[chosen], ...values };
      setItems(page().items.map((old, index) => (index === chosen ? item : old)), `${key}-${chosen}`);
      show();
      if (item.k === 'text') { const next = stage.tall(chosen); state = { ...state, pages: state.pages.map((leaf, index) => (index === at ? { ...leaf, items: leaf.items.map((old, place) => (place === chosen ? next : old)) } : leaf)) }; }
      tools();
    },
    act: what => {
      const { items } = page();
      const item = items[chosen];
      if (what === 'copy') { put({ ...item, x: item.x + 12, y: item.y + 12 }); return; }
      if (what === 'every') {
        remember({ ...state, pages: state.pages.map((leaf, index) => (index === at ? leaf : { ...leaf, items: [...leaf.items, item] })) });
        host.toast(t('It is on every page now. Undo takes it back.'));
        tools();
        return;
      }
      const rest = items.filter((_, index) => index !== chosen);
      if (what === 'remove') { removeChosen(); return; }
      setItems(what === 'front' ? [...rest, item] : [item, ...rest]);
      chosen = what === 'front' ? rest.length : 0;
      draw();
    },
  });
  const form = createForm(host, { change: (source, values, key) => { remember({ ...state, values: { ...state.values, [source]: { ...state.values[source], ...values } } }, `field-${key}`); tools(); } });
  const leaves = createLeaves(host, {
    pages: () => state.pages, picture: pictureOf,
    change: pages => { const here = page(); remember({ ...state, pages }); at = Math.max(0, pages.indexOf(here)); chosen = -1; draw(); },
    open: index => { at = Math.max(0, index); chosen = -1; tab = 'page'; draw(); host.focusElement(tabs.querySelector('[aria-pressed="true"]') || heading); },
    empty: index => { const next = [...state.pages]; next.splice(index, 0, { s: '', at: 0, turn: 0, items: [], size: sizeOf(state.pages[Math.max(0, index - 1)]) }); remember({ ...state, pages: next }); draw(); },
    add: index => { void addPdf(index); },
  });

  /** Let somebody choose files and wait for the choice. @param {string} heading_ @param {string[]} kinds */
  const askFiles = async (heading_, kinds) => {
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let files = [];
    const go = button({ label: t('Insert'), kind: 'primary', disabled: true, onClick: () => { files = field.files(); dialog.close(); } });
    const field = host.fileField({ kinds, ...(kinds[0] === 'book' && { endings: ['.pdf'] }), changed: list => { go.disabled = !list.length || field.busy(); } });
    const dialog = host.openDialog({ title: heading_, content: [field.element, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void field.load();
    await dialog.closed;
    return files.map(({ ref }) => ref);
  };
  /** @param {number} index */
  const addPdf = async index => {
    const files = await askFiles(t('Add a PDF'), ['book']);
    if (!files.length || !(await saver.flush())) return;
    const now = visit;
    await host.attempt(async () => {
      const { job } = await host.api('paper/add', { id: saved.id, files });
      await making.follow(job, t('Add a PDF'), (done, close) => {
        /** @type {Source[]} */
        const fresh = done.result.sources;
        queueMicrotask(() => {
          close();
          if (now !== visit) return;
          saved = { ...saved, sources: [...saved.sources, ...fresh.filter(source => !sources().has(source.id))] };
          const next = [...state.pages];
          next.splice(index, 0, ...fresh.flatMap(source => source.sizes.map((_, place) => ({ s: source.id, at: place, turn: 0, items: [] }))));
          remember({ ...state, pages: next });
          draw();
        });
        return [];
      });
    });
  };
  const addText = () => { const wide = Math.min(240, sizeOf(page())[0] * 0.6); put(middle({ k: 'text', text: t('Text'), size: 14, face: 'sans', c: '1c1f1e', w: wide, h: 19 })); panel.write(); };
  const addPictures = async () => {
    const files = await askFiles(t('Pictures'), ['image']);
    if (!files.length) return;
    const now = visit;
    await host.attempt(async () => {
      const { pictures } = await host.api('pictures', { files });
      if (now !== visit) return;
      const [wide, high] = sizeOf(page());
      for (const { id, w, h: tall } of pictures) { const scale = Math.min(1, wide * 0.5 / w, high * 0.5 / tall); put(middle({ k: 'image', src: id, w: round(Math.max(6, w * scale)), h: round(Math.max(6, tall * scale)) })); }
    });
  };
  const addSignature = async () => {
    const item = await askSignature(host);
    if (!item) return;
    const scale = Math.min(180 / item.w, 90 / item.h);
    put(middle({ ...item, w: round(item.w * scale), h: round(item.h * scale), width: Math.max(0.5, round((item.width || 5) * scale)) }));
  };
  const addShape = async () => {
    const f = await host.choose(t('Shape'), [{ value: 'rect', label: t('Rectangle'), icon: 'square' }, { value: 'oval', label: t('Circle'), icon: 'circle' }, { value: 'line', label: t('Line'), icon: 'minus' }, { value: 'arrow', label: t('Arrow'), icon: 'arrow-right' }]);
    if (f) put(middle({ k: 'shape', f: /** @type {Item['f']} */ (f), c: 'b3362b', width: 2, w: 140, h: f === 'line' || f === 'arrow' ? 16 : 90 }));
  };
  /** @param {'ink' | 'mark'} next */
  const toggle = next => { mode = mode === next ? '' : next; started = 0; chosen = -1; use(); draw(); };
  const use = () => stage.use(mode, mode === 'mark' ? { c: marker, width: 1 } : pen);

  // --- The page ---

  const heading = h('input', { class: 'input docs-title', type: 'text', maxLength: 200, 'aria-label': t('Title'), placeholder: t('Title'), autocomplete: 'off', on: { input: () => { title = heading.value; saver.changed(); } } });
  const file = button({ label: t('Save as PDF'), icon: 'download', kind: 'primary', onClick: async () => { if (await saver.flush()) await making.make({ paper: saved.id }); } });
  const menu = button({ label: t('More'), icon: 'ellipsis', iconOnly: true, onClick: async () => {
    const what = await host.choose(name(), [{ value: 'folder', label: t('Folder'), note: folder || t('No folder'), icon: 'folder' }, { value: 'remove', label: t('Delete'), icon: 'trash', danger: true }]);
    if (what === 'folder') { const next = await askFolder(host, folders(), folder); if (next !== undefined) { folder = next; saver.changed(); } }
    if (what !== 'remove' || !(await host.ask({ title: t`Delete “${name()}”?`, text: t('This cannot be undone. The PDF from which you made it stays where it is.'), confirm: t('Delete') }))) return;
    saver.use(false);
    active = false;
    if (await host.attempt(() => host.api('remove', { papers: [saved.id] }))) leave(); else { active = true; saver.use(true); }
  } });
  const tabs = h('div', { class: 'choice', role: 'group', 'aria-label': t('What to show') }, [['page', t('One page')], ['pages', t('All pages')]].map(([value, label]) => h('button', { type: 'button', 'aria-pressed': 'false', data: { tab: value }, on: { click: () => { tab = value; draw(); } } }, label)));
  const undo = button({ label: t('Undo'), icon: 'undo-2', iconOnly: true, kind: 'quiet', onClick: () => step(past, future) });
  const redo = button({ label: t('Redo'), icon: 'redo-2', iconOnly: true, kind: 'quiet', onClick: () => step(future, past) });
  const add = [button({ label: t('Text'), icon: 'type', kind: 'quiet', onClick: addText }), button({ label: t('Picture'), icon: 'image', kind: 'quiet', onClick: () => { void addPictures(); } }), button({ label: t('Signature'), icon: 'signature', kind: 'quiet', onClick: () => { void addSignature(); } })];
  const ink = button({ label: t('Draw'), icon: 'pencil', kind: 'quiet', pressed: false, onClick: () => toggle('ink') });
  const mark = button({ label: t('Highlight'), icon: 'highlighter', kind: 'quiet', pressed: false, onClick: () => toggle('mark') });
  const before = button({ label: t('Previous page'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', onClick: () => turn(-1) });
  const after = button({ label: t('Next page'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => turn(1) });
  const number = h('span', { class: 'docs-where', role: 'status' });
  const bar = h('div', { class: 'docs-bar' }, h('div', { class: 'docs-tools', role: 'group', 'aria-label': t('What to add') }, undo, redo, add, ink, mark, button({ label: t('Shape'), icon: 'shapes', kind: 'quiet', onClick: () => { void addShape(); } })));
  const foot = h('div', { class: 'row docs-steps' }, h('div', { class: 'docs-pair' }, before, number, after), h('div', { class: 'docs-pair' }, button({ label: t('Smaller'), icon: 'zoom-out', iconOnly: true, kind: 'quiet', onClick: () => stage.closer(-1) }), button({ label: t('Larger'), icon: 'zoom-in', iconOnly: true, kind: 'quiet', onClick: () => stage.closer(1) })));
  const beside = h('aside', { class: 'card stack fill docs-side', 'aria-label': t('Selection') });
  const single = h('div', { class: 'stack fill' }, bar, h('div', { class: 'docs-work' }, h('div', { class: 'stack fill docs-view' }, foot, stage.element), beside));
  const element = h('div', { class: 'docs-document stack fill' }, h('h1', { class: 'hidden-label' }, t('PDF')), h('div', { class: 'docs-head' }, button({ label: t('All documents'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave }), heading, h('div', { class: 'row docs-actions' }, file, menu)), tabs, single, leaves.element, h('div', { class: 'docs-foot' }, saver.status));
  element.addEventListener('keydown', event => {
    if (host.isTextField(/** @type {HTMLElement} */ (event.target)) || event.altKey) return;
    const key = event.key.toLowerCase();
    if ((event.ctrlKey || event.metaKey) && (key === 'z' || key === 'y')) { event.preventDefault(); if (key === 'y' || event.shiftKey) step(future, past); else step(past, future); }
    else if ((key === 'delete' || key === 'backspace') && chosen >= 0 && stage.element.contains(document.activeElement)) { event.preventDefault(); removeChosen(); }
  });
  const removeChosen = () => { setItems(page().items.filter((_, index) => index !== chosen)); chosen = -1; draw(); host.focusElement(add[0]); };

  /** @param {number} way */
  const turn = way => { at = Math.max(0, Math.min(state.pages.length - 1, at + way)); chosen = -1; started = 0; draw(); if ((way < 0 ? before : after).disabled) host.focusElement(way < 0 ? after : before); };
  const tools = () => {
    undo.disabled = !past.length;
    redo.disabled = !future.length;
    before.disabled = at === 0;
    after.disabled = at >= state.pages.length - 1;
    fill(number, t`Page ${at + 1} of ${state.pages.length}`);
    ink.setAttribute('aria-pressed', String(mode === 'ink'));
    mark.setAttribute('aria-pressed', String(mode === 'mark'));
  };
  const show = () => { const leaf = page(); stage.show({ picture: pictureOf(leaf, 'large'), name: t`Page ${at + 1}`, size: sizeOf(leaf), turn: leaf.turn, items: leaf.items }, chosen); };
  let beginning = '';
  const side = () => {
    const leaf = page();
    const item = leaf.items[chosen];
    panel.show(item, `${visit}-${at}-${chosen}`);
    if (item) { beginning = ''; if (beside.firstChild !== panel.element) fill(beside, panel.element); return; }
    if (mode) {
      if (beginning === mode) return;
      beginning = mode;
      fill(beside, h('h2', {}, mode === 'ink' ? t('Draw') : t('Highlight')), h('p', { class: 'soft' }, mode === 'ink' ? t('Draw on the page. Press “Draw” again when you are done.') : t('Pull a box over what matters. Press “Highlight” again when you are done.')),
        mode === 'ink' ? [swatches(host, { label: t('Colour'), value: pen.c, changed: c => { pen = { ...pen, c }; use(); } }), host.sliderField({ label: t('Thickness'), min: 1, max: 24, value: pen.width, usual: 2, changed: width => { pen = { ...pen, width }; use(); } }).element]
          : [swatches(host, { label: t('Colour'), colours: MARKS, value: marker, changed: c => { marker = c; use(); } }), h('div', {}, button({ label: t('Put one in the middle'), icon: 'highlighter', onClick: () => { mode = ''; use(); put(middle({ k: 'mark', c: marker, w: 160, h: 18 })); } }))]);
      return;
    }
    beginning = '';
    const now = visit;
    const place = at;
    form.show(leaf, !!sources().get(leaf.s)?.form, state.values[leaf.s] || {}, stage.fields).then(has => {
      if (now !== visit || place !== at || chosen >= 0 || mode) return;
      if (has) { if (beside.firstChild !== form.element) fill(beside, form.element); }
      else fill(beside, h('h2', {}, t('This page')), h('p', { class: 'soft' }, t('Put texts, pictures, signatures and marks onto the page with the buttons above. Press something on the page to change it.')), h('p', { class: 'soft small' }, t('A filled box covers what is below, but does not remove it from the file. To remove confidential content permanently, save pictures of the pages in the tool for PDFs.')));
    }).catch(error => { host.toast(host.explain(error), { problem: true }); });
  };
  /** @param {boolean} [again] whether the fields of a form have to be made again */
  const draw = again => {
    at = Math.max(0, Math.min(at, state.pages.length - 1));
    for (const item of tabs.children) { item.setAttribute('aria-pressed', String(/** @type {HTMLElement} */ (item).dataset.tab === tab)); }
    single.hidden = tab !== 'page';
    leaves.element.hidden = tab !== 'pages';
    tools();
    if (tab === 'pages') { leaves.update(); return; }
    show();
    if (again && form.element.contains(document.activeElement)) host.focusElement(undo.disabled ? redo : undo);
    side();
  };

  /** @param {Paper} next */
  const take = next => {
    visit += 1;
    saved = next;
    ({ title, folder } = next);
    heading.value = title;
    state = { pages: next.pages, values: next.values };
    clean = state;
    [past, future] = [[], []];
    chosen = -1;
    mode = '';
    beginning = '';
    use();
    form.forget();
    leaves.reset();
    draw();
  };
  host.onChange(async () => {
    if (!active || saver.busy() || dirty()) return;
    const { id } = saved;
    try {
      const next = (await host.api(`paper?id=${id}`)).paper;
      if (active && saved.id === id && next.version > saved.version && !saver.busy() && !dirty()) take(next);
    } catch (error) { if (/** @type {{ code?: string }} */ (error).code === 'gone' && active && saved.id === id) { active = false; host.toast(t('This PDF was deleted on another device.')); leave(); } }
  });

  return {
    element,
    active: () => active,
    /** @param {number} id */
    open: async id => {
      if (active && id === saved.id) return;
      // Until it is there, nobody can press something that would be forgotten.
      element.hidden = true;
      const next = (await host.api(`paper?id=${id}`)).paper;
      element.hidden = false;
      active = true;
      saver.use(true);
      at = 0;
      tab = 'page';
      take(next);
      host.focusElement(add[0]);
      if (next.sources.some((/** @type {Source} */ source) => source.form)) host.toast(t('This PDF has a form. Its fields are next to the page.'));
    },
    leave: async () => {
      if (!active) return;
      await saver.flush();
      active = false;
      visit += 1;
      saver.use(false);
    },
  };
}

/** Two drawings become one. @param {Item} a @param {Item} b @returns {Item} */
function joined(a, b) {
  const [x, y] = [Math.min(a.x, b.x), Math.min(a.y, b.y)];
  const [w, h] = [Math.max(a.x + a.w, b.x + b.w) - x, Math.max(a.y + a.h, b.y + b.h) - y];
  const part = (/** @type {number} */ value) => Math.round(value * 10000) / 10000;
  const lines = [a, b].flatMap(item => (item.lines || []).map(line => line.map(([px, py]) => /** @type {Point} */ ([part((item.x + px * item.w - x) / w), part((item.y + py * item.h - y) / h)]))));
  return { ...a, x: round(x), y: round(y), w: round(w), h: round(h), lines };
}
