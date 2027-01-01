/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How much of the computer Veil may use, and when it steps back.

import { api } from '../kit/api.js';
import { toast } from '../kit/dialog.js';
import { button, fill, h } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { many, t } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';
import { restartButton } from './upkeep.js';

/** @type {Record<string, string>} */
const NAMES = { Early: t('Early'), Soon: t('Soon'), Balanced: t('Balanced'), Late: t('Late'), Never: t('Never') };

/** @typedef {{ settings: { rest: string, room: string, room_for: string, model_rest: string, model_cards: boolean }, choices: { rest: Record<string, number>, room: string[], model_rest: string[] }, most_programs: number }} Computer */

/** @type {Record<string, string>} */
const ROOM = { Early: t('Veil steps back as soon as other programs do some work.'), Balanced: t('Veil steps back for games, recordings and other heavy work.'), Late: t('Veil only steps back if hardly anything is left for others.'), Never: t('Veil always responds immediately, but its background work still gives way to other programs.') };

export function computerSection() {
  const area = h('div', { class: 'stack fill' });
  /** @param {Computer} computer */
  const draw = ({ settings, choices, most_programs: most }) => {
    const restNote = h('p', { class: 'soft small' });
    const roomNote = h('p', { class: 'soft small' });
    /** @param {string} rest @param {string} room */
    const explainChoices = (rest, room) => {
      const seconds = choices.rest[rest];
      fill(restNote, seconds ? t`A tool that no one uses hibernates after about ${Math.round(seconds / 60)} minutes: it closes and keeps nothing open. Veil learns how you use it, and waits longer if you often come back.` : t('A tool stays awake after its first use, until Veil is closed.'));
      fill(roomNote, ROOM[room]);
    };
    let { rest, room } = settings;
    const save = (/** @type {Record<string, string | boolean>} */ values) => attempt(async () => { ({ settings } = await api('/api/computer/settings', { values })); ({ rest, room } = settings); explainChoices(rest, room); });
    explainChoices(rest, room);
    const names = textField({ label: t('Priority programs'), value: settings.room_for, maxLength: 300, autocomplete: 'off',
      help: t`For example a game or a recorder, as the system calls it. Put a comma between two names. Up to ${most} names.` });
    fill(area,
      choiceField({ label: t('Hibernate unused tools'), options: Object.keys(choices.rest).map(name => [name, NAMES[name]]), value: rest, onChange: value => { void save({ rest: value }); } }), restNote,
      choiceField({ label: t('Give way to other programs'), options: choices.room.map(name => [name, NAMES[name]]), value: room, onChange: value => { void save({ room: value }); } }), roomNote,
      h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save({ room_for: names.input.value }).then(() => toast(t('Saved.'))); } } }, names.element, h('div', {}, button({ label: t('Save names'), type: 'submit' }))),
      choiceField({ label: t('Keep a chat model ready'), options: choices.model_rest.map(minutes => [minutes, minutes === '0' ? t('Not at all') : many(Number(minutes), '{n} minute', '{n} minutes')]), value: settings.model_rest, onChange: value => { void save({ model_rest: value }); } }),
      h('p', { class: 'soft small' }, t('After an answer, a model stays in the memory for this long, so that the next answer begins at once. If a game or other heavy work needs the computer, Veil frees it immediately.')),
      switchField({ label: t('Use the graphics card for chats'), checked: settings.model_cards, onChange: value => { void save({ model_cards: value }); } }).element);
  };
  void attempt(async () => draw(await api('/api/computer')));
  return section(t('Performance'), 'gauge', area, h('div', { class: 'stack stack-tight' }, restartButton(), h('p', { class: 'soft small' }, t('If something hangs or feels slow, Veil can begin afresh. Your settings and saved items stay.'))));
}
