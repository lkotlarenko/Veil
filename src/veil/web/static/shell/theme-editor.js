/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes a theme. The easy way needs a base and one colour. Whoever wants more opens the fine-tuning. All of Veil shows the result at once.

import { sliderField } from '../components/slider-field.js';
import { onAction } from '../input/actions.js';
import { focusElement } from '../input/focus.js';
import { colourField } from '../kit/colour.js';
import { COLOUR_NAMES } from '../kit/colour-names.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { number, t, woven } from '../kit/i18n.js';
import { tryTheme } from '../kit/prefs.js';
import { ACCENTS, BASES, CORNERS, fromRecipe, recipeOf } from '../kit/theme-recipe.js';
import { corrected, derive, propertiesOf } from '../kit/theme.js';
import { section } from './settings-parts.js';

/** @typedef {import('../kit/theme.js').Theme} Theme */
/** @typedef {import('../kit/theme-recipe.js').Recipe} Recipe */

/** The parts, what they are for, and which of the measured pairs belong to them. */
const PARTS = /** @type {const} */ ([
  ['accent', t('Accent'), t('Buttons, links and what is selected.'), [3, 4, 6]], ['surface', t('Background'), t('Behind everything. It also decides whether the theme is light or dark.'), [0]],
  ['raised', t('Cards'), t('What lies on the background, such as cards and dialogs.'), [1, 5]], ['text', t('Text'), t('Everything you read.'), [0, 1, 2]],
]);
const MOST = 21; // The contrast between black and white.

/** Paint a small piece of the page with a theme. @param {HTMLElement} element @param {Theme} theme */
export function paint(element, theme) {
  for (const [name, value] of Object.entries(propertiesOf(theme).values)) element.style.setProperty(name, value);
}

/** A small Veil in which everything can be pressed, and nothing happens. */
function sample() {
  /** Choose one of several. @param {HTMLButtonElement[]} buttons @param {string} name @param {string} value */
  const oneOf = (buttons, name, value) => buttons.forEach(item => item.addEventListener('click', () => { for (const other of buttons) other.setAttribute(name, other === item ? value : 'false'); }));
  const places = /** @type {[string, string][]} */ ([['house', t('Home')], ['images', t('Gallery')], ['notebook-pen', t('Notes')]]).map(([sign, name], at) =>
    h('button', { type: 'button', class: 'nav-item', 'aria-current': at ? 'false' : 'page' }, icon(sign), h('span', { class: 'cut' }, name)));
  oneOf(places, 'aria-current', 'page');
  const choices = [t('Week'), t('Month')].map((name, at) => h('button', { type: 'button', 'aria-pressed': at === 0 }, name));
  oneOf(choices, 'aria-pressed', 'true');
  return h('div', { class: 'theme-try', data: { column: '' }, role: 'group', 'aria-label': t('Try it out'), on: { keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && event.target instanceof HTMLInputElement) event.preventDefault(); } } }, h('div', { class: 'theme-bar' }, places), h('div', { class: 'theme-page' },
    h('div', { class: 'card stack fill' }, h('h3', {}, t('This is how it looks')), h('p', {}, woven(t('Normal text, {0} and a {1}.'), h('strong', {}, t('strong text')), h('span', { class: 'like-link' }, t('link')))),
      h('p', { class: 'soft' }, t('Quiet text for details.')), h('p', { class: 'problem' }, t('A problem looks like this.')),
      textField({ label: t('A field'), placeholder: t('Type something') }).element, switchField({ label: t('A switch'), checked: true, onChange: () => {} }).element, h('div', { class: 'choice' }, choices),
      h('div', { class: 'row' }, button({ label: t('Main button'), kind: 'primary' }), button({ label: t('Button') }), button({ label: t('Delete'), kind: 'danger' })))));
}

/**
 * A few colours to choose from. @param {{ label: string, colours: [string, string, string][], value: string, choose: (hex: string) => void }} options the colours are their value, how they look and their name
 */
