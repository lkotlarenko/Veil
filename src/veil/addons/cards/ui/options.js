/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How a deck is learned.

import { t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/kit/form.js').Setting} Setting */

/** @param {Partial<Setting>} setting @returns {Setting} */
const setting = setting => ({ name: '', kind: 'text', label: '', help: '', choices: [], minimum: 0, maximum: 9999, presets: [], unit: '', ...setting });

/** The names are those of Options in schedule.py. */
const SETTINGS = [
  setting({ name: 'new', kind: 'number', label: t('New cards a day'), presets: [5, 10, 20, 50], unit: t('cards') }),
  setting({ name: 'reviews', kind: 'number', label: t('Reviews a day'), presets: [50, 100, 200, 500], unit: t('cards') }),
  setting({ name: 'retention', kind: 'number', label: t('Target retention'), minimum: 70, maximum: 97, presets: [80, 85, 90, 95], unit: '%', help: t('More means shorter pauses and more work each day. 90 % suits most people.') }),
  setting({ name: 'steps', label: t('Steps for new cards'), help: t('After “Good”, a new card comes back after these pauses, such as 1m 10m 1d. m means minutes, h hours, d days.') }),
  setting({ name: 'again_steps', label: t('Steps for forgotten cards'), help: t('The pauses after “Again”, before a card goes back to the reviews.') }),
  setting({ name: 'longest', kind: 'number', label: t('Maximum interval'), minimum: 1, maximum: 36500, presets: [180, 365, 36500], unit: t('days') }),
  setting({ name: 'random_order', kind: 'switch', label: t('New cards in random order'), help: t('Otherwise they come in the order in which they were added.') }),
  setting({ name: 'bury', kind: 'switch', label: t('One card of a note a day'), help: t('The other cards of the same note wait until tomorrow, so that one does not give away the other.') }),
  setting({ name: 'leech', kind: 'number', label: t('Difficult cards'), maximum: 99, presets: [4, 8, 16], unit: t('times'), help: t('After a card was forgotten this often, it gets the tag “leech”. With 0, that never happens.') }),
  setting({ name: 'leech_stops', kind: 'switch', label: t('Suspend difficult cards'), help: t('They stop coming until you allow it again, for example after you wrote them in a better way.') }),
  setting({ name: 'sound', kind: 'switch', label: t('Play sounds automatically') }),
];

/** @param {import('./parts.js').Host} host @param {import('./parts.js').Deck} deck */
export async function deckOptions(host, deck) {
  const { h, fill } = host;
  /** @type {{ own: boolean, options: Record<string, any> }} */
  let state;
  try { state = await host.api(`options/${deck.id}`); } catch (error) { host.toast(host.explain(error), { problem: true }); return; }
  let own = state.own;
  const place = h('div', { class: 'stack fill' });
  /** @param {Record<string, unknown> | null} options */
  const save = async options => { await host.api('options', { id: deck.id, options }); host.toast(t('Saved.')); };
  const draw = () => {
    fill(place, own ? host.settingsForm({ settings: SETTINGS, values: state.options, save: async changes => { await save({ ...state.options, ...changes }); dialog.close(); } })
      : h('p', { class: 'soft' }, deck.depth ? t('This deck uses the options of the deck around it.') : t('This deck uses the default options: 20 new cards and up to 200 reviews a day, and you remember about 90 %.')));
  };
  const choice = host.switchField({ label: t('Custom options for this deck'), help: t('They also count for the decks inside of it.'), checked: own, onChange: on => {
    own = on;
    draw();
    if (!on && state.own) { state.own = false; save(null).catch(error => host.toast(host.explain(error), { problem: true })); }
  } });
  const dialog = host.openDialog({ title: t`Options of “${deck.short}”`, content: [choice.element, place] });
  dialog.body.classList.add('fill');
  draw();
  await dialog.closed;
}
