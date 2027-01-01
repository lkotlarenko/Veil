/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What works on the answers of this computer: the graphics card, the processor, or both. And how its memory gets free again.

import { LOCALE, t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Helped} Helped @typedef {import('./types.js').Ready} Ready @typedef {import('./types.js').Power} Power */
/** @typedef {{ id: string, kind: string, name: string, size: number, free: number }} Card */
/** @typedef {{ cards: Card[], power: Power, graphics: boolean, maybe: boolean, program: boolean, owner: boolean, loaded: string, helped: Helped | null, models: { id: string, name: string, layers: number }[] }} State */

/** Such as "Vulkan · 32/32 layers". @param {Helped} helped */
export const helpText = helped => (helped.kind ? t`${helped.kind} · ${helped.layers}/${helped.of} layers` : t('Processor'));
/** @param {number} speed pieces of words in a second */
export const speedText = speed => t`${speed.toLocaleString(LOCALE, { maximumFractionDigits: speed < 10 ? 1 : 0 })} tokens per second`;

/**
 * A line below the field for questions, as long as a model is in the memory.
 * @param {Host} host @param {() => Promise<unknown>} refresh
 */
export function createReady(host, refresh) {
  const { h, fill, icon, button } = host;
  const words = h('span', { class: 'cut' });
  const free = button({ label: t('Unload model now'), icon: 'power', kind: 'quiet', onClick: async () => {
    if (await host.attempt(() => host.api('rest', {}))) host.toast(t('The model is unloaded, and its memory is free.'));
    await refresh();
  } });
  fill(free, icon('power'), h('span', {}, t('Unload')));
  free.setAttribute('aria-label', t('Unload model now'));
  const element = h('div', { class: 'chat-ready soft small', hidden: true }, h('span', { class: 'row grow' }, icon('cpu'), words), free);
  let timer = 0;
  return {
    element,
    /** @param {Ready | null} ready @param {number} speed of the last answer, or 0 */
    show: (ready, speed) => {
      clearTimeout(timer);
      element.hidden = !ready;
      if (!ready) return;
      fill(words, [helpText(ready.helped), speed ? speedText(speed) : ''].filter(Boolean).join(' · '));
      // The model goes by itself. One look at that moment is enough.
      if (ready.rests > 0) timer = window.setTimeout(() => { if (!document.hidden) void refresh(); }, (ready.rests + 1) * 1000);
    },
    end: () => clearTimeout(timer),
  };
}

/**
 * How much the graphics card does, for the owner.
 * @param {Host} host @param {{ setUp: () => void, changed: (state: State) => void }} does
 */
export function createPower(host, { setUp, changed }) {
  const { h, fill, icon, button } = host;
  const element = h('section', { class: 'card stack fill' });
  /** @param {State} state */
  const show = state => {
    const { power, cards } = state;
    const missing = state.maybe && !state.graphics;
    element.hidden = !state.program || (!cards.length && !missing && power.mode !== 'off');
    if (element.hidden) return;
    /** @param {Partial<Power>} values */
    const choose = values => host.attempt(async () => { changed(await host.api('power', { ...power, ...values })); });
    const known = state.models.find(({ id }) => id === state.loaded) || state.models[0];
    const text = (/** @type {number} */ share) => (known?.layers ? t`${share} %, about ${Math.max(1, Math.round((known.layers + 1) * share / 100))} of ${known.layers + 1} layers` : `${share} %`);
    /** @type {Record<Power['mode'], [string, string]>} */
    const modes = {
      auto: [t('Automatic'), t('Veil puts as much of a model on the graphics card as fits, and the processor does the rest. This is right for almost everybody.')],
      full: [t('All on the card'), t('The whole model goes to the graphics card. If it does not fit, Veil uses as much as possible instead, so that the computer never runs out of memory.')],
      part: [t('A part'), t('You choose how much goes to the graphics card. The rest of its memory stays free for other programs.')],
      off: [t('Processor only'), t('The graphics card stays completely free. Answers take longer.')],
    };
    const last = state.helped;
    const name = (/** @type {Element | null} */ one) => one?.getAttribute('aria-label') || one?.textContent;
    const focused = element.contains(document.activeElement) ? name(document.activeElement) : '';
    fill(element, h('h2', {}, t('Speed')),
      last && h('p', { class: 'row' }, icon('cpu'), h('span', { class: 'grow' }, last.kind ? t`At work now: ${last.card}, ${helpText(last)}` : t('At work now: the processor'))),
      last?.fell && h('p', { class: 'soft small' }, t('The graphics card could not do all of it. Veil went on without losing your question.')),
      missing && h('div', { class: 'stack stack-tight fill' }, h('p', {}, t('This computer seems to have a graphics card. With a small free part of llama.cpp, it can answer much faster.')),
        state.owner && h('div', {}, button({ label: t('Set up the graphics card'), icon: 'zap', kind: 'primary', onClick: setUp }))),
      state.owner && !missing && host.choiceField({ label: t('Help from the graphics card'), options: Object.entries(modes).map(([key, [name]]) => [key, name]), value: power.mode, onChange: mode => { void choose({ mode: /** @type {Power['mode']} */ (mode) }); } }),
      !missing && h('p', { class: 'soft small' }, modes[power.mode][1]),
      state.owner && power.mode === 'part' && host.sliderField({ label: t('Share of the graphics card'), min: 5, max: 95, step: 5, value: power.share, usual: 50, text, changed: share => { power.share = share; clearTimeout(waiting); waiting = window.setTimeout(() => { void choose({ share }); }, 600); } }).element,
      state.owner && cards.length > 1 && power.mode !== 'off' && host.choiceField({ label: t('Graphics card'), options: [['', t('The one with the most free memory')], ...[...cards].sort((one, two) => one.id.localeCompare(two.id)).map(card => /** @type {[string, string]} */ ([card.id, `${card.name} (${host.sizeText(card.size)})`]))], value: cards.some(({ id }) => id === power.card) ? power.card : '', onChange: card => { void choose({ card }); } }),
      state.loaded && h('div', {}, button({ label: t('Unload model now'), icon: 'power', onClick: async () => { if (await host.attempt(() => host.api('rest', {}))) changed(await host.api('models')); } })));
    if (focused) /** @type {HTMLElement | undefined} */ ([...element.querySelectorAll('button, input')].find(one => name(one) === focused))?.focus({ preventScroll: true });
  };
  let waiting = 0;
  return { element, show };
}
