/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All addons: switch them on and off and change their settings.

import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs } from '../kit/events.js';
import { settingsForm, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { communitySection } from './settings-community.js';
import { extraOf } from './settings-extra.js';
import { section } from './settings-parts.js';
import { attempt } from './settings-parts.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {{ id: string, name: string, description: string, icon: string, category: string, enabled: boolean, by_others: boolean, tips: string[] }} AddonOverview */
/** @typedef {{ id: string, name: string, colour: string, owner: boolean, picture?: string }} Person */
/**
 * @typedef {{ version: string, last_event?: string, language: string, languages: Record<string, string>, categories: Record<string, string>, addons: AddonInfo[], all: AddonOverview[], demo?: { href: string }, bar: import('./bar.js').BarChoices, home: import('./home-choices.js').HomeChoices, person: Person, household: boolean, counts?: boolean, preload?: boolean, ready?: string[], update?: string }} AddonList
 * ``update`` is a newer version of Veil that the owner could have. ``person`` is who is logged in, and ``household`` whether several people use this Veil.
 * ``demo`` is only there on the website. Then ``all`` also has the addons that need the program, switched off, and ``href`` leads to the downloads.
 */

/**
 * @param {AddonList} list
 * @param {{ changed: (addon: AddonInfo) => void, use: (list: AddonList) => void }} shell
 */
export function addonsPart(list, shell) {
  const place = h('ul', { class: 'stack fill' });
  let busy = false;
  let current = list;
  const reload = async () => { shell.use(await api('/api/addons')); };
  const community = list.person.owner ? communitySection({ list: () => current, changed: shell.changed, reload }) : null;
  const others = h('div', { class: 'stack fill' });

  /** @param {AddonOverview} item @param {AddonInfo | undefined} addon only if it is on */
  const row = (item, addon) => {
    const control = switchField({ label: item.name, help: item.description, checked: item.enabled, onChange: enabled => { void attempt(async () => {
      const working = [...jobs.values()].some(job => job.addon === item.id && !isFinished(job));
      const sure = enabled || !working || await ask({ title: t`Switch off ${item.name}?`, text: t('It is still working on something. That work is cancelled.'), confirm: t('Switch off') });
      control.input.checked = item.enabled;
      if (!sure || busy) return;
      busy = true;
      try { shell.use(await api('/api/addons/switch', { addon: item.id, enabled })); } finally { busy = false; }
      toast(enabled ? t`${item.name} is on.` : t`${item.name} is off. Its settings and data stay.`);
    }); } });
    control.input.dataset.addon = item.id;
    return h('li', { class: 'card stack fill', data: { option: item.id } }, h('div', { class: 'row' }, icon(item.icon), h('div', { class: 'grow' }, control.element)), h('p', { class: 'small' }, h('span', { class: 'badge' }, item.by_others ? t('Third-party') : t('Built-in'))),
      addon && addon.settings.length > 0 && h('details', { data: { addon: item.id } }, h('summary', {}, t`Settings of ${item.name}`),
        settingsForm({ settings: addon.settings, values: addon.values, extra: extraOf(addon), save: async values => {
          addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
          shell.changed(addon);
          toast(t('Saved.'));
        } })));
  };

  /** Draw everything again, and keep what is open and where the focus is. @param {AddonList} next */
  const show = next => {
    current = next;
    const open = [...place.querySelectorAll('details[open]'), ...others.querySelectorAll('details[open]')].map(item => /** @type {HTMLElement} */ (item).dataset.addon);
    const focused = (place.contains(document.activeElement) || others.contains(document.activeElement)) && /** @type {HTMLElement} */ (document.activeElement).dataset.addon;
    const rows = (/** @type {boolean} */ strange) => next.all.filter(item => item.by_others === strange).map(item => row(item, next.addons.find(addon => addon.id === item.id)));
    fill(place, rows(false));
    if (!community) {
      const found = rows(true);
      fill(others, found.length ? [h('p', { class: 'soft' }, t('The owner of this Veil decides which ones there are. You can switch them off for yourself.')), h('ul', { class: 'stack fill' }, found)] : h('p', { class: 'soft' }, t('There are none yet. Only the owner of this Veil can add them.')));
    }
    for (const item of [...place.querySelectorAll('details'), ...others.querySelectorAll('details')]) item.open = open.includes(item.dataset.addon);
    if (focused) /** @type {HTMLElement | null} */ (place.querySelector(`input[data-addon="${focused}"]`) || others.querySelector(`input[data-addon="${focused}"]`))?.focus();
    if (community) void attempt(community.load);
  };
  show(list);
  const element = h('div', { class: 'settings-part' }, h('p', { class: 'soft' }, t('An addon that is off disappears from the homepage and the menus and does nothing. Its settings and data stay on this computer.')),
    h('section', { class: 'stack fill', data: { card: 'built-in-addons' } }, h('h2', {}, t('Built-in addons')), place), community ? community.element : section(t('Third-party addons'), 'blocks', others));
  return { element, show };
}
