/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Gives characters to an addon that keeps cards for learning.

import { pictureOf } from './glyph.js';
import { characters } from './parts.js';

/** The server takes this many at once. */
const PART = 40;

/** @param {import('./parts.js').Desk} desk */
export async function openSend(desk) {
  const { host, content, state } = desk;
  const { h, button, fill } = host;
  const [keeper] = state.keepers;
  if (!keeper) return;
  const all = (/** @type {string} */ script) => content.kana.filter(kana => kana.script === script).map(kana => kana.id);
  const chosen = desk.chosen().flatMap(row => row.kana.map(kana => kana.id));
  /** @type {{ key: string, label: string, note: string, ids: string[] }[]} */
  const sets = [
    { key: 'rows', label: 'What I practise now', note: characters(chosen.length), ids: chosen },
    { key: 'h', label: 'All hiragana', note: characters(all('h').length), ids: all('h') },
    { key: 'k', label: 'All katakana', note: characters(all('k').length), ids: all('k') },
    { key: 'weak', label: 'My weakest characters', note: state.weakest.length ? `${characters(state.weakest.length)}, in a deck of their own` : 'Practise a little first. Then Veil knows which ones they are.', ids: state.weakest },
  ];
  let set = sets[0];
  let writing = false;
  let stopped = false;
  const options = sets.map(item => h('button', { type: 'button', class: 'preset', disabled: !item.ids.length, 'aria-pressed': item === set, on: { click: () => {
    set = item;
    options.forEach((option, index) => option.setAttribute('aria-pressed', String(sets[index] === set)));
  } } }, h('strong', {}, item.label), h('span', { class: 'small soft' }, item.note)));
  const more = host.switchField({ label: 'Also ask me to write them', help: 'Adds a second card for each character that shows only the sound.', checked: writing, onChange: value => { writing = value; } });
  const bar = h('progress', { class: 'progress', 'aria-label': 'Progress', max: 1, value: 0, hidden: true });
  const status = h('p', { role: 'status' });
  const go = button({ label: `Add to ${keeper.name}`, icon: 'layers', kind: 'primary', onClick: () => { void send(); } });
  const actions = h('div', { class: 'dialog-actions' }, go);
  const dialog = host.openDialog({ title: `Practise in ${keeper.name}`, content: [
    h('p', { class: 'soft' }, `Each character becomes a card with its sound, a memory aid, words and its strokes. Cards that are there already are only brought up to date. What you learned and what you changed yourself stays.`),
    h('div', { class: 'presets', role: 'group', 'aria-label': 'Which characters' }, options), more.element, bar, status, actions] });
  dialog.body.classList.add('fill');

  const send = async () => {
    go.disabled = true;
    options.forEach(option => { option.disabled = true; });
    more.input.disabled = true;
    bar.hidden = false;
    const { ids, key } = set;
    /** @type {Record<string, number>} */
    const sum = { added: 0, changed: 0, same: 0, own: 0 };
    let done = 0;
    const worked = await host.attempt(async () => {
      while (done < ids.length && !stopped) {
        const part = ids.slice(done, done + PART);
        status.textContent = `${done} of ${ids.length} …`;
        const pictures = Object.fromEntries(part.map(id => [id, pictureOf(host, desk.get(id).sign)]));
        const kept = await host.api('cards', { to: keeper.id, ids: part, pictures, weak: key === 'weak', writing });
        for (const name of Object.keys(sum)) sum[name] += kept[name];
        done += part.length;
        bar.value = done / ids.length;
      }
    });
    if (stopped) return;
    if (!worked) { status.textContent = `${done} of ${ids.length} were added. You can try again: nothing comes twice.`; go.disabled = false; return; }
    const parts = [sum.added && `${sum.added} new`, sum.changed && `${sum.changed} brought up to date`, sum.same && `${sum.same} were up to date already`, sum.own && `${sum.own} keep your own text`].filter(Boolean);
    status.textContent = `Done: ${parts.join(', ')}.`;
    const open = button({ label: `Open ${keeper.name}`, icon: 'layers', kind: 'primary', onClick: () => { dialog.close(); location.hash = `#/${keeper.id}`; } });
    fill(actions, button({ label: 'Close', onClick: dialog.close }), open);
    open.focus();
  };
  await dialog.closed;
  stopped = true;
}
