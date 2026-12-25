/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How much of the computer Veil may use, and when it steps back.

import { api } from '../kit/api.js';
import { toast } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { choiceField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';

/** @type {Record<string, string>} */
const NAMES = { Early: t('Early'), Soon: t('Soon'), Balanced: t('Balanced'), Late: t('Late'), Never: t('Never') };

/** @typedef {{ settings: { rest: string, room: string, room_for: string }, choices: { rest: Record<string, number>, room: string[] }, most_programs: number }} Computer */

/** @type {Record<string, string>} */
const ROOM = { Early: t('Veil steps back as soon as other programs do some work.'), Balanced: t('Veil steps back for games, recordings and other heavy work.'), Late: t('Veil only steps back if hardly anything is left for others.'), Never: t('Veil always works at once, but its helpers still let other programs go first.') };

export function computerSection() {
  const area = h('div', { class: 'stack fill' });
  /** @param {Computer} computer */
  const draw = ({ settings, choices, most_programs: most }) => {
    const restNote = h('p', { class: 'soft small' });
    const roomNote = h('p', { class: 'soft small' });
    /** @param {string} rest @param {string} room */
    const explainChoices = (rest, room) => {
      const seconds = choices.rest[rest];
      fill(restNote, seconds ? t`A tool that nobody uses hibernates after about ${Math.round(seconds / 60)} minutes: it closes and keeps nothing open. Veil learns how you use it, and waits longer if you often come back.` : t('A tool stays awake after its first use, until Veil is closed.'));
      fill(roomNote, ROOM[room]);
    };
    let { rest, room } = settings;
    const save = (/** @type {Record<string, string>} */ values) => attempt(async () => { ({ settings } = await api('/api/computer/settings', { values })); ({ rest, room } = settings); explainChoices(rest, room); });
    explainChoices(rest, room);
    const names = textField({ label: t('Programs that need the whole computer'), value: settings.room_for, maxLength: 300, autocomplete: 'off',
      help: t`For example a game or a recorder, as the system calls it. Put a comma between two names. Up to ${most} names.` });
    fill(area,
      choiceField({ label: t('Put unused tools to rest'), options: Object.keys(choices.rest).map(name => [name, NAMES[name]]), value: rest, onChange: value => { void save({ rest: value }); } }), restNote,
      choiceField({ label: t('Step back while this computer is busy'), options: choices.room.map(name => [name, NAMES[name]]), value: room, onChange: value => { void save({ room: value }); } }), roomNote,
      h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save({ room_for: names.input.value }).then(() => toast(t('Saved.'))); } } }, names.element, h('div', {}, button({ label: t('Save names'), type: 'submit' }))),
      h('div', {}, h('a', { class: 'button', href: '#/settings/health' }, icon('heart-pulse'), t('Server health'))));
  };
  void attempt(async () => draw(await api('/api/computer')));
  return section(t('Memory and speed'), 'gauge', area);
}
