/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One message of a chat, also while it is being written.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createSteps } from './agent.js';
import { cited, markNumbers, sourcesOf } from './sources.js';
import { portrait } from './character.js';
import { placesFor, placesIn, withoutPlaces } from './places.js';
import { helpText, speedText } from './power.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Message} Message @typedef {import('./types.js').Attached} Attached */

const LONG = 20_000; // Characters. From here on, a growing answer is only drawn twice a second.

/** What a model does at the moment. @param {string} stage @param {number} [share] */
export function stageText(stage, share = 0) {
  const part = share > 0 && share < 1 ? ` ${share.toLocaleString(LOCALE, { style: 'percent' })}` : '';
  switch (stage) {
    case 'loading': return `${t('The model is being loaded…')}${part}`;
    case 'reading': return `${t('Reading…')}${part}`;
    case 'thought': return t('Thinking…');
    case 'text': return t('Writing…');
    case 'looking': return t('Searching the web…');
    case 'step': return t('Using a tool…');
    default: return t('Waiting for its turn…');
  }
}

/** @param {Host} host @param {Attached} file @param {(() => void)} [remove] */
export function fileChip(host, file, remove) {
  const { h, icon, button } = host;
  const note = file.kind === 'image' ? '' : file.cut ? t('Only the beginning fits') : many(file.letters, '{n} character', '{n} characters');
  return h('li', { class: 'chat-file' },
    file.picture ? h('img', { class: 'private', src: file.picture, alt: '', loading: 'lazy' }) : icon('file-text'),
    h('span', { class: 'stack stack-none' }, h('span', { class: 'cut' }, file.name), note && h('span', { class: 'soft small' }, note)),
    remove && button({ label: t`Remove ${file.name}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: remove }));
}

/**
 * @param {Host} host @param {Message} message
 * @param {{ again: () => void, edit: () => void, send: () => void, cards: (() => void) | null, turn: (to: number) => void, settle: (() => void) | null, decide: (steps: import('./agent.js').Decision[]) => Promise<unknown>, aloud: ReturnType<typeof import('./aloud.js').createAloud> }} does @param {import('./types.js').Person | null} [who] the character that answers. ``settle`` opens what can be done about a problem
 */
export function createMessage(host, message, does, who = null) {
  const { h, fill, icon, button } = host;
  const mine = message.role === 'user';
  let { text, thought } = message;
  const places = mine ? new Map() : placesIn(message.steps || []);
  let drawn = 0;
  let timer = 0;
  const words = h('div', { class: 'chat-words' });
  const thinking = h('div', { class: 'chat-thought-words soft' });
  const thoughts = h('details', { class: 'chat-thought', hidden: !thought }, h('summary', {}, t('What the model thought')), thinking);
  const foot = h('div', { class: 'chat-after' });
  const copy = (/** @type {string} */ value) => { void host.copyText(value); };
  const draw = () => {
    clearTimeout(timer);
    timer = 0;
    drawn = Date.now();
    // What somebody wrote is shown as it is. Only models write Markdown on purpose.
    fill(words, mine ? h('p', { class: 'chat-plain' }, host.linked(text)) : text && host.markdown(cited(withoutPlaces(text, places), message.facts.sources || []), { copy }));
    if (message.facts.sources) markNumbers([words], message.facts.sources);
    fill(thinking, thought && h('p', { class: 'chat-plain' }, thought));
    thoughts.hidden = !thought;
  };
  const later = () => {
    if (timer) return;
    const rest = (text.length > LONG ? 500 : 60) - (Date.now() - drawn);
    timer = window.setTimeout(draw, Math.max(0, rest));
  };
  const arrows = () => message.others.length > 1 && h('span', { class: 'chat-turns', role: 'group', 'aria-label': mine ? t('Versions of this question') : t('Versions of this answer') },
    button({ label: t('The one before'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', disabled: message.place === 1, onClick: () => does.turn(message.others[message.place - 2]) }),
    h('span', { class: 'small' }, t`${message.place} of ${message.others.length}`),
    button({ label: t('The next one'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', disabled: message.place === message.others.length, onClick: () => does.turn(message.others[message.place]) }));
  const facts = () => [who?.name === message.model ? '' : message.model, message.facts.helped ? helpText(message.facts.helped) : '', message.facts.speed && message.facts.helped ? speedText(message.facts.speed) : message.facts.speed ? t`${Math.max(1, Math.round(message.facts.speed * 0.75))} words per second` : ''].filter(Boolean).join(' · ');
  const notes = () => [
    message.facts.left_out ? many(message.facts.left_out, 'The chat has become long. The oldest message was left out.', 'The chat has become long. The {n} oldest messages were left out.') : '',
    message.facts.end === 'length' ? t('The answer stopped at the longest length that is allowed. Write “go on”, or allow longer answers.') : '',
    message.facts.helped?.fell ? t('The graphics card could not do all of it. Veil went on without losing your question.') : '',
    message.state === 'stopped' ? t('Stopped.') : '',
  ].filter(Boolean);
  const steps = mine ? null : createSteps(host, message, does.decide);
  const voice = mine ? null : does.aloud.part(message.id, () => withoutPlaces(text, places), who);
  const goals = () => (message.state === 'done' && places.size > 0 ? placesFor(text, places) : []);
  const finish = () => {
    draw();
    fill(foot,
      message.state === 'failed' && h('div', { class: 'chat-problem', role: 'alert' }, icon('info'), h('p', { class: 'grow' }, message.error), does.settle && button({ label: t('Show models'), onClick: does.settle })),
      goals().length > 0 && h('ul', { class: 'chat-places', 'aria-label': t('Places in Veil') }, goals().map(({ path, title }) => h('li', {}, h('a', { class: 'button', href: `#/${path}` }, icon('compass'), h('span', {}, title))))),
      !mine && sourcesOf(host, message.facts),
      notes().map(note => h('p', { class: 'soft small' }, note)),
      message.state !== 'writing' && message.state !== 'waiting' && h('div', { class: 'row chat-does' }, arrows(),
        text && button({ label: t('Copy'), icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => copy(text) }),
        button({ label: mine ? t('Change the question') : t('Change the answer'), icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: does.edit }),
        text && voice,
        !mine && button({ label: t('Answer again'), icon: 'refresh-cw', iconOnly: true, kind: 'quiet', onClick: does.again }),
        !mine && text && button({ label: t('Send the answer to…'), icon: 'send', iconOnly: true, kind: 'quiet', onClick: does.send }),
        !mine && text && does.cards && button({ label: t('Make cards of it'), icon: 'layers', iconOnly: true, kind: 'quiet', onClick: does.cards }),
        !mine && h('span', { class: 'soft small' }, facts())));
  };
  const element = h('li', { class: `chat-message ${mine ? 'mine' : ''}`, data: { message: String(message.id) } },
    !mine && who ? h('h2', { class: 'chat-who' }, portrait(host, who), h('span', { class: 'cut' }, who.name)) : h('h2', { class: 'hidden-label' }, mine ? t('You') : message.model || t('Answer')),
    message.files.length > 0 && h('ul', { class: 'chat-files' }, message.files.map(file => fileChip(host, file))), steps?.element, !mine && thoughts, words, foot);
  finish();
  return {
    element, message, steps,
    /** All of its words so far. */
    get text() { return text; },
    /** Where the next piece belongs. */
    get reached() { return { text: text.length, thought: thought.length }; },
    /** @param {{ text?: string, thought?: string }} more */
    grow: more => { text += more.text || ''; thought += more.thought || ''; later(); },
    /** @param {{ text: string, thought: string }} now */
    set: now => { ({ text, thought } = now); later(); },
    /** Show another element instead of the words, such as a field. @param {HTMLElement | null} other */
    replace: other => { if (other) { fill(words, other); foot.hidden = true; } else { foot.hidden = false; draw(); } },
    end: () => clearTimeout(timer),
  };
}