function swatches({ label, colours, value, choose }) {
  const buttons = colours.map(([hex, look, name]) => {
    const element = h('button', { type: 'button', class: `colour-tag${look ? '' : ' none'}`, 'aria-label': name, title: name, 'aria-pressed': hex === value, on: { click: () => { set(hex); choose(hex); } } }, icon(look ? 'check' : 'x'));
    if (look) element.style.setProperty('--tint', look);
    return element;
  });
  /** @param {string} hex */
  const set = hex => buttons.forEach((item, at) => item.setAttribute('aria-pressed', String(colours[at][0] === hex)));
  return { element: h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('div', { class: 'colour-tags', role: 'group', 'aria-label': label }, buttons)), set };
}

/**
 * @param {Theme} start
 * @param {{ save: (theme: Theme) => Promise<unknown>, cancel: () => void }} done
 */
export function themeEditor(start, { save, cancel }) {
  /** @type {Theme} */
  const theme = { ...start };
  const recipe = recipeOf(theme);
  const name = textField({ label: t('Name'), value: theme.name, maxLength: 40, first: true });
  const facts = h('ul', { class: 'list' });
  const verdict = h('p', { class: 'row', role: 'status' });
  const note = h('div', { class: 'stack stack-tight fill' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  let told = '';
  const show = () => {
    const { pairs, used } = derive(theme);
    tryTheme(theme);
    const state = corrected(theme, used).join();
    /** @param {{ name: string, ratio: number, needed: number }} pair */
    const row = ({ name: what, ratio, needed }) => h('div', { class: 'theme-pair' }, h('span', { class: 'small' }, what), h('span', { class: 'small soft' }, t`${number(Math.round(ratio * 10) / 10)} : 1, needs ${number(needed)} : 1`),
      h('meter', { min: 1, max: MOST, value: ratio, 'aria-label': what }));
    for (const [key, , , which] of PARTS) fill(meters[key], which.map(at => row(pairs[at])));
    fill(facts, pairs.map(pair => h('li', {}, icon('circle-check'), h('span', { class: 'grow' }, pair.name), h('span', { class: 'soft' }, `${number(Math.round(pair.ratio * 10) / 10)} : 1`))));
    if (state === told && verdict.childElementCount) return; // The button stays where it is, so nobody loses the focus.
    told = state;
    const changed = PARTS.filter(([key]) => state.split(',').includes(key));
    fill(verdict, icon(changed.length ? 'info' : 'circle-check'), h('span', { class: 'grow' }, changed.length ? t`Some of your colours would be hard to read: ${changed.map(([, label]) => label.toLowerCase()).join(', ')}. Veil shows them a little lighter or darker.` : t('Everything is easy to read.')));
    fill(note, changed.length > 0 && h('div', {}, button({ label: t('Use the readable colours'), icon: 'wand-sparkles', onClick: () => {
      take(derive(theme).used);
      focusElement(name.input);
    } })));
  };
  /** Show other values everywhere. @param {Theme} next */
  const take = next => {
    Object.assign(theme, next);
    for (const [key] of PARTS) fields[key].set(theme[key]);
    round.set(theme.roundness);
    strong.input.checked = theme.contrast === 'high';
    show();
  };
  const meters = /** @type {Record<'accent' | 'surface' | 'raised' | 'text', HTMLDivElement>} */ (/** @type {Record<string, HTMLDivElement>} */ (Object.fromEntries(PARTS.map(([key]) => [key, h('div', { class: 'stack stack-tight fill' })]))));
  const fields = /** @type {Record<'accent' | 'surface' | 'raised' | 'text', ReturnType<typeof colourField>>} */ (Object.fromEntries(PARTS.map(([key, label, help]) => [key, colourField({ label, help, value: theme[key], changed: hex => { theme[key] = hex; show(); } })])));
  const round = sliderField({ label: t('Round corners'), min: 0, max: 200, step: 5, value: theme.roundness, usual: 100, text: value => `${number(value)} %`, changed: value => { theme.roundness = value; show(); } });
  const strong = switchField({ label: t('Extra strong contrast'), help: t('Darker or lighter text and clear borders, for tired eyes and bright rooms.'), checked: theme.contrast === 'high', onChange: on => { theme.contrast = on ? 'high' : 'normal'; show(); } });

  // --- The easy way. Each choice makes the whole theme anew, except for the first look at one that is there already. ---

  /** @param {Partial<Recipe>} change */
  const cook = change => { Object.assign(recipe, change); take(fromRecipe(recipe, theme.name, { density: theme.density })); };
  const own = /** @type {[string, string, string][]} */ (Object.entries(ACCENTS).map(([key, hex]) => [hex, hex, COLOUR_NAMES[key]]));
  const accents = swatches({ label: t('Main colour'), colours: own, value: recipe.accent, choose: accent => { mine.set(accent); cook({ accent }); } });
  const mine = colourField({ label: t('Another main colour'), help: t('Any colour you like.'), value: recipe.accent, changed: accent => { accents.set(accent); cook({ accent }); } });
  const tints = swatches({ label: t('A touch of colour in the background'), colours: [['', '', t('None')], ...own], value: recipe.tint, choose: tint => cook({ tint }) });
  const bases = Object.entries(BASES).map(([key, { name: label }]) => {
    const look = h('span', { class: 'theme-sample' }, h('span', { class: 'theme-card' }, h('span', { class: 'theme-word' }, t('Aa')), h('span', { class: 'theme-dot' })));
    paint(look, fromRecipe({ ...recipe, base: /** @type {Recipe['base']} */ (key), tint: '', feel: 'normal' }, ''));
    const element = h('button', { type: 'button', class: 'theme-tile', 'aria-pressed': key === recipe.base, on: { click: () => {
      for (const other of bases) other.setAttribute('aria-pressed', String(other === element));
      cook({ base: /** @type {Recipe['base']} */ (key) });
    } } }, h('span', { class: 'theme-samples', 'aria-hidden': 'true' }, look), h('span', { class: 'theme-name' }, icon('circle-check'), label));
    return element;
  });

  const easy = h('div', { class: 'stack fill', data: { column: '' } }, name.element,
    h('div', { class: 'field' }, h('span', { class: 'label' }, t('Start with')), h('div', { class: 'theme-bases', role: 'group', 'aria-label': t('Start with') }, bases)),
    accents.element, mine.element, tints.element,
    choiceField({ label: t('Corners'), options: CORNERS.map(([value, label]) => [String(value), label]), value: String(recipe.corners), onChange: value => { recipe.corners = Number(value); round.set(recipe.corners); theme.roundness = recipe.corners; show(); } }),
    choiceField({ label: t('Contrast'), options: [['soft', t('Soft')], ['normal', t('Normal')], ['strong', t('Strong')]], value: recipe.feel, onChange: feel => cook({ feel: /** @type {Recipe['feel']} */ (feel) }) }));
  const fine = h('details', { class: 'fine-tune' }, h('summary', {}, t('Fine-tune')), h('div', { class: 'stack fill' }, h('p', { class: 'soft small' }, t('Set every colour yourself. The bars show how well something can be read. A choice above sets the colours again.')),
    PARTS.map(([key]) => { fields[key].element.lastElementChild?.append(meters[key]); return fields[key].element; }), round.element,
    choiceField({ label: t('Space between things'), options: [['comfortable', t('Comfortable')], ['compact', t('Compact')]], value: theme.density, onChange: value => { theme.density = /** @type {Theme['density']} */ (value); show(); } }), strong.element,
    h('details', {}, h('summary', {}, t('How readable is it?')), h('p', { class: 'soft small' }, t('Text needs at least 4.5 : 1, borders 3 : 1.')), facts)));
  const form = h('form', { class: 'theme-editor', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    fill(problem);
    try { await save({ ...theme, name: name.input.value.trim() }); } catch (error) { fill(problem, explain(error)); }
  } } }, easy, sample(), h('div', { class: 'stack fill', data: { column: '' } }, fine, verdict, note, problem, h('div', { class: 'row' }, button({ label: t('Save theme'), type: 'submit', kind: 'primary' }), button({ label: t('Cancel'), onClick: cancel }))));
  const element = section(t('Your theme'), 'palette', h('div', { class: 'theme-room' }, form));
  onAction(element, ({ action }) => { if (action !== 'back') return false; cancel(); return true; });
  show();
  return element;
}
