/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Security and permissions: what every addon by other people may do, what it uses, and what it tried without being allowed to.
// The owner takes rights away here, and stops an addon at once.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { ask, emptyState, toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { switchField } from '../kit/form.js';
import { LOCALE, many, number, t } from '../kit/i18n.js';
import { attempt } from './settings-parts.js';

/** @typedef {import('./stranger.js').Want} Want */
/**
 * @typedef {import('./stranger.js').Facts & { hosts: string[], trouble: string, quarantined: boolean, state: 'awake' | 'resting' | 'off' | 'stopped',
 *   crashes: { times: number, at: number }, refused: { permission: string, detail: string, times: number, at: number }[],
 *   sizes: { package: number, data: number, database: number, library: number } }} Watched
 */

const RISKS = /** @type {const} */ (['low', 'some', 'high']);
const SUMMARY = { low: t('Low risk'), some: t('Some risk'), high: t('High risk') };
/** @type {Record<Watched['state'], { icon: string, text: string, help: string }>} */
const STATES = {
  awake: { icon: 'activity', text: t('Awake'), help: t('It is loaded and ready.') },
  resting: { icon: 'moon', text: t('Resting'), help: t('It uses no processor and no memory until somebody opens it.') },
  off: { icon: 'eye-off', text: t('Switched off'), help: t('You switched it off for yourself.') },
  stopped: { icon: 'ban', text: t('Stopped'), help: t('Nothing of it runs.') },
};
/** @param {number} seconds */
const moment = seconds => new Date(seconds * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });
/** The highest risk of what it still may do. @param {Want[]} wants */
const riskOf = wants => RISKS[Math.max(0, ...wants.filter(want => !want.off).map(want => RISKS.indexOf(want.risk)))];

