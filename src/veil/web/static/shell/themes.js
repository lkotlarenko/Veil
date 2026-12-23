/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The themes in the settings: choose one, or make your own while Veil shows it at once.

import { sliderField } from '../components/slider-field.js';
import { onAction } from '../input/actions.js';
import { focusElement } from '../input/focus.js';
import { api } from '../kit/api.js';
import { colourField } from '../kit/colour.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { OWN, prefs, setPrefs, tryTheme } from '../kit/prefs.js';
import { PRESETS, corrected, derive, propertiesOf } from '../kit/theme.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {import('../kit/theme.js').Theme} Theme */
/** @typedef {{ id: string, theme: Theme }} OwnTheme */

const MAX_FILE = 16 * 1024;
const PARTS = /** @type {const} */ ([
  ['accent', 'Accent', 'Buttons, links and what is selected.'], ['surface', 'Background', 'Behind everything. It also decides whether the theme is light or dark.'],
  ['raised', 'Cards', 'What lies on the background, such as cards and dialogs.'], ['text', 'Text', 'Everything you read.'],
]);

/** An own theme may have been changed or deleted on another device. */
export async function refreshTheme() {
  if (!prefs.theme.startsWith(OWN)) return;
  const { themes } = await api('/api/themes');
  useOwn(themes);
}

/** @param {OwnTheme[]} themes */
function useOwn(themes) {
  if (!prefs.theme.startsWith(OWN)) return;
  const found = themes.find(item => OWN + item.id === prefs.theme);
  setPrefs(found ? { look: found.theme } : { theme: 'system', look: null });
}

/** Paint a small piece of the page with a theme. @param {HTMLElement} element @param {Theme} theme */
function paint(element, theme) {
  for (const [name, value] of Object.entries(propertiesOf(theme).values)) element.style.setProperty(name, value);
}

/** @param {string} key @param {string} name @param {Theme[]} looks one, or two for light and dark */
function tile(key, name, looks) {
  const samples = looks.map(look => {
    const sample = h('span', { class: 'theme-sample' }, h('span', { class: 'theme-card' }, h('span', { class: 'theme-word' }, 'Aa'), h('span', { class: 'theme-dot' })));
    paint(sample, look);
    return sample;
  });
  return h('button', { type: 'button', class: 'theme-tile', 'aria-pressed': prefs.theme === key, data: { theme: key } },
    h('span', { class: 'theme-samples', 'aria-hidden': 'true' }, samples), h('span', { class: 'theme-name' }, icon('circle-check'), name));
}

/** Things to look at while the colours change. Nobody can press them. */
function sample() {
  const element = h('div', { class: 'card stack fill', 'aria-hidden': 'true' }, h('h3', {}, 'This is how it looks'), h('p', {}, 'Normal text, ', h('strong', {}, 'strong text'), ' and a ', h('a', { href: '#' }, 'link'), '.'),
    h('p', { class: 'soft' }, 'Quiet text for details.'), h('p', { class: 'problem' }, 'A problem looks like this.'),
    h('div', { class: 'row' }, button({ label: 'Main button', kind: 'primary' }), button({ label: 'Button' }), button({ label: 'Delete', kind: 'danger' })),
    h('div', { class: 'choice' }, h('button', { type: 'button', 'aria-pressed': 'true' }, 'Chosen'), h('button', { type: 'button' }, 'Other')));
  element.inert = true;
  return element;
}

/**
 * @param {Theme} start
 * @param {{ save: (theme: Theme) => Promise<unknown>, cancel: () => void }} done
 */
