/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Compresses a text into fewer characters, and opens it again.

import { LOCALE, many, number, t } from '../../kit/i18n.js';
import { fold, verdict } from './desk.js';
import { createRunner, Stopped } from './run.js';

/** @typedef {import('./dense.js').Density} Density */
/** @typedef {import('./pack.js').Size} Size */

/** Up to this length, the sizes follow while somebody types. */
const LIVE = 50_000;
const PATIENCE = 180_000;
/** @type {{ id: Density, name: string, about: string }[]} */
const DENSITIES = [
  { id: 'wide', name: t('Fewest characters'), about: 'Base65536' },
  { id: 'safe', name: t('Fewest, for older programs'), about: 'Base32768' },
  { id: 'letters', name: t('Ordinary letters'), about: 'Base2048' },
  { id: 'emoji', name: t('Emoji'), about: 'Base1024' },
  { id: 'ascii', name: t('Plain keyboard'), about: 'Base91' },
];

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function packTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const runner = createRunner(PATIENCE, t('This takes too long with this text. Try a smaller part of it.'));
  /** @type {Density} */
  let density = 'wide';
  let request = 0;
  /** @type {Record<Density, Size> | null} */
  let sizes = null;
  let original = 0;

  const status = h('p', { class: 'small', role: 'status' });
  const facts = h('dl', { class: 'tx-facts' });
  const rows = DENSITIES.map(({ id, name, about }) => {
    const size = h('span', { class: 'tx-size' });
    const row = h('button', { type: 'button', class: 'folder grow', 'aria-pressed': 'false', on: { click: () => { density = id; draw(); } } }, h('span', { class: 'grow stack stack-none' }, h('strong', {}, name), h('span', { class: 'soft small' }, about)), size);
    return { id, row, size };
  });
  const list = h('div', { class: 'tx-tools', role: 'group', 'aria-label': t('What the result is made of') }, rows.map(({ row }) => row));
  /** @param {string} name @param {string} value */
  const fact = (name, value) => h('div', {}, h('dt', {}, name), h('dd', {}, value));
  /** @param {Size} before @param {Size} after */
  const show = (before, after) => fill(facts, fact(t('Characters'), `${number(before.characters)} \u2192 ${number(after.characters)}`), fact(t('Bytes as UTF-8'), `${number(before.bytes)} \u2192 ${number(after.bytes)}`),
    before.characters > 0 && after.characters < before.characters && fact(t('Saved characters'), (1 - after.characters / before.characters).toLocaleString(LOCALE, { style: 'percent', maximumFractionDigits: 1 })));

  const draw = () => {
    for (const { id, row, size } of rows) {
      row.setAttribute('aria-pressed', String(id === density));
      fill(size, sizes ? many(sizes[id].characters, '{n} character', '{n} characters') : '');
    }
  };

  /** @param {boolean} busy */
  const working = busy => { stop.hidden = !busy; compress.disabled = decompress.disabled = busy; };
  /** @param {() => Promise<void>} work */
  const alone = async work => {
    request += 1;
    runner.stop();
    working(true);
    try { await work(); } finally { working(false); }
  };
  const compress = button({ label: t('Compress'), icon: 'minimize', kind: 'primary', onClick: () => alone(async () => {
    const chosen = density;
    /** @type {() => void} */
    let done = () => {};
    await desk.change(async part => {
      const { before, results } = await runner.run('pack', part);
      if (results[chosen].characters >= before.characters) throw new Error(t('This text would not get shorter this way, so it stays as it is.'));
      done = () => show(before, results[chosen]);
      return results[chosen];
    }, t('Compressed. Opening it again was tested, and nothing is lost.'), true);
    done();
  }) });
  const decompress = button({ label: t('Decompress'), icon: 'maximize', onClick: () => alone(async () => {
    /** @type {() => void} */
    let done = () => {};
    await desk.change(async part => { const found = await runner.run('unpack', part); done = () => show(found.before, found.after); return found; }, t('This is the original text again, character by character.'), true);
    done();
  }) });
  const stop = button({ label: t('Stop'), icon: 'x', onClick: () => { runner.stop(); desk.say(t('Stopped. Your text is as it was.')); } });

  stop.hidden = true;

  const measure = async () => {
    const mine = request += 1;
    const text = desk.text();
    sizes = null;
    draw();
    if (!text || text.length > LIVE) { fill(status, text ? t('Press Compress to see how short this text gets.') : t('Write or paste a text, and this shows how short it gets.')); return; }
    try {
      if (runner.busy()) return;
      const found = await runner.run('measure', text);
      if (mine !== request) return;
      sizes = found.sizes && found.sizes.results;
      original = found.sizes?.before.characters || 0;
      fill(status, found.packed ? t('This is a compressed text. Press Decompress to read it.') : t`Your text has ${many(original, '{n} character', '{n} characters')}. So long would it be:`);
      draw();
    } catch (error) { if (mine === request && !(error instanceof Stopped)) fill(status, host.explain(error)); }
  };
  let timer = 0;
  draw();
  return {
    element: h('div', { class: 'stack fill' },
      verdict(host, true, t('Nothing is lost.'), t('Decompress brings back exactly the same text. There is no password: whoever has Veil can read it.')),
      status, list, h('div', { class: 'tx-pairs' }, compress, decompress, stop), facts,
      fold(host, t('How this works'),
        h('p', { class: 'soft small' }, t('Veil guesses every next letter from what came before and from usual words in several languages, and only keeps what it could not guess. Then it writes the rest with thousands of different characters, so that each one holds more.')),
        h('p', { class: 'soft small' }, t('A checksum such as SHA-256 is something else: it only goes one way, and nobody can get the text back from it.')),
        h('p', { class: 'soft small' }, t('Some sites count rare characters twice, or do not accept them. “Ordinary letters” works almost everywhere, and “Plain keyboard” everywhere. Signs that your device cannot draw look like small boxes, but they still work.')))),
    update: () => { clearTimeout(timer); timer = window.setTimeout(() => { void measure(); }, 200); },
    stop: () => { clearTimeout(timer); request += 1; runner.stop(); },
  };
}
