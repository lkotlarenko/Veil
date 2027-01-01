/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Suggestions from what somebody wrote down. They are off until a person reads what they are and asks for them.

import { t } from '../../kit/i18n.js';
import { measureDialog, rangeDialog } from './body.js';
import { formDialog, keepingFocus, numberField, sign, valueText } from './parts.js';

/**
 * @typedef {{ id: string, icon: string, title: string, lines: string[], goal: [string, number | null, number | null] | null, add: string, care: boolean }} Tip
 * @typedef {import('./parts.js').Basics & { on: boolean, tips: Tip[], goals: Record<string, [number | null, number | null]> }} State
 */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createTips(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });

  /** The focus finds its way back to this button. @param {HTMLElement} element @param {string} name */
  const named = (element, name) => { element.dataset.row = name; return element; };

  /** What everybody has to know about this page. */
  const about = () => [
    h('p', {}, t('These tips are general information for healthy adults. They are no medical advice and do not replace a doctor.')),
    h('p', {}, t('They do not fit children and teenagers, a pregnancy, an eating disorder or a serious illness. Please ask a doctor then.')),
  ];

  /** @param {boolean} on */
  const turn = async on => { if (await host.attempt(async () => { await host.api('tips', { on, understood: on }); return true; })) { await live.reload(); host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button, a'))); } };

  /** @param {State} state @param {Tip} tip */
  const useGoal = async (state, tip) => {
    const [what, low, high] = /** @type {NonNullable<Tip['goal']>} */ (tip.goal);
    if (what !== 'water') { if (await rangeDialog(host, state, what, [low, high])) await live.reload(); return; }
    const goal = numberField(host, state, { what, label: t('Goal of a day'), value: low, first: true });
    if (await formDialog(host, { title: t('Goal of a day'), fields: [goal.element], path: 'goal', read: () => { const value = goal.read(); return value === null ? t('Enter the goal as a number.') : { what, low: Math.round(value) }; } })) await live.reload();
  };

  /** @param {State} state @param {Tip} tip */
  const card = (state, tip) => {
    const [what, low, high] = tip.goal || ['', null, null];
    const now = state.goals[what];
    // Nobody needs a button for a goal that is there already. What is shown is rounded, so the difference may be tiny.
    const same = now && [[now[0], low], [now[1], high]].every(([one, other]) => (one === null || other === null ? one === other : Math.abs(one - other) < 0.06));
    const said = !tip.goal ? '' : high === null ? valueText(state, what, /** @type {number} */ (low)) : t`${valueText(state, what, /** @type {number} */ (low))} to ${valueText(state, what, high)}`;
    return h('section', { class: 'card stack stack-tight fill' }, h('h2', { class: 'hl-name' }, sign(host, tip.icon, tip.care ? 'orange' : 'teal'), h('span', {}, tip.title)),
      tip.lines.map(line => h('p', {}, line)),
      tip.goal && (same ? h('p', { class: 'row soft' }, icon('check'), t`Your goal: ${said}`)
        : h('div', { class: 'row' }, named(button({ label: t`Use as my goal: ${said}`, icon: 'target', onClick: () => useGoal(state, tip) }), tip.id))),
      tip.add && h('div', { class: 'row' }, named(button({ label: tip.add === 'height' ? t('Write down my height') : t('Write down my weight'), icon: 'plus', onClick: async () => { if (await measureDialog(host, state, tip.add)) await live.reload(); } }), tip.id)));
  };

  /** @param {State} state */
  const draw = state => {
    if (!state.on) {
      const known = host.switchField({ label: t('I have read this'), checked: false, onChange: value => { go.disabled = !value; } });
      const go = button({ label: t('Show tips'), icon: 'lightbulb', kind: 'primary', disabled: true, onClick: () => turn(true) });
      fill(element, h('section', { class: 'card stack fill' }, h('h2', {}, t('Tips and goals that fit you')),
        h('p', {}, t('Health can look at what you wrote down, such as your weight, your drinks and your sleep, and suggest goals that fit you. You can change every goal, and turn this off at any time.')),
        about(), h('p', { class: 'soft' }, t('Everything is worked out on this computer. Nothing is sent anywhere.')), known.element, h('div', { class: 'row' }, go)));
      return;
    }
    fill(element, state.tips.map(tip => card(state, tip)), h('section', { class: 'card stack stack-tight fill soft' }, h('h2', { class: 'row' }, icon('info'), t('Good to know')), about(),
      h('div', { class: 'row' }, button({ label: t('Turn tips off'), onClick: () => turn(false) }))));
  };

  const live = host.live(() => host.api('tips'), state => { keepingFocus(element, () => draw(/** @type {State} */ (state))); });
  return { element, show: async () => { if (!live.value()) host.showLoading(element); await live.reload(); } };
}
