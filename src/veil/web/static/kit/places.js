/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Places in a text on the page, counted in letters from its start. They stay right when the text looks different, and
// they are the same as in core/text/blocks.py.

/** @typedef {{ node: Text, start: number }} Part */

/** @param {Element} root */
export function createPlaces(root) {
  /** @type {Part[]} */
  let parts = [];
  let total = 0;

  const refresh = () => {
    parts = [];
    total = 0;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = /** @type {Text} */ (node);
      if (!text.length) continue;
      parts.push({ node: text, start: total });
      total += text.length;
    }
  };
  refresh();

  /** The part with a letter. @param {number} letter */
  const partAt = letter => {
    let [low, high] = [0, parts.length - 1];
    while (low < high) { const middle = (low + high + 1) >> 1; if (parts[middle].start <= letter) low = middle; else high = middle - 1; }
    return parts[low];
  };
  /** @param {number} start @param {number} finish @returns {Range | null} */
  const range = (start, finish) => {
    if (!parts.length || start >= finish || start >= total) return null;
    const [first, last] = [partAt(Math.max(0, start)), partAt(Math.min(finish, total) - 1)];
    const found = document.createRange();
    found.setStart(first.node, Math.max(0, start) - first.start);
    found.setEnd(last.node, Math.min(finish, total) - last.start);
    return found;
  };

  return {
    refresh, range,
    length: () => total,
    /** Where something begins, in letters. @param {Node} node @param {number} [offset] */
    of: (node, offset = 0) => {
      if (!root.contains(node)) return 0;
      const before = document.createRange();
      before.setStart(root, 0);
      before.setEnd(node, offset);
      return before.toString().length;
    },
    /** Where one letter is on the screen. A letter that takes no room counts as the next one that does. @param {number} letter @returns {DOMRect | null} */
    box: letter => {
      for (let at = Math.max(0, Math.min(letter, total - 1)); at < Math.min(total, letter + 80); at += 1) {
        const [box] = range(at, at + 1)?.getClientRects() || [];
        if (box && (box.width || box.height)) return box;
      }
      return null;
    },
    /**
     * Put an element around every part of a passage. The letters stay where they are.
     * @param {number} start @param {number} finish @param {() => HTMLElement} make @returns {HTMLElement[]}
     */
    wrap: (start, finish, make) => {
      /** @type {HTMLElement[]} */
      const made = [];
      for (const { node, start: from } of parts.filter(part => part.start < finish && part.start + part.node.length > start)) {
        const [begin, end] = [Math.max(0, start - from), Math.min(node.length, finish - from)];
        const piece = begin ? node.splitText(begin) : node;
        if (end - begin < piece.length) piece.splitText(end - begin);
        const around = make();
        piece.replaceWith(around);
        around.append(piece);
        made.push(around);
      }
      refresh();
      return made;
    },
    /** Take away what ``wrap`` made. @param {string} selector */
    unwrap: selector => {
      const found = root.querySelectorAll(selector);
      if (!found.length) return;
      for (const element of found) { const parent = element.parentNode; element.replaceWith(...element.childNodes); parent?.normalize(); }
      refresh();
    },
  };
}

/** @typedef {ReturnType<typeof createPlaces>} Places */

const BLOCKS = 'p, h1, h2, h3, h4, h5, h6, pre, .sheet-line';

/**
 * The sentences of a text, as places.
 * @param {Element} root @param {Places} places @param {string} language @returns {{ start: number, finish: number, text: string }[]}
 */
export function sentencesOf(root, places, language) {
  /** @type {(text: string) => { at: number, text: string }[]} */
  let cut = text => [...text.matchAll(/[^.!?…。！？]+(?:[.!?…。！？]+["'”’»)]*\s*|$)/g)].map(({ index, 0: piece }) => ({ at: index, text: piece }));
  if ('Segmenter' in Intl) {
    let segmenter = new Intl.Segmenter(undefined, { granularity: 'sentence' });
    try { segmenter = new Intl.Segmenter(language || undefined, { granularity: 'sentence' }); } catch { /* Books sometimes name a language that does not exist. */ }
    cut = text => [...segmenter.segment(text)].map(({ index, segment }) => ({ at: index, text: segment }));
  }
  /** @type {{ start: number, finish: number, text: string }[]} */
  const found = [];
  let [last, at] = [/** @type {Element | null} */ (null), 0];
  for (const block of root.querySelectorAll(BLOCKS)) {
    if (last?.contains(block)) continue;
    last = block;
    const text = block.textContent || '';
    if (!text.trim()) continue;
    at = places.of(block);
    for (const piece of cut(text)) {
      const words = piece.text.trim();
      if (!words) continue;
      const start = at + piece.at + piece.text.indexOf(words);
      found.push({ start, finish: start + words.length, text: words });
    }
  }
  return found;
}
