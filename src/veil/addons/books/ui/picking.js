/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a passage in a book: with the mouse or a finger as everywhere, or sentence by sentence with buttons, which
// also works with a gamepad, a keyboard and a screen reader.

import { t } from '../../kit/i18n.js';
import { colourChoice } from './parts.js';

/** @typedef {{ section: number, start: number, finish: number, quote: string }} Passage */

/**
 * @param {{ host: import('./parts.js').Host, area: HTMLElement, way: () => import('./flow.js').Way, sentences: (section: number) => { start: number, finish: number, text: string }[],
 *   act: (action: 'mark' | 'note' | 'card' | 'copy' | 'aloud', passage: Passage, colour: string) => void, cards: () => boolean, closed: () => void }} options
 */
export function createPicking({ host, area, way, sentences, act, cards, closed }) {
  const { h, button } = host;
  /** @type {Passage | null} */
  let passage = null;
  /** The first and the last chosen sentence, when somebody uses the buttons. @type {[number, number] | null} */
  let chosen = null;
  let list = /** @type {ReturnType<typeof sentences>} */ ([]);
  let timer = 0;
  let pressed = false;

  /** @param {string} label @param {string} icon @param {() => void} onClick */
  const tool = (label, icon, onClick) => button({ label, icon, iconOnly: true, onClick });
  /** @param {'mark' | 'note' | 'card' | 'copy' | 'aloud'} action @param {string} [colour] */
  const run = (action, colour = 'yellow') => { const now = passage; close(); if (now) act(action, now, colour); };
  const said = h('span', { class: 'hidden-label', role: 'status' });
  const steps = h('div', { class: 'stage-buttons' }, tool(t('Sentence before'), 'arrow-up', () => move(-1)), tool(t('Next sentence'), 'arrow-down', () => move(1)), tool(t('Remove last sentence'), 'minus', () => grow(-1)), tool(t('Add next sentence'), 'plus', () => grow(1)));
  const cardButton = tool(t('Make a card'), 'layers', () => run('card'));
  const colours = colourChoice(host, '', colour => run('mark', colour));
  const bar = h('div', { class: 'stage-bar bk-picking', role: 'toolbar', 'aria-label': t('Chosen passage'), hidden: true }, steps, colours,
    h('div', { class: 'stage-buttons' }, tool(t('Write a note'), 'pencil', () => run('note')), cardButton, tool(t('Copy'), 'copy', () => run('copy')), tool(t('Read aloud from here'), 'volume-2', () => run('aloud')), tool(t('Close'), 'x', () => { close(); closed(); })), said);
  bar.addEventListener('pointerdown', event => { pressed = true; if (event.pointerType === 'mouse') event.preventDefault(); });
  addEventListener('pointerup', () => { setTimeout(() => { pressed = false; }, 400); }, { signal: host.signal });

  const open = () => { bar.parentElement?.toggleAttribute('data-picking', true); cardButton.hidden = !cards(); steps.hidden = !chosen; bar.hidden = false; };
  const close = () => {
    clearTimeout(timer);
    bar.parentElement?.removeAttribute('data-picking');
    const picked = chosen !== null;
    chosen = null; passage = null; list = []; bar.hidden = true; said.textContent = '';
    if (picked) getSelection()?.removeAllRanges(); else if (area.contains(getSelection()?.anchorNode ?? null)) getSelection()?.removeAllRanges();
  };

  // --- Sentence by sentence ---

  const show = async () => {
    if (!chosen || !passage) return;
    const [from, to] = chosen;
    passage = { section: passage.section, start: list[from].start, finish: list[to].finish, quote: list.slice(from, to + 1).map(({ text }) => text).join(' ') };
    const { section, start, finish } = passage;
    await way().reveal(section, start);
    const range = way().find(section)?.places.range(start, finish);
    const selection = getSelection();
    selection?.removeAllRanges();
    if (range) selection?.addRange(range);
    said.textContent = passage?.quote || '';
  };
  /** @param {number} step */
  const move = step => { if (!chosen) return; const next = Math.max(0, Math.min(list.length - 1, step < 0 ? chosen[0] - 1 : chosen[1] + 1)); chosen = [next, next]; void show(); };
  /** @param {number} step */
  const grow = step => { if (!chosen) return; chosen = [chosen[0], Math.max(chosen[0], Math.min(list.length - 1, chosen[1] + step))]; void show(); };

  /** What somebody selected in the usual way. */
  const read = () => {
    const selection = getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount || !selection.toString().trim()) return null;
    const range = selection.getRangeAt(0);
    if (!area.contains(range.commonAncestorContainer)) return null;
    const holder = (range.startContainer instanceof Element ? range.startContainer : range.startContainer.parentElement)?.closest('[data-section]');
    const section = Number(/** @type {HTMLElement | null} */ (holder)?.dataset.section ?? -1);
    const part = way().find(section);
    if (!part) return null;
    const start = part.places.of(range.startContainer, range.startOffset);
    // A passage that goes on in the next part of the book ends with this one.
    const finish = part.element.contains(range.endContainer) ? part.places.of(range.endContainer, range.endOffset) : part.places.length();
    const quote = part.places.range(start, finish)?.toString().trim() || '';
    return quote ? { section, start, finish, quote: selection.toString().trim() || quote } : null;
  };
  document.addEventListener('selectionchange', () => {
    if (chosen || !area.isConnected) return;
    clearTimeout(timer);
    timer = window.setTimeout(() => {
      if (chosen || pressed) return;
      const found = read();
      if (found) { passage = found; open(); } else if (!bar.hidden && !bar.contains(document.activeElement)) close();
    }, 220);
  }, { signal: host.signal });

  return {
    bar, close,
    active: () => !bar.hidden,
    /** Whether the arrows of a keyboard or a gamepad choose sentences now. */
    stepping: () => chosen !== null,
    move, grow,
    /** Begin with the first sentence that somebody sees. */
    begin: () => {
      const seen = way().seen();
      if (!seen) return;
      const { section, letter } = seen.at;
      list = sentences(section);
      // One that began on the page before would lead back there.
      const first = list.some(one => one.start >= letter) ? list.findIndex(one => one.start >= letter) : list.findIndex(one => one.finish > letter);
      if (first < 0) { list = []; host.toast(t('There is no text on this page.')); return; }
      chosen = [first, first];
      passage = { section, start: 0, finish: 0, quote: '' };
      open();
      void show();
      /** @type {HTMLElement | null} */ (steps.children[1])?.focus();
    },
  };
}