function editor(start, { save, cancel }) {
  /** @type {Theme} */
  const theme = { ...start };
  const name = textField({ label: 'Name', value: theme.name, maxLength: 40, first: true });
  const facts = h('ul', { class: 'list' });
  const verdict = h('p', { class: 'row', role: 'status' });
  const note = h('div', { class: 'stack stack-tight fill' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  let told = '';
  const show = () => {
    const { pairs, used } = derive(theme);
    tryTheme(theme);
    fill(facts, pairs.map(pair => h('li', {}, icon('circle-check'), h('span', { class: 'grow' }, pair.name), h('span', { class: 'soft' }, `${pair.ratio.toFixed(1)} : 1`))));
    const changed = corrected(theme, used);
    const state = changed.join();
    if (state === told && told !== '') return; // The button stays where it is, so nobody loses the focus.
    told = state;
    fill(verdict, icon(changed.length ? 'info' : 'circle-check'), h('span', { class: 'grow' }, changed.length ? `Some of your colours would be hard to read: ${PARTS.filter(([key]) => changed.includes(key)).map(([, label]) => label.toLowerCase()).join(', ')}. Veil shows them a little lighter or darker.` : 'Everything is easy to read.'));
    fill(note, changed.length > 0 && h('div', {}, button({ label: 'Use the readable colours', icon: 'wand-sparkles', onClick: () => {
      const better = derive(theme).used;
      for (const [key] of PARTS) { theme[key] = better[key]; fields[key].set(better[key]); }
      show();
      focusElement(name.input);
    } })));
  };
  const fields = /** @type {Record<'accent' | 'surface' | 'raised' | 'text', ReturnType<typeof colourField>>} */ (Object.fromEntries(PARTS.map(([key, label, help]) => [key, colourField({ label, help, value: theme[key], changed: hex => { theme[key] = hex; show(); } })])));
  const element = section('Your theme', 'palette', h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
    event.preventDefault();
    fill(problem);
    try { await save({ ...theme, name: name.input.value.trim() }); } catch (error) { fill(problem, explain(error)); }
  } } }, name.element, sample(), verdict, note, PARTS.map(([key]) => fields[key].element),
  sliderField({ label: 'Round corners', min: 0, max: 200, step: 5, value: theme.roundness, usual: 100, text: value => `${value} %`, changed: value => { theme.roundness = value; show(); } }).element,
  choiceField({ label: 'Space between things', options: [['comfortable', 'Comfortable'], ['compact', 'Compact']], value: theme.density, onChange: value => { theme.density = value; show(); } }),
  switchField({ label: 'Extra strong contrast', help: 'Darker or lighter text and clear borders, for tired eyes and bright rooms.', checked: theme.contrast === 'high', onChange: on => { theme.contrast = on ? 'high' : 'normal'; show(); } }).element,
  h('details', {}, h('summary', {}, 'How readable is it?'), h('p', { class: 'soft small' }, 'Text needs at least 4.5 : 1, borders 3 : 1.'), facts),
  problem, h('div', { class: 'row' }, button({ label: 'Save theme', type: 'submit', kind: 'primary' }), button({ label: 'Cancel', onClick: cancel }))));
  onAction(element, ({ action }) => { if (action !== 'back') return false; cancel(); return true; });
  show();
  return element;
}

/** @param {Theme} theme @param {{ format: string, format_version: number }} about */
function saveFile(theme, { format, format_version: version }) {
  const address = URL.createObjectURL(new Blob([JSON.stringify({ format, version, theme }, null, 2)], { type: 'application/json' }));
  h('a', { href: address, download: `${theme.name}.veil-theme.json` }).click();
  setTimeout(() => URL.revokeObjectURL(address), 10000);
}

