/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which tools an agent has in a chat, and when it has to ask.

import { many, t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').AgentChoice} AgentChoice @typedef {import('./types.js').Source} Source */
/** @typedef {{ name: string, where: string, service: string } | null} Found */

/** @param {Source} source @param {AgentChoice} choice */
export const isOn = (source, choice) => choice.tools?.[source.id] ?? source.on;

/**
 * @param {Host} host
 * @param {{ sources: () => Source[], save: (choice: AgentChoice) => Promise<unknown>, forgetSites: () => Promise<unknown> | undefined }} place
 */
export function createAgentSettings(host, { sources, save, forgetSites }) {
  const { h, fill, icon, button } = host;
  /** @type {AgentChoice} */
  let now = {};
  /** @type {Found} */
  let model = null;
  let chat = false;
  /** @param {AgentChoice} values */
  const keep = values => {
    now = { ...now, ...values };
    for (const name of /** @type {(keyof AgentChoice)[]} */ (Object.keys(now))) if (now[name] === undefined) delete now[name];
    draw();
    return save(now);
  };
  const on = host.switchField({ label: t('Work as an agent'), help: t('The model works in steps, and may use the tools below. Before it changes something, it asks you.'), checked: false, onChange: checked => { void keep({ on: checked }); } });
  const reads = host.switchField({ label: t('Allow tools that only read'), help: t('Without this, you are asked before every single step.'), checked: true, onChange: checked => { void keep({ ask_reads: !checked }); } });
  const count = h('span', { class: 'soft small' });
  const list = h('ul', { class: 'agent-sources' });
  const tools = h('details', { class: 'chat-more', open: true }, h('summary', {}, t('Tools'), ' ', count), list);
  const steps = host.textField({ label: t('Most steps for one answer'), help: t('From 1 to 50. After that, the agent has to answer with what it knows.'), type: 'number', inputMode: 'numeric', min: 1, max: 50, step: 1, placeholder: '10' });
  steps.input.addEventListener('change', () => { void keep({ steps: steps.input.value.trim() ? Number(steps.input.value) : undefined }); });
  const way = h('div', {});
  const sites = button({ label: t('Ask again about every website'), icon: 'globe', onClick: () => { void host.attempt(async () => { await forgetSites(); host.toast(t('You are asked about every website again.')); }); } });
  const more = h('details', { class: 'chat-more' }, h('summary', {}, t('More about the agent')), h('div', { class: 'stack fill chat-advanced' }, steps.element, way, sites));
  const rest = h('div', { class: 'stack fill' }, reads.element, tools, more);
  const element = h('div', { class: 'stack stack-tight fill agent-settings' }, h('h2', {}, t('Agent')), on.element, rest);

  /** @param {Source} source */
  const row = source => {
    const chosen = isOn(source, now);
    const cloud = model?.where === 'cloud';
    const field = host.switchField({ label: source.name, help: source.note, checked: chosen, onChange: checked => { void keep({ tools: { ...now.tools, [source.id]: checked } }); } });
    const names = h('p', { class: 'soft small' }, source.tools.map(tool => tool.title).join(' · '));
    const look = source.outside && button({ label: t('Show its tools'), kind: 'quiet', onClick: () => { void host.attempt(async () => { const found = await host.api(`server?${new URLSearchParams({ id: source.id })}`); fill(names, found.tools.map((/** @type {{ title: string }} */ tool) => tool.title).join(' · ') || t('This server has no tools that Veil can use.')); look && look.remove(); }); } });
    return h('li', { data: { source: source.id } }, h('div', { class: 'row agent-source' }, icon(source.icon), h('div', { class: 'grow' }, field.element)), names, look,
      source.private && h('p', { class: `small ${chosen && cloud ? 'agent-warning' : 'soft'}` }, cloud ? t`Careful: what the agent reads here is sent to ${model?.service || model?.name || ''}.` : t('This is very personal. It stays at home as long as the model runs at home.')));
  };
  const draw = () => {
    const focused = document.activeElement?.closest('[data-source]');
    const all = sources();
    on.input.checked = !!now.on;
    rest.hidden = !now.on;
    reads.input.checked = !(now.ask_reads ?? model?.where === 'cloud');
    fill(count, all.length > 0 && many(all.filter(source => isOn(source, now)).length, '{n} group switched on', '{n} groups switched on'));
    fill(list, all.map(row));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-source="${CSS.escape(/** @type {HTMLElement} */ (focused).dataset.source || '')}"] input`))?.focus({ preventScroll: true });
    if (document.activeElement !== steps.input) steps.input.value = String(now.steps ?? '');
    sites.hidden = !chat;
    if (!way.contains(document.activeElement)) fill(way, host.choiceField({ label: t('How the model uses tools'), options: [['', t('Automatic')], ['native', t('Native')], ['written', t('Universal')]], value: now.way || '', onChange: value => { void keep({ way: value === 'native' || value === 'written' ? value : undefined }); } }), h('p', { class: 'soft small' }, t('Choose “Universal” if a model never uses its tools. Then it writes down what it needs, and Veil reads it.')));
  };
  return {
    element, toggle: () => keep({ on: !now.on }),
    /** @param {AgentChoice} next @param {Found} found @param {boolean} kept whether the chat exists already */
    show: (next, found, kept) => { now = { ...next }; model = found; chat = kept; draw(); },
  };
}
