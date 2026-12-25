/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The themes in the settings: choose one, or make your own while Veil shows it at once.

import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { onNews } from '../kit/events.js';
import { t } from '../kit/i18n.js';
import { OWN, prefs, setPrefs, tryTheme } from '../kit/prefs.js';
import { PRESETS } from '../kit/theme.js';
import { attempt, section } from './settings-parts.js';
import { paint, themeEditor } from './theme-editor.js';
import { useOwn } from './theme-now.js';

/** @typedef {import('../kit/theme.js').Theme} Theme */
/** @typedef {{ id: string, theme: Theme }} OwnTheme */

const MAX_FILE = 16 * 1024;
/** @param {string} key @param {string} name @param {Theme[]} looks one, or two for light and dark */
function tile(key, name, looks) {
  const samples = looks.map(look => {
    const sample = h('span', { class: 'theme-sample' }, h('span', { class: 'theme-card' }, h('span', { class: 'theme-word' }, t('Aa')), h('span', { class: 'theme-dot' })));
    paint(sample, look);
    return sample;
  });
  return h('button', { type: 'button', class: 'theme-tile', 'aria-pressed': prefs.theme === key, data: { theme: key } },
    h('span', { class: 'theme-samples', 'aria-hidden': 'true' }, samples), h('span', { class: 'theme-name' }, icon('circle-check'), name));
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
    const element = themeEditor(start, {
      cancel: () => { close(); draw(); /** @type {HTMLElement | null} */ (place.querySelector('[aria-pressed="true"]'))?.focus(); },
      save: async theme => {
        const reply = await api('/api/themes', { theme, id });
        close();
        take(reply);
        choose(OWN + reply.id);
        toast(t('Your theme is saved. All your devices can use it.'));
      },
    });
    fill(place, element);
    /** @type {HTMLElement | null} */ (element.querySelector('[data-first]'))?.focus();
    scrollTo(0, 0);
  };

  const file = h('input', { type: 'file', accept: '.json,application/json', hidden: true, 'aria-label': t('Theme file'), on: { change: () => { void attempt(async () => {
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
    const tiles = h('div', { class: 'themes', role: 'group', 'aria-label': t('Themes'), on: { click: (/** @type {MouseEvent} */ event) => {
      const chosen = /** @type {HTMLElement} */ (event.target).closest('button')?.dataset.theme;
      if (chosen) choose(chosen);
    } } }, tile('system', t('Like this device'), [PRESETS.light, PRESETS.dark]), Object.entries(PRESETS).map(([key, theme]) => tile(key, theme.name, [theme])));
    const mineTiles = own.length > 0 && h('div', { class: 'themes', role: 'group', 'aria-label': t('Your themes'), on: { click: (/** @type {MouseEvent} */ event) => {
      const chosen = /** @type {HTMLElement} */ (event.target).closest('button')?.dataset.theme;
      if (chosen) choose(chosen);
    } } }, own.map(item => tile(OWN + item.id, item.theme.name, [item.theme])));
    fill(place, section(t('Theme'), 'palette', tiles, own.length > 0 && h('h3', {}, t('Your themes')), mineTiles,
      mine && h('div', { class: 'row' },
        button({ label: t`Change ${mine.theme.name}`, icon: 'pencil', onClick: () => edit(mine.theme, mine.id) }),
        button({ label: t('Copy'), icon: 'copy', onClick: () => edit({ ...mine.theme, name: `${mine.theme.name} 2`.slice(0, 40) }) }),
        button({ label: t('Save as a file'), icon: 'download', onClick: () => saveFile(mine.theme, about) }),
        button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: () => { void attempt(async () => {
          if (!await ask({ title: t`Delete ${mine.theme.name}?`, text: t('Devices that use this theme go back to the usual colours.'), confirm: t('Delete') })) return;
          take(await api('/api/themes/remove', { id: mine.id }));
          choose('system');
        }); } })),
      h('div', { class: 'row' }, button({ label: t('Make your own theme'), icon: 'plus', kind: 'primary', onClick: () => edit({ ...base, name: '' }) }),
        button({ label: t('Open a theme file'), icon: 'folder', onClick: () => file.click() }), file),
      h('p', { class: 'soft small' }, t('The choice applies only to this device. The themes you make are there on all your devices.'))));
  };
  const load = () => attempt(async () => { take(await api('/api/themes')); draw(); });
  draw();
  void load();
  const stop = onNews('themes', () => { void load(); });
  return { element: place, stop: () => { stop(); if (editing) tryTheme(null); } };
}
