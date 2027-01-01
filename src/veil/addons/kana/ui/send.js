/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Gives characters to an addon that keeps cards for learning.

import { many, t } from '../../kit/i18n.js';
import { pictureOf } from './glyph.js';
import { characters } from './parts.js';

/** The server takes this many at once. */
const PART = 40;

/** Put the weakest characters into the deck of their own, without a question. @param {import('./parts.js').Desk} desk @returns {Promise<string>} the name of the addon that has them, or nothing */
export async function keepWeak(desk) {
  const [keeper] = desk.state.keepers;
  const ids = desk.state.weakest.slice(0, PART);
  if (!keeper || !ids.length) return '';
  try {
    await desk.host.api('cards', { to: keeper.id, ids, pictures: Object.fromEntries(ids.map(id => [id, pictureOf(desk.host, desk.get(id).sign)])), weak: true });
    return keeper.name;
  } catch { return ''; } // The next round tries it again.
}

/** @param {import('./parts.js').Desk} desk */
export async function openSend(desk) {
  const { host, content, state } = desk;
  const { h, button, fill } = host;
  const [keeper] = state.keepers;
  if (!keeper) return;
  const all = (/** @type {string} */ script) => content.kana.filter(kana => kana.script === script).map(kana => kana.id);
  const chosen = desk.chosen().flatMap(row => row.kana.map(kana => kana.id));
  const words = desk.readable().map(word => word.kana);
  const loanwords = content.loanwords.map(word => word.kana);
  const phrases = content.phrases.filter(desk.knows).map(phrase => phrase.kana);
  /** ``set`` is a list of words or sentences instead of characters. @type {{ key: string, label: string, note: string, ids: string[], set?: string }[]} */
  const sets = [
    { key: 'rows', label: t('What I practise now'), note: characters(chosen.length), ids: chosen },
    { key: 'h', label: t('All hiragana'), note: characters(all('h').length), ids: all('h') },
    { key: 'k', label: t('All katakana'), note: characters(all('k').length), ids: all('k') },
    { key: 'weak', label: t('My weakest characters'), note: state.weakest.length ? t`${characters(state.weakest.length)}, in a deck of their own` : t('Practise a little first. Then Veil knows which ones they are.'), ids: state.weakest },
    { key: 'words', set: 'words', label: t('Words that I can read'), note: words.length ? many(words.length, '{n} word', '{n} words') : t('Practise a few rows first.'), ids: words },
    { key: 'loanwords', set: 'loanwords', label: t('Loanwords'), note: many(loanwords.length, '{n} word', '{n} words'), ids: loanwords },
    { key: 'phrases', set: 'phrases', label: t('Sentences that I can read'), note: phrases.length ? many(phrases.length, '{n} sentence', '{n} sentences') : t('Practise a few rows first.'), ids: phrases },
  ];
  let set = sets[0];
  let writing = false;
  let stopped = false;
  const options = sets.map(item => h('button', { type: 'button', class: 'preset', disabled: !item.ids.length, 'aria-pressed': item === set, on: { click: () => {
    set = item;
    options.forEach((option, index) => option.setAttribute('aria-pressed', String(sets[index] === set)));
    more.element.hidden = !!set.set;
  } } }, h('strong', {}, item.label), h('span', { class: 'small soft' }, item.note)));
  const more = host.switchField({ label: t('Also ask me to write them'), help: t('Adds a second card for each character that shows only the sound.'), checked: writing, onChange: value => { writing = value; } });
  const always = host.switchField({ label: t('Keep my weakest characters there'), help: t('After each round, Veil brings the deck of your weakest characters up to date.'), checked: state.prefs.keep, onChange: keep => { void host.attempt(() => desk.prefer({ keep })); } });
  const bar = h('progress', { class: 'progress', 'aria-label': t('Progress'), max: 1, value: 0, hidden: true });
  const status = h('p', { role: 'status' });
  const go = button({ label: t`Add to ${keeper.name}`, icon: 'layers', kind: 'primary', onClick: () => { void send(); } });
  const actions = h('div', { class: 'dialog-actions' }, go);
  const dialog = host.openDialog({ title: t`Practise in ${keeper.name}`, content: [
    h('p', { class: 'soft' }, t(t`Each character becomes a card with its sound, a memory aid, words and its strokes. Cards that are there already are only brought up to date. What you learned and what you changed yourself stays.`)),
    h('div', { class: 'presets', role: 'group', 'aria-label': t('Which characters') }, options), more.element, always.element, bar, status, actions] });
  dialog.body.classList.add('fill');

  const send = async () => {
    go.disabled = true;
    options.forEach(option => { option.disabled = true; });
    more.input.disabled = true;
    bar.hidden = false;
    const { ids, key, set: list } = set;
    /** @type {Record<string, number>} */
    const sum = { added: 0, changed: 0, same: 0, own: 0 };
    let done = 0;
    const worked = await host.attempt(async () => {
      while (done < ids.length && !stopped) {
        const part = ids.slice(done, done + PART);
        status.textContent = t`${done} of ${ids.length} …`;
        const kept = await host.api('cards', list ? { to: keeper.id, set: list, words: part }
          : { to: keeper.id, ids: part, pictures: Object.fromEntries(part.map(id => [id, pictureOf(host, desk.get(id).sign)])), weak: key === 'weak', writing });
        for (const name of Object.keys(sum)) sum[name] += kept[name];
        done += part.length;
        bar.value = done / ids.length;
      }
    });
    if (stopped) return;
    if (!worked) { status.textContent = t`${done} of ${ids.length} were added. You can try again: nothing comes twice.`; go.disabled = false; return; }
    const parts = [sum.added && t`${sum.added} new`, sum.changed && t`${sum.changed} brought up to date`, sum.same && t`${sum.same} were up to date already`, sum.own && t`${sum.own} keep your own text`].filter(Boolean);
    status.textContent = t`Done: ${parts.join(', ')}.`;
    const open = button({ label: t`Open ${keeper.name}`, icon: 'layers', kind: 'primary', onClick: () => { dialog.close(); location.hash = `#/${keeper.id}`; } });
    fill(actions, button({ label: t('Close'), onClick: dialog.close }), open);
    open.focus();
  };
  await dialog.closed;
  stopped = true;
}

/** Give words, kanji and sentences of the learning path to an addon with cards. @param {import('./parts.js').Desk} desk @param {string[]} things */
export async function sendThings(desk, things) {
  const { host, state } = desk;
  const [keeper] = state.keepers;
  const words = [...new Set(things)];
  if (!keeper || !words.length) return;
  let added = 0;
  const worked = await host.attempt(async () => {
    for (let at = 0; at < words.length; at += PART) added += (await host.api('cards', { to: keeper.id, set: 'path', words: words.slice(at, at + PART) })).added;
  });
  if (worked) host.toast(added ? many(added, `{n} new card in ${keeper.name}.`, `{n} new cards in ${keeper.name}.`) : t`These cards are in ${keeper.name} already.`);
}
