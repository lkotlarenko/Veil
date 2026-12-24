/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All addons: switch them on and off and change their settings.

import { programsSection } from '../components/programs.js';
import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs } from '../kit/events.js';
import { settingsForm, switchField } from '../kit/form.js';
import { communitySection } from './settings-community.js';
import { attempt, section } from './settings-parts.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {{ id: string, name: string, description: string, icon: string, category: string, enabled: boolean, by_others: boolean }} AddonOverview */
/**
 * @typedef {{ version: string, categories: Record<string, string>, addons: AddonInfo[], all: AddonOverview[], demo?: { href: string }, bar: import('./bar.js').BarChoices, home: import('./home-choices.js').HomeChoices }} AddonList
 * ``demo`` is only there on the website. Then ``all`` also has the addons that need the program, switched off, and ``href`` leads to the downloads.
 */

/**
 * @param {AddonList} list
 * @param {{ changed: (addon: AddonInfo) => void, use: (list: AddonList) => void }} shell
 */
export function addonsPart(list, shell) {
  const place = h('ul', { class: 'stack fill' });
  const programs = programsSection();
  let busy = false;
  let current = list;
  const reload = async () => { shell.use(await api('/api/addons')); };
  const community = communitySection({ list: () => current, changed: shell.changed, reload });

  /** @param {AddonOverview} item @param {AddonInfo | undefined} addon only if it is on */
  const row = (item, addon) => {
    const control = switchField({ label: item.name, help: item.description, checked: item.enabled, onChange: enabled => { void attempt(async () => {
      const working = [...jobs.values()].some(job => job.addon === item.id && !isFinished(job));
      const sure = enabled || !working || await ask({ title: `Switch off ${item.name}?`, text: 'It is still working on something. That work is cancelled.', confirm: 'Switch off' });
      control.input.checked = item.enabled;
      if (!sure || busy) return;
      busy = true;
      try { shell.use(await api('/api/addons/switch', { addon: item.id, enabled })); } finally { busy = false; }
      toast(enabled ? `${item.name} is on.` : `${item.name} is off. Its settings and data stay.`);
    }); } });
    control.input.dataset.addon = item.id;
    return h('li', { class: 'card stack fill' }, h('div', { class: 'row' }, icon(item.icon), h('div', { class: 'grow' }, control.element)), h('p', { class: 'small' }, h('span', { class: 'badge' }, 'Built-in')),
      addon && addon.settings.length > 0 && h('details', { data: { addon: item.id } }, h('summary', {}, `Settings of ${item.name}`),
        settingsForm({ settings: addon.settings, values: addon.values, save: async values => {
          addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
          shell.changed(addon);
          toast('Saved.');
        } })));
  };

  /** Draw everything again, and keep what is open and where the focus is. @param {AddonList} next */
  const show = next => {
    current = next;
    const open = [...place.querySelectorAll('details[open]')].map(item => /** @type {HTMLElement} */ (item).dataset.addon);
    const focused = place.contains(document.activeElement) && /** @type {HTMLElement} */ (document.activeElement).dataset.addon;
    fill(place, next.all.filter(item => !item.by_others).map(item => row(item, next.addons.find(addon => addon.id === item.id))));
    for (const item of place.querySelectorAll('details')) item.open = open.includes(item.dataset.addon);
    if (focused) /** @type {HTMLElement | null} */ (place.querySelector(`input[data-addon="${focused}"]`))?.focus();
    void attempt(programs.load);
    void attempt(community.load);
  };
  show(list);
  const element = h('div', { class: 'settings-part' }, h('p', { class: 'soft' }, 'An addon that is off disappears from the homepage and the menus and does nothing. Its settings and data stay on this computer.'),
    community.element, h('h2', {}, 'Built-in addons'), place, section('Helper programs', 'wrench', programs.element));
  return { element, show };
}