/** @param {{ use: (list: import('./settings-addons.js').AddonList) => void }} shell */
export function safetyPart(shell) {
  const list = h('ul', { class: 'stack fill' });
  const summary = h('p', { class: 'soft', role: 'status' }, t('One moment…'));
  let busy = false;

  /** Change something and draw the new state, with the focus where it was. @param {string} path @param {Record<string, unknown>} data @param {string} done */
  const change = (path, data, done) => attempt(async () => {
    if (busy) return;
    busy = true;
    try {
      use(await api(path, data));
      toast(done);
    } catch (error) {
      use(await api('/api/community/safety')); // A switch must never show what is not true.
      throw error;
    } finally { busy = false; }
    shell.use(await api('/api/addons'));
  });

  /** @param {Watched} addon @param {Want} want */
  function row(addon, want) {
    const badge = h('span', { class: `badge risk ${want.risk}` }, want.risk_name);
    const head = h('p', { class: 'title' }, h('strong', {}, want.title), badge, want.off && h('span', { class: 'badge' }, t('Taken away')));
    if (!want.optional) return h('li', {}, icon(want.icon), h('div', { class: 'grow' }, head, h('p', { class: 'soft small any-name' }, want.text), h('p', { class: 'soft small' }, t('It needs this to work, and it reaches nothing else with it.'))));
    const control = switchField({ label: want.title, help: want.text, checked: !want.off, onChange: allowed => {
      void change('/api/community/permission', { addon: addon.id, permission: want.permission, allowed }, allowed ? t`“${addon.name}” may do this again.` : t`“${addon.name}” may not do this any more.`);
    } });
    control.input.dataset.safety = `${addon.id}/${want.permission}`;
    return h('li', {}, icon(want.icon), h('div', { class: 'grow stack stack-tight' }, control.element, h('p', { class: 'title' }, badge, want.off && h('span', { class: 'badge' }, t('Taken away')))));
  }

  /** @param {Watched} addon */
  function refusals(addon) {
    /** @param {string} permission */
    const nameOf = permission => addon.wants.find(want => want.permission === permission)?.title || t('Something that it never asked for');
    return addon.refused.length ? h('ul', { class: 'list' }, addon.refused.map(one => h('li', {}, icon('ban'), h('div', { class: 'grow' },
      h('p', { class: 'any-name' }, h('strong', {}, nameOf(one.permission)), one.detail && `: ${one.detail}`), h('p', { class: 'soft small' }, `${many(one.times, 'Once', '{n} times')} · ${moment(one.at)}`)))))
      : h('p', { class: 'row soft' }, icon('circle-check'), t('It did not try anything that it may not do.'));
  }

  /** @param {Watched} addon */
  function card(addon) {
    const risk = riskOf(addon.wants);
    const state = STATES[addon.state];
    const kept = addon.sizes.data + addon.sizes.database + addon.sizes.library;
    const quarantine = button({ label: addon.quarantined ? t('Let it out of quarantine') : t('Put into quarantine'), about: addon.name, icon: addon.quarantined ? 'shield-check' : 'shield', kind: addon.quarantined ? 'primary' : 'danger', onClick: () => {
      void (async () => {
        if (!addon.quarantined) { await change('/api/community/quarantine', { addon: addon.id, quarantined: true }, t`“${addon.name}” is in quarantine. Nothing of it runs.`); return; }
        if (await ask({ title: t`Let “${addon.name}” run again?`, text: t('It gets back everything that is switched on here.'), confirm: t('Let it run') })) await change('/api/community/quarantine', { addon: addon.id, quarantined: false }, t`“${addon.name}” runs again.`);
      })();
    } });
    quarantine.dataset.safety = `${addon.id}/quarantine`;
    return h('li', { class: 'card stack fill', data: { addon: addon.id } },
      h('div', { class: 'row' }, icon(addon.icon), h('div', { class: 'grow' }, h('h2', { class: 'any-name' }, addon.name), h('p', { class: 'small soft any-name' }, `${addon.author} · ${addon.version}`)), quarantine),
      h('p', { class: 'row' }, h('span', { class: `badge risk ${risk}` }, icon(risk === 'low' ? 'shield-check' : 'triangle-exclamation-point'), SUMMARY[risk]), h('span', { class: 'badge' }, icon(state.icon), state.text)),
      addon.trouble && h('div', { class: 'warning' }, icon('triangle-exclamation-point'), h('p', { class: 'grow' }, addon.trouble)),
      h('h3', {}, t('What it may do')), addon.wants.length ? h('ul', { class: 'list wants' }, addon.wants.map(want => row(addon, want))) : h('p', { class: 'row' }, icon('circle-check'), t('Nothing besides showing its page.')),
      h('h3', {}, t('Blocked attempts')), refusals(addon),
      h('details', { data: { safety: `${addon.id}/details` } }, h('summary', {}, t('What it uses')), h('dl', { class: 'facts' }, [
        [t('Now'), state.help], [t('Websites'), addon.hosts.includes('*') ? t('All public ones') : addon.hosts.join(', ') || t('None')],
        [t('Program'), addon.has_program ? t('It brings one. It runs locked in, and ends after every task.') : t('None')],
        [t('Its files'), sizeText(addon.sizes.package)], [t('What it saved'), kept ? `${sizeText(kept)} (${[addon.sizes.data && `${t('Values')} ${sizeText(addon.sizes.data)}`, addon.sizes.database && `${t('List')} ${sizeText(addon.sizes.database)}`, addon.sizes.library && `${t('Files')} ${sizeText(addon.sizes.library)}`].filter(Boolean).join(' · ')})` : t('Nothing')],
        [t('Crashes'), addon.crashes.times ? `${number(addon.crashes.times)} · ${moment(addon.crashes.at)}` : t('None')],
      ].flatMap(([name, value]) => [h('dt', {}, name), h('dd', { class: 'any-name' }, value)]))));
  }

  /** @param {{ allowed: boolean, addons: Watched[] }} next */
  function use({ allowed, addons }) {
    const focused = /** @type {HTMLElement | null} */ (document.activeElement)?.dataset.safety;
    const open = [...list.querySelectorAll('details[open]')].map(item => /** @type {HTMLElement} */ (item).dataset.safety);
    fill(summary, addons.length ? t('Changes work at once, for everybody who uses this Veil. An addon only hears that it may not do something.') : '');
    summary.hidden = !addons.length;
    fill(list, addons.length ? addons.map(card) : h('li', {}, emptyState({ icon: 'shield-check', title: t('No third-party addons'), text: allowed ? t('When you install one, you see here what it may do and what it tries.') : t('Addons by other people are switched off.'),
      action: { label: t('Open the addon settings'), icon: 'blocks', run: () => { location.hash = '#/settings/addons/third-party-addons'; } } })));
    for (const item of list.querySelectorAll('details')) item.open = open.includes(item.dataset.safety);
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-safety="${CSS.escape(focused)}"]`))?.focus();
  }

  const element = h('div', { class: 'settings-part' }, h('header', { class: 'stack stack-tight' }, h('p', { class: 'soft' }, t('Everything that addons by other people can reach. They never see your files, your passwords or the rest of Veil, unless a line below says so.')), summary), list);
  void attempt(async () => { use(await api('/api/community/safety')); });
  return { element };
}
