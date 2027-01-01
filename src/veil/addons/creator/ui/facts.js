/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the addon says about itself, and what it may do.

import { t } from '../../kit/i18n.js';
import { iconField, pick } from './form.js';

/** @typedef {import('./desk.js').Item} Item */

/** Permissions that somebody may want for own code. Those that a design needs are switched on by themselves. @type {[string, string][]} */
const EXTRA = [
  ['storage', t('Remember a few values')], ['database', t('Keep tables')], ['library', t('Keep files')], ['input_files', t('Ask for files')], ['badge', t('Show a sign next to its name')],
  ['search', t('Be found by the search of Veil')], ['stay_awake', t('Stay awake for a while')], ['study_cards', t('Make cards for learning')], ['language_models', t('Ask language models')], ['agent_tools', t('Use the tools of other addons')],
  ['calendar_feeds', t('See dates from the calendar')], ['other_measures', t('See the statistics')], ['captions', t('Read descriptions of pictures')],
];
const PAUSE = 600;

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View} */
export function createFacts(desk) {
  const { host, kit, state } = desk;
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  const wants = h('div', { class: 'stack fill' });
  let timer = 0;
  /** @type {Item} */
  let next = {};
  const send = () => { clearTimeout(timer); timer = 0; const facts = next; next = {}; if (Object.keys(facts).length) void desk.send('about', { facts }); };
  /** @param {string} name @param {unknown} value */
  const change = (name, value) => { next[name] = value; clearTimeout(timer); timer = setTimeout(send, PAUSE); };

  function draw() {
    const { about } = desk.project();
    /** @param {string} name @param {string} label @param {Item} [options] @param {(text: string) => unknown} [read] */
    const text = (name, label, options = {}, read = value => value) => {
      const value = about[name];
      const made = host.textField({ label, value: Array.isArray(value) ? value.join('\n') : String(value ?? ''), ...options });
      made.input.addEventListener('input', () => change(name, read(made.input.value)));
      return made;
    };
    const version = text('version', t('Version'), { maxLength: 20, help: t('Three numbers. The first is for large changes, the last for small repairs.') });
    const raise = (/** @type {number} */ at) => {
      const parts = version.input.value.split('.').map(Number);
      if (parts.length !== 3 || parts.some(Number.isNaN)) return;
      version.input.value = parts.map((part, index) => (index < at ? part : index === at ? part + 1 : 0)).join('.');
      change('version', version.input.value);
    };
    fill(element,
      h('section', { class: 'card stack fill' }, h('h2', {}, t('What people see first')), text('name', t('Name'), { maxLength: 40 }).element, text('description', t('In one sentence'), { maxLength: 200 }).element,
        iconField(desk, { label: t('Icon'), value: about.icon || '', changed: name => change('icon', name) }),
        pick(desk, { label: t('Group'), options: Object.entries(state.categories), value: about.category || 'more', changed: value => change('category', value) })),
      h('section', { class: 'card stack fill' }, h('h2', {}, t('Version')), version.element, h('div', { class: 'row' }, button({ label: t('Small repair'), onClick: () => raise(2) }), button({ label: t('Something new'), onClick: () => raise(1) }), button({ label: t('Large change'), onClick: () => raise(0) }))),
      h('section', { class: 'card stack fill' }, h('h2', {}, t('What it may do')), h('p', { class: 'soft' }, t('This is worked out from what you put together. People read it before they install your addon.')), wants, extra(about)),
      h('details', { class: 'card' }, h('summary', {}, h('strong', {}, t('More about it'))), h('div', { class: 'stack fill' }, text('author', t('Author'), { maxLength: 80 }).element,
        text('license', t('Licence'), { maxLength: 60, help: t('The short name of a licence. AGPL-3.0-or-later lets everybody use and change it, as long as it stays open.') }).element,
        text('homepage', t('Website with the source'), { maxLength: 300, type: 'url', inputMode: 'url', placeholder: 'https://' }).element,
        text('short_name', t('Short name for phones'), { maxLength: 14 }).element, text('words', t('Other words for the search'), { maxLength: 200 }).element,
        text('tips', t('Tips'), { multiline: true, help: t('One in each line, up to five.') }, value => value.split('\n').map(line => line.trim()).filter(Boolean).slice(0, 5)).element,
        text('id', t('Short name in addresses'), { maxLength: 28, help: t('Small letters, digits and -. Do not change it after somebody installed your addon, because Veil would take it for another one.') }).element)));
    void look();
  }

  /** @param {Item} about */
  function extra(about) {
    /** @type {Item} */
    const permissions = { ...about.permissions };
    const needs = desk.project().needs;
    const put = () => { const facts = { permissions: { ...permissions } }; void desk.send('about', { facts }).then(look); };
    const hosts = host.textField({ label: t('Websites that it can ask'), multiline: true, value: (permissions.network || []).join('\n'), help: t('One name in each line, such as api.example.org. Your addon reaches no others.') });
    hosts.input.addEventListener('change', () => { const list = [...new Set(hosts.input.value.split(/[\s,]+/).map(line => line.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, '')).filter(Boolean))]; if (list.length) permissions.network = list; else delete permissions.network; put(); });
    return h('details', { class: 'mk-action' }, h('summary', {}, t('More for your own code')), h('div', { class: 'stack fill' }, EXTRA.map(([name, label]) => {
      const needed = !!needs[name];
      return host.switchField({ label, checked: !!permissions[name], disabled: needed, help: needed ? t('Your pages need this.') : undefined, onChange: on => { if (on) permissions[name] = true; else delete permissions[name]; put(); } }).element;
    }), hosts.element, h('p', { class: 'soft small' }, t('Everything else, such as settings and tools, stands in veil-addon.json. Change it in the code.'))));
  }
  async function look() {
    try {
      const { addon, wrong } = await host.api('check', { id: desk.project().project.id, icons: kit.icons });
      if (!addon) { fill(wants, h('p', { class: 'problem' }, wrong[0]?.text)); return; }
      fill(wants, h('ul', { class: 'list wants' }, addon.wants.length ? addon.wants.map((/** @type {Item} */ want) => h('li', {}, host.icon(want.icon), h('div', { class: 'grow' }, h('p', { class: 'title' }, h('strong', {}, want.title), ' ', h('span', { class: `badge risk ${want.risk}` }, want.risk_name)), h('p', { class: 'soft any-name' }, want.text))))
        : h('li', {}, host.icon('circle-check'), h('p', {}, t('Nothing besides showing its page.')))));
    } catch (error) { fill(wants, h('p', { class: 'problem' }, host.explain(error))); }
  }
  return { element, show: draw, changed: () => { if (element.isConnected) void look(); }, hide: send };
}
