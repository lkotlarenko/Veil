/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The sections next to the picture. Each has an element and learns about every change.

import { sentences, t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { followsPreset, HUES, presetValues, same } from './edits.js';
import { createRow } from './row.js';

/**
 * ``set`` changes the pictures that are meant. ``moving`` tells which frame of a moving picture is shown. ``name`` joins quick changes of the same kind into one step.
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Slider} Slider
 * @typedef {import('./edits.js').Mark} Mark
 * @typedef {import('./edits.js').Hue} Hue
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: string, name: string, recipe: Partial<Recipe>, own: boolean }} Preset
 * @typedef {{ host: Host, recipe: () => Recipe, file: () => string, format: () => string, moving?: () => number, set: (values: Partial<Recipe>, name?: string) => void }} Editor
 * @typedef {{ element: HTMLElement, update: (recipe: Recipe) => void }} Section
 */

/** @type {[Slider, string, number][]} */
const MAIN = [['exposure', t('Brightness'), -100], ['contrast', t('Contrast'), -100], ['warmth', t('Temperature'), -100], ['tint', t('Tint'), -100], ['saturation', t('Saturation'), -100]];
/** @type {[Slider, string, number][]} */
const MORE = [['highlights', t('Highlights'), -100], ['shadows', t('Shadows'), -100], ['fade', t('Fade'), 0], ['vibrance', t('Vibrance'), -100], ['clarity', t('Clarity'), -100], ['structure', t('Structure'), -100], ['sharpen', t('Sharpen'), 0]];
/** @type {[Slider, string, number][]} */
const LOOK = [['vignette', t('Vignette'), -100], ['grain', t('Film grain'), 0]];
const TONES = [t('Hue'), t('Saturation'), t('Brightness')];
/** @type {[string, string, [number, number] | null][]} */
const RATIOS = [['free', t('Free'), null], ['1:1', '1:1', [1, 1]], ['4:5', '4:5', [4, 5]], ['16:9', '16:9', [16, 9]], ['9:16', '9:16', [9, 16]], ['4:3', '4:3', [4, 3]]];
const PLACES = ['top-left', 'top-centre', 'top-right', 'middle-left', 'middle-centre', 'middle-right', 'bottom-left', 'bottom-centre', 'bottom-right'];
const MAX_TEXT = 80;
const MAX_NAME = 40;

/** @param {number} value */
const signed = value => (value > 0 ? `+${value}` : String(value));

/**
 * A few options side by side that can also be changed from outside, for example by undo.
 * @template {string} T
 * @param {Host} host
 * @param {{ label: string, options: [T, string][], choose: (value: T) => void, className?: string }} options
 */
export function choices({ h }, { label, options, choose, className = 'choice' }) {
  const buttons = options.map(([key, text]) => h('button', { type: 'button', 'aria-pressed': 'false', 'aria-label': text, data: { key }, on: { click: () => choose(key) } }, className === 'choice' && text));
  return {
    element: h('div', { class: 'field wide' }, h('span', { class: 'label' }, label), h('div', { class: className, role: 'group', 'aria-label': label }, buttons)),
    /** @param {string} value */
    set: value => { for (const item of buttons) item.setAttribute('aria-pressed', String(item.dataset.key === value)); },
  };
}

/** @param {Editor} editor @param {[Slider, string, number][]} list */
function sliders({ host, set }, list) {
  const all = list.map(([name, label, min]) => ({ name, field: host.sliderField({ label, min, max: 100, value: 0, text: min ? signed : String, changed: (value, reset) => set({ [name]: value }, reset ? '' : name) }) }));
  return {
    all, elements: all.map(({ field }) => field.element),
    /** @param {Recipe} recipe */
    update: recipe => { for (const { name, field } of all) if (Number(field.input.value) !== recipe[name]) field.set(recipe[name]); },
  };
}

/** One range of colours at a time. @param {Editor} editor @returns {Section} */
function huesPart({ host, set, recipe: now }) {
  const { h } = host;
  /** @type {Hue} */
  let chosen = 'red';
  const buttons = HUES.map(([key, name, angle]) => {
    const dot = h('span', { class: 'ed-hue' });
    dot.style.background = `hsl(${angle} 75% 50%)`; // What it stands for, not a colour of the design.
    return h('button', { type: 'button', 'aria-pressed': 'false', data: { key }, on: { click: () => { chosen = key; update(now()); } } }, dot, h('span', {}, name));
  });
  const fields = TONES.map((label, index) => host.sliderField({ label, min: -100, max: 100, value: 0, text: signed, changed: (value, reset) => {
    const { hues } = now();
    const next = { ...hues, [chosen]: (hues?.[chosen] || [0, 0, 0]).with(index, value) };
    // Always in the same order, and without those that change nothing.
    const kept = HUES.flatMap(([key]) => (next[key]?.some(Boolean) ? [[key, next[key]]] : []));
    set({ hues: kept.length ? Object.fromEntries(kept) : null }, reset ? '' : `hues-${chosen}-${index}`);
  } }));
  /** @param {Recipe} recipe */
  const update = ({ hues }) => {
    buttons.forEach((item, index) => {
      const [key, name] = HUES[index];
      item.setAttribute('aria-pressed', String(key === chosen));
      item.classList.toggle('changed', !!hues?.[key]);
      item.setAttribute('aria-label', hues?.[key] ? t`${name}, changed` : name);
    });
    fields.forEach((field, index) => { const value = hues?.[chosen]?.[index] || 0; if (Number(field.input.value) !== value) field.set(value); });
  };
  return { element: h('div', { class: 'stack fill stack-tight', role: 'group', 'aria-label': t('Individual colours') }, h('div', { class: 'ed-hues', role: 'group', 'aria-label': t('Colour to change') }, buttons), fields.map(field => field.element)), update };
}

/** Light and colours. @param {Editor} editor @returns {Section} */
export function adjustSection(editor) {
  const { host, set } = editor;
  const { h } = host;
  const [main, more] = [sliders(editor, MAIN), sliders(editor, MORE)];
  const hues = huesPart(editor);
  const reset = host.button({ label: t('Reset this section'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => set({ hues: null, ...Object.fromEntries([...main.all, ...more.all].map(({ name }) => [name, 0])) }) });
  return {
    element: h('div', { class: 'stack fill stack-tight' }, main.elements, fold(host, t('Fine adjustments'), ...more.elements), fold(host, t('Individual colours'), hues.element), h('div', {}, reset)),
    update: recipe => { for (const part of [main, more, hues]) part.update(recipe); },
  };
}

/**
 * @param {Editor} editor
 * @param {{ turn: (way: 1 | -1) => void, flip: (upsideDown: boolean) => void, reset: () => void }} actions
 * @returns {Section}
 */
export function cropSection({ host, set, recipe: now, moving }, { turn, flip, reset }) {
  const { h, button } = host;
  const ratio = choices(host, { label: t('Shape'), options: RATIOS.map(([key, text]) => [key, text]), choose: key => {
    const next = RATIOS.find(entry => entry[0] === key)?.[2] || null;
    // Without a fixed shape, the frame stays where it is.
    set(next ? { ratio: next, crop: null } : { ratio: null });
  } });
  const swap = button({ label: t('Swap width and height'), icon: 'replace', onClick: () => { const { ratio: old } = now(); if (old) set({ ratio: [old[1], old[0]], crop: null }); } });
  const straighten = host.sliderField({ label: t('Straighten'), min: -45, max: 45, step: 0.5, value: 0, text: value => `${signed(value)}°`, changed: (value, reset) => set({ angle: value }, reset ? '' : 'angle') });
  return {
    element: h('div', { class: 'stack fill' },
      ratio.element, h('div', {}, swap), straighten.element,
      h('div', { class: 'ed-pairs' },
        button({ label: t('Turn left'), icon: 'rotate-ccw', onClick: () => turn(-1) }), button({ label: t('Turn right'), icon: 'rotate-cw', onClick: () => turn(1) }),
        button({ label: t('Mirror'), icon: 'arrow-left-right', onClick: () => flip(false) }), button({ label: t('Rotate 180°'), icon: 'arrow-up-down', onClick: () => flip(true) })),
      h('p', { class: 'soft small' }, sentences(t('Drag the corners of the frame. With keys or a gamepad: choose a corner, press it, move it with the arrows, and press again.'), moving ? t('The crop counts for the whole moving picture.') : t('The frame always counts for this picture only.'))),
      h('div', {}, button({ label: t('Reset this section'), icon: 'rotate-ccw', kind: 'quiet', onClick: reset }))),
    update: ({ ratio: value, angle }) => {
      const lying = value && [value[1], value[0]];
      ratio.set((RATIOS.find(entry => same(entry[2], value)) || RATIOS.find(entry => same(entry[2], lying)))?.[0] || '');
      swap.disabled = !value || value[0] === value[1];
      if (Number(straighten.input.value) !== angle) straighten.set(angle);
    },
  };
}

/** @param {Editor} editor @returns {Section} */
function markPart({ host, set, recipe: now }) {
  const { h, button, icon } = host;
  /** What was used last, so that nothing has to be entered twice. @type {{ text: Mark, picture: Mark | null }} */
  const last = { text: { kind: 'text', text: '', colour: 'light', place: 'bottom-right', size: 30, opacity: 70 }, picture: null };
  /** The user wants a picture, but has not chosen one yet. */
  let waiting = false;
  /** @param {Partial<Mark>} values @param {string} [name] */
  const change = (values, name) => { const { mark } = now(); if (mark) set({ mark: { ...mark, ...values } }, name); };

  const kind = choices(host, { label: t('Watermark'), options: [['none', t('None')], ['text', t('Text')], ['picture', t('Picture')]], choose: key => {
    waiting = key === 'picture' && !last.picture;
    set({ mark: key === 'text' ? last.text : key === 'picture' ? last.picture : null });
    update(now());
    if (key === 'text') host.focusElement(text.input);
    else if (waiting) host.focusElement(pick);
  } });
  const text = host.textField({ label: t('Text'), maxLength: MAX_TEXT, placeholder: t('For example your name'), autocapitalize: 'sentences', on: { input: () => change({ text: text.input.value }, 'mark-text') } });
  const colour = choices(host, { label: t('Text colour'), options: [['light', t('Light')], ['dark', t('Dark')]], choose: value => change({ colour: value }) });
  const name = h('p', { class: 'row' });
  const pick = button({ label: t('Choose picture'), icon: 'image', onClick: () => { void choosePicture(); } });
  const place = choices(host, { label: t('Position'), className: 'ed-places', options: PLACES.map(key => [key, `${key[0].toUpperCase()}${key.slice(1).replace('-', ' ')}`]), choose: key => change({ place: key }) });
  const size = host.sliderField({ label: t('Size'), min: 5, max: 100, value: 30, usual: 30, text: value => `${value} %`, changed: (value, reset) => change({ size: value }, reset ? '' : 'mark-size') });
  const opacity = host.sliderField({ label: t('Opacity'), min: 5, max: 100, value: 70, usual: 70, text: value => `${value} %`, changed: (value, reset) => change({ opacity: value }, reset ? '' : 'mark-opacity') });
  const textPart = h('div', { class: 'stack fill' }, text.element, colour.element);
  const picturePart = h('div', { class: 'stack fill' }, name, h('div', {}, pick), h('p', { class: 'soft small' }, t('A PNG picture with a transparent background fits best.')));
  const common = h('div', { class: 'stack fill' }, place.element, size.element, opacity.element);

  const choosePicture = async () => {
    const field = host.fileField({ kinds: ['image'], most: 1, changed: files => {
      if (!files.length) return;
      const { place: at, size: wide, opacity: strong } = now().mark || last.text;
      set({ mark: { kind: 'picture', ref: files[0].ref, name: files[0].name, place: at, size: wide, opacity: strong } });
      dialog.close();
    } });
    const dialog = host.openDialog({ title: t('Picture for the watermark'), content: [field.element] });
    dialog.body.classList.add('fill');
    try { await field.load(); } catch (error) { host.toast(host.explain(error), { problem: true }); }
    /** @type {HTMLElement | null} */ (field.element.querySelector('button'))?.focus();
  };

  /** @param {Recipe} recipe */
  const update = ({ mark }) => {
    if (mark) { waiting = false; if (mark.kind === 'text') last.text = mark; else last.picture = mark; }
    kind.set(mark?.kind || (waiting ? 'picture' : 'none'));
    textPart.hidden = mark?.kind !== 'text';
    picturePart.hidden = mark?.kind !== 'picture' && !waiting;
    common.hidden = !mark;
    host.fill(name, mark?.kind === 'picture' && [icon('image'), h('span', { class: 'cut grow' }, mark.name || t('Picture'))]);
    if (!mark) return;
    if (mark.kind === 'text') { if (text.input.value !== mark.text) text.input.value = mark.text || ''; colour.set(mark.colour || ''); }
    place.set(mark.place);
    size.set(mark.size);
    opacity.set(mark.opacity);
  };
  return { element: h('div', { class: 'stack fill' }, kind.element, textPart, picturePart, common), update };
}

/** @param {Editor} editor */
function presetPart(editor) {
  const { host, set, recipe: now, file, format, moving } = editor;
  const { h, button } = host;
  /** @type {Preset[]} */
  let presets = [];
  const find = (/** @type {string} */ key) => presets.find(preset => preset.id === key);
  const row = createRow(host, {
    label: t('Presets'), className: 'ed-looks', path: moving && 'motion/show',
    ask: key => { const preset = find(key); return preset && file() ? { file: file(), recipe: { ...now(), ...presetValues(preset.recipe) }, format: format(), ...(moving && { first: moving() }) } : null; },
    choose: key => { const preset = find(key); if (preset) set(presetValues(preset.recipe)); },
  });
  const own = h('div', { class: 'row' });

  /** @param {string} path @param {Record<string, unknown>} data */
  const send = async (path, data) => { show((await host.api(`presets/${path}`, data)).presets); };
  /** @param {{ title: string, value: string, save: (name: string) => Promise<void> }} options */
  const askName = ({ title, value, save }) => {
    const field = host.textField({ label: t('Name'), value, maxLength: MAX_NAME, first: true, autocapitalize: 'sentences' });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      try { await save(field.input.value); dialog.close(); } catch (error) { host.fill(problem, host.explain(error)); }
    } } }, field.element, problem, h('div', {}, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
  };
  const save = button({ label: t('Save as preset'), icon: 'plus', onClick: () => askName({ title: t('Save as preset'), value: '', save: async name => { await send('create', { name, recipe: now() }); host.toast(t('Preset saved.')); } }) });

  /** @param {Preset[]} next */
  const show = next => {
    presets = next;
    row.set(presets.map(({ id, name }) => ({ key: id, name })));
    update(now());
  };
  /** @param {Recipe} recipe */
  const update = recipe => {
    // Two presets may do the same. Then the user's own one is more interesting, because it can be changed.
    const active = [...presets].reverse().find(preset => followsPreset(recipe, preset.recipe));
    row.mark(key => key === active?.id);
    row.later();
    if (own.dataset.preset === (active?.own ? `${active.id} ${active.name}` : '')) return;
    own.dataset.preset = active?.own ? `${active.id} ${active.name}` : '';
    host.fill(own, active?.own && [
      button({ label: t('Rename'), icon: 'pencil', onClick: () => askName({ title: t`Rename “${active.name}”`, value: active.name, save: name => send('rename', { id: active.id, name }) }) }),
      button({ label: t('Delete'), icon: 'trash', onClick: async () => {
        if (!await host.ask({ title: t`Delete “${active.name}”?`, text: t('Pictures that you made with it stay as they are.'), confirm: t('Delete preset') })) return;
        try { await send('remove', { id: active.id }); } catch (error) { host.toast(host.explain(error), { problem: true }); }
        host.focusElement(save);
      } }),
    ]);
  };
  return { element: h('div', { class: 'stack fill' }, row.element, own, h('div', {}, save), h('p', { class: 'soft small' }, t('A preset keeps light, colours, shape, size and watermark, but not the frame, the notes or the hidden places of a single picture.'))), update, show };
}

/** Presets, and vignette, grain and the watermark behind one line each. @param {Editor} editor */
export function effectsSection(editor) {
  const presets = presetPart(editor);
  const mark = markPart(editor);
  const more = fold(editor.host, t('Watermark'), mark.element);
  const look = sliders(editor, LOOK);
  let had = false;
  return {
    element: editor.host.h('div', { class: 'stack fill' }, presets.element, fold(editor.host, t('Vignette and film grain'), ...look.elements), more), show: presets.show,
    /** @param {Recipe} recipe */
    update: recipe => {
      presets.update(recipe);
      mark.update(recipe);
      look.update(recipe);
      if (recipe.mark && !had) /** @type {HTMLDetailsElement} */ (more).open = true;
      had = !!recipe.mark;
    },
  };
}