export function themeStudio() {
  const place = h('div', { class: 'settings-part' });
  /** @type {OwnTheme[]} */
  let own = [];
  let about = { format: '', format_version: 0 };
  let editing = false;

  /** @param {{ themes: OwnTheme[], format: string, format_version: number }} reply */
  const take = reply => { own = reply.themes; about = reply; useOwn(own); };
  const current = () => own.find(item => OWN + item.id === prefs.theme);
  const shownTheme = () => current()?.theme || PRESETS[prefs.theme] || PRESETS[document.documentElement.dataset.theme || 'light'];

  /** @param {string} key */
  const choose = key => {
    setPrefs({ theme: key, look: own.find(item => OWN + item.id === key)?.theme || null });
    draw();
    /** @type {HTMLElement | null} */ (place.querySelector(`[data-theme="${key}"]`))?.focus();
  };

  /** @param {Theme} start @param {string} [id] of the own theme that is changed */
  const edit = (start, id = '') => {
    editing = true;
    const close = () => { editing = false; tryTheme(null); };
    const element = editor(start, {
      cancel: () => { close(); draw(); /** @type {HTMLElement | null} */ (place.querySelector('[aria-pressed="true"]'))?.focus(); },
      save: async theme => {
        const reply = await api('/api/themes', { theme, id });
        close();
        take(reply);
        choose(OWN + reply.id);
        toast('Your theme is saved. All your devices can use it.');
      },
    });
    fill(place, element);
    /** @type {HTMLElement | null} */ (element.querySelector('[data-first]'))?.focus();
    scrollTo(0, 0);
  };

  const file = h('input', { type: 'file', accept: '.json,application/json', hidden: true, 'aria-label': 'Theme file', on: { change: () => { void attempt(async () => {
    const [chosen] = file.files || [];
    file.value = '';
    if (!chosen) return;
    let content = null;
    try { content = chosen.size <= MAX_FILE ? JSON.parse(await chosen.text()) : null; } catch { /* Veil says what is wrong. */ }
    const reply = await api('/api/themes/import', { file: content });
    take(reply);
    choose(OWN + reply.id);
  }); } } });

  const draw = () => {
    if (editing) return;
    const mine = current();
    const base = shownTheme();
    const tiles = h('div', { class: 'themes', role: 'group', 'aria-label': 'Themes', on: { click: (/** @type {MouseEvent} */ event) => {
      const chosen = /** @type {HTMLElement} */ (event.target).closest('button')?.dataset.theme;
      if (chosen) choose(chosen);
    } } }, tile('system', 'Like this device', [PRESETS.light, PRESETS.dark]), Object.entries(PRESETS).map(([key, theme]) => tile(key, theme.name, [theme])));
    const mineTiles = own.length > 0 && h('div', { class: 'themes', role: 'group', 'aria-label': 'Your themes', on: { click: (/** @type {MouseEvent} */ event) => {
      const chosen = /** @type {HTMLElement} */ (event.target).closest('button')?.dataset.theme;
      if (chosen) choose(chosen);
    } } }, own.map(item => tile(OWN + item.id, item.theme.name, [item.theme])));
    fill(place, section('Theme', 'palette', tiles, own.length > 0 && h('h3', {}, 'Your themes'), mineTiles,
      mine && h('div', { class: 'row' },
        button({ label: `Change ${mine.theme.name}`, icon: 'pencil', onClick: () => edit(mine.theme, mine.id) }),
        button({ label: 'Copy', icon: 'copy', onClick: () => edit({ ...mine.theme, name: `${mine.theme.name} 2`.slice(0, 40) }) }),
        button({ label: 'Save as a file', icon: 'download', onClick: () => saveFile(mine.theme, about) }),
        button({ label: 'Delete', icon: 'trash', kind: 'danger', onClick: () => { void attempt(async () => {
          if (!await ask({ title: `Delete ${mine.theme.name}?`, text: 'Devices that use this theme go back to the usual colours.', confirm: 'Delete' })) return;
          take(await api('/api/themes/remove', { id: mine.id }));
          choose('system');
        }); } })),
      h('div', { class: 'row' }, button({ label: 'Make your own theme', icon: 'plus', kind: 'primary', onClick: () => edit({ ...base, name: '' }) }),
        button({ label: 'Open a theme file', icon: 'folder', onClick: () => file.click() }), file),
      h('p', { class: 'soft small' }, 'The choice applies only to this device. The themes you make are there on all your devices.')));
  };
  const load = () => attempt(async () => { take(await api('/api/themes')); draw(); });
  draw();
  void load();
  const stop = onNews('themes', () => { void load(); });
  return { element: place, stop: () => { stop(); if (editing) tryTheme(null); } };
}
