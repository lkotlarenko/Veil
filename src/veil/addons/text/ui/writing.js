/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What somebody who writes wants to know: how long, how hard, and which words come again and again.

const EXACT = 200_000; // Characters. Above this, only simple counting is quick enough.
const READING = 230; // Words in a minute.
const SPEAKING = 140;
const MAX_LONG = 160;
const WORD = /[\p{L}\p{N}][\p{L}\p{M}\p{N}'\u2019\-]*/gu;

/** @param {string} text */
function sentencesOf(text) {
  if (text.length <= EXACT && typeof Intl.Segmenter === 'function') return [...new Intl.Segmenter(undefined, { granularity: 'sentence' }).segment(text)].flatMap(({ segment }) => segment.split(/\n{2,}/)).filter(part => /[\p{L}\p{N}]/u.test(part));
  return text.split(/(?<=[.!?\u2026\u3002])\s+|\n{2,}/).filter(part => /[\p{L}\p{N}]/u.test(part));
}

/** @param {string} text */
function* wordsOf(text) {
  if (text.length <= EXACT && typeof Intl.Segmenter === 'function') {
    for (const { segment, isWordLike } of new Intl.Segmenter(undefined, { granularity: 'word' }).segment(text)) if (isWordLike) yield segment;
  } else for (const [word] of text.matchAll(WORD)) yield word;
}

/** @param {string} text @param {{ most: number, shortest: number }} options */
export function statistics(text, { most, shortest }) {
  /** @type {Map<string, number>} */
  const seen = new Map();
  let words = 0;
  let letters = 0;
  for (const word of wordsOf(text)) {
    words += 1;
    const length = [...word].length;
    letters += length;
    if (length < shortest) continue;
    const key = word.toLocaleLowerCase();
    seen.set(key, (seen.get(key) || 0) + 1);
  }
  const sentences = sentencesOf(text);
  let longest = '';
  let size = 0;
  for (const sentence of sentences) { let count = 0; for (const _ of sentence.matchAll(WORD)) count += 1; if (count > size) [longest, size] = [sentence.trim(), count]; }
  return {
    words, sentences: sentences.length,
    paragraphs: text.split(/\n[ \t]*\n/).filter(part => part.trim()).length,
    different: seen.size,
    reading: words / READING, speaking: words / SPEAKING,
    perSentence: sentences.length ? words / sentences.length : 0, perWord: words ? letters / words : 0,
    longest: { words: size, text: longest.length > MAX_LONG ? `${longest.slice(0, MAX_LONG)}\u2026` : longest },
    top: [...seen].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, most).map(([word, count]) => ({ word, count })),
  };
}
