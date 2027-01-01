/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The panel next to a chat: which model answers, what it is told first, and everything that only some people need.

import { t } from '../../kit/i18n.js';
import { createAgentSettings } from './agent-settings.js';
import { modelOf } from './choice.js';
import { presets } from './presets.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Options} Options @typedef {import('./types.js').Overview} Overview */
/** @typedef {{ model: string, prompt: string, options: Options, agent: import('./types.js').AgentChoice }} Choice */

/**
 * Every change is kept at once, for this chat only.
 * @param {Host} host
 * @param {{ about: () => Overview, save: (values: Partial<Choice>) => Promise<unknown>, pickModel: () => void, refresh: () => Promise<unknown>, sources: () => import('./types.js').Source[], forgetSites: () => Promise<unknown> | undefined }} place
 */
export function createSettings(host, { about, save, pickModel, refresh, sources, forgetSites }) {
  const { h, button, fill, icon } = host;
  /** @type {Choice} */
  let now = { model: '', prompt: '', options: {}, agent: {} };
  const problem = h('p', { class: 'problem', role: 'alert' });
  /** @param {Partial<Choice>} values */
  const keep = async values => {
    now = { ...now, ...values };
    try { await save(values); fill(problem); } catch (error) { fill(problem, host.explain(error)); }
  };

  const agent = createAgentSettings(host, { sources, forgetSites, save: choice => keep({ agent: choice }) });
  const model = button({ label: '', onClick: pickModel });
  const text = host.textField({ label: t('What the model is told before everything else'), help: t('For example how it should answer, or what it should know about you. It counts for the whole chat.'), multiline: true, rows: 5, maxLength: 50000, spellcheck: true, autocapitalize: 'sentences' });
  text.input.addEventListener('change', () => { void keep({ prompt: text.input.value.trim() }); });
  const choose = button({ label: t('Use ready instructions'), icon: 'list', onClick: async () => {
    const all = [...about().prompts.map(one => ({ value: one.text, label: one.name, note: t('Yours') })), ...presets().map(one => ({ value: one.text, label: one.name, note: one.text }))];
    const chosen = await host.choose(t('Instructions'), [{ value: '', label: t('None'), note: '' }, ...all], now.prompt);
    if (chosen === undefined) return;
    text.input.value = chosen;
    await keep({ prompt: chosen });
  } });
  const remember = button({ label: t('Save these instructions'), icon: 'save', onClick: async () => {
    if (!text.input.value.trim()) { host.toast(t('Write some instructions first.'), { problem: true }); text.input.focus(); return; }
    if (await host.askText({ title: t('Save instructions'), label: t('Name'), confirm: t('Save'), maxLength: 60 }, async name => { await host.api('prompt', { name, text: text.input.value }); await refresh(); })) host.toast(t('Saved. You find them under “Use ready instructions”.'));
  } });
  const forget = button({ label: t('Delete saved instructions'), icon: 'trash', onClick: async () => {
    const chosen = await host.choose(t('Delete which ones?'), about().prompts.map(one => ({ value: one.id, label: one.name, note: one.text.slice(0, 120), danger: true })));
    if (chosen !== undefined) await host.attempt(async () => { await host.api('prompt', { id: chosen, remove: true }); await refresh(); });
  } });

  /** @param {string} label @param {string} help @param {Record<string, unknown>} limits */
  const number = (label, help, limits) => host.textField({ label, help, type: 'number', inputMode: 'decimal', placeholder: t('Automatic'), ...limits });
  const fields = {
    temperature: number(t('Temperature'), t('From 0 to 2. Low numbers give sober answers, high ones surprising answers.'), { min: 0, max: 2, step: 0.1 }),
    top_p: number(t('Top-p'), t('From 0 to 1. Lower numbers leave out unlikely words.'), { min: 0, max: 1, step: 0.05 }),
    longest: number(t('Longest answer'), t('In tokens. One token is about three quarters of a word.'), { min: 1, max: 1000000, step: 1 }),
    seed: number(t('Seed'), t('With the same number, a model on this computer gives the same answer again.'), { min: 0, max: 2147483647, step: 1 }),
    length: number(t('Memory of the chat'), t('In tokens. More of it lets the model read longer texts, and needs more memory of the computer.'), { min: 1024, max: 1048576, step: 1 }),
    layers: number(t('Layers on the graphics card'), t('Veil finds the best number itself. 0 only uses the processor.'), { min: 0, max: 10000, step: 1 }),
  };
  const names = /** @type {(keyof typeof fields)[]} */ (Object.keys(fields));
  for (const name of names) {
    const input = /** @type {HTMLInputElement} */ (fields[name].input);
    input.addEventListener('change', () => {
      const options = { ...now.options };
      if (input.value.trim() === '') delete options[name]; else options[name] = Number(input.value);
      void keep({ options });
    });
  }
  const thinking = h('div', {});
  const drawThinking = () => fill(thinking, host.choiceField({ label: t('Think before answering'), options: [['', t('Automatic')], ['on', t('Yes')], ['off', t('No')]], value: now.options.think || '', onChange: value => {
    const options = { ...now.options };
    if (value) options.think = value; else delete options.think;
    void keep({ options });
  } }));
  const more = h('details', { class: 'chat-more' }, h('summary', {}, t('Advanced settings')), h('div', { class: 'stack fill chat-advanced' }, thinking, Object.values(fields).map(field => field.element)));
  const element = h('section', { class: 'chat-settings', 'aria-label': t('Settings of this chat') },
    h('div', { class: 'stack stack-tight fill' }, h('h2', {}, t('Model')), model, h('a', { class: 'button quiet', href: '#/chat/models' }, icon('brain'), t('Download or manage models'))),
    h('div', { class: 'stack stack-tight fill' }, h('h2', {}, t('Instructions')), text.element, h('div', { class: 'stack stack-tight fill' }, choose, remember, forget)), agent.element, more, problem);

  return {
    element, switchAgent: () => agent.toggle(),
    /** Show what counts for a chat. What somebody is writing at the moment stays. @param {Choice} next @param {boolean} kept whether the chat exists already */
    show: (next, kept) => {
      now = { model: next.model, prompt: next.prompt, options: next.options, agent: next.agent };
      const found = modelOf(now.model, about().models);
      agent.show(now.agent, found, kept);
      fill(model, icon(found?.icon || 'brain'), h('span', { class: 'cut' }, found ? found.name : t('Choose a model')));
      if (document.activeElement !== text.input) text.input.value = now.prompt;
      for (const name of names) if (document.activeElement !== fields[name].input) fields[name].input.value = String(now.options[name] ?? '');
      for (const name of /** @type {const} */ (['length', 'layers'])) fields[name].element.hidden = found?.where !== 'here';
      if (!thinking.contains(document.activeElement)) drawThinking();
      forget.hidden = !about().prompts.length;
    },
  };
}
