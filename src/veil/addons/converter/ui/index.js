/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The options of the Converter. Everything else is the shared page for tools.

import { t } from '../../kit/i18n.js';

/** @typedef {{ edge: number, rate: number, colours: number, dither: string }} Motion */
/** @type {Record<string, string>} */
const TITLES = { image: t('Pictures become'), moving: t('Moving pictures become'), video: t('Videos become'), audio: t('Sound becomes') };
const KINDS = ['image', 'moving', 'video', 'audio'];
const CAN_MOVE = /\.(gif|webp|png|apng|avif)$/i;
const MOVES = ['gif', 'webp', 'apng'];
const FILMS = ['mp4', 'webm'];
/** @type {[string, string][]} */
const DITHERS = [['fine', t('Finely, for photos')], ['pattern', t('With a pattern')], ['none', t('Not at all, for drawings')]];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, presetCards, choiceField } = host;
  /** @type {Record<string, import('../../../web/static/components/preset-cards.js').Preset[]>} */
  let formats = {};
  let film = { edge: 480, rate: 15, seconds: 60 };
  /** @type {Record<string, string>} */
  const chosen = { image: 'jpg', moving: 'webp', video: 'mp4', audio: 'mp3' };
  /** @type {Record<string, Motion>} */
  const motion = { moving: { edge: 0, rate: 0, colours: 256, dither: 'fine' }, video: { edge: 480, rate: 15, colours: 256, dither: 'fine' } };
  /** What is known about the chosen files: whether each one moves. @type {Map<string, boolean>} */
  const known = new Map();
  let asking = false;
  const area = h('div', { class: 'stack fill' });
  let shown = '-';

  /** @param {string} name @param {number[]} values @param {(value: number) => string} text @returns {[string, string][]} */
  const numbers = (name, values, text) => [['0', name], .../** @type {[string, string][]} */ (values.map(value => [String(value), text(value)]))];
  /** Size, speed and colours, if the result moves. @param {string} kind */
  const details = kind => {
    const values = motion[kind];
    const format = chosen[kind];
    if (!values || (!MOVES.includes(format) && !(kind === 'moving' && FILMS.includes(format)))) return [];
    return [
      kind === 'video' && h('p', { class: 'soft' }, t`Without sound. The first ${film.seconds} seconds are used.`),
      choiceField({ label: t('Longer side'), options: numbers(t('As it is'), [1280, 720, 480, 320], value => `${value} px`), value: String(values.edge), onChange: value => { values.edge = Number(value); } }),
      choiceField({ label: t('Pictures each second'), options: numbers(t('All'), [25, 15, 10, 5], String), value: String(values.rate), onChange: value => { values.rate = Number(value); } }),
      format === 'gif' && choiceField({ label: t('Colours'), options: /** @type {[string, string][]} */ ([256, 128, 64, 32].map(value => [String(value), String(value)])), value: String(values.colours), onChange: value => { values.colours = Number(value); } }),
      format === 'gif' && choiceField({ label: t('Mix missing colours'), options: DITHERS, value: values.dither, onChange: value => { values.dither = value; } }),
    ];
  };
  /** One choice for each kind of file. @param {string} kind */
  const choice = kind => {
    const more = h('div', { class: 'stack fill' });
    fill(more, details(kind));
    return h('div', { class: 'stack fill' }, presetCards({ label: TITLES[kind], presets: formats[kind], value: chosen[kind], onChange: id => { chosen[kind] = id; fill(more, details(kind)); } }), more);
  };
  /** @param {string[]} kinds */
  const draw = kinds => {
    if (!formats.image || shown === kinds.join()) return; // Drawn as soon as the formats are known.
    shown = kinds.join();
    fill(area, kinds.length ? kinds.map(choice) : h('p', { class: 'soft' }, t('Choose files, and the fitting formats appear here.')));
  };
  /** Ask which files move. @param {import('../../../web/static/components/send-to.js').InputFile[]} files @param {() => void} changed */
  const look = async (files, changed) => {
    const open = files.filter(file => !known.has(file.ref));
    if (asking || !open.length) return;
    asking = true;
    const refs = open.filter(file => file.kind === 'image' && CAN_MOVE.test(file.name)).map(file => file.ref);
    /** @type {string[]} */
    let moving = [];
    try { if (refs.length) ({ moving } = await host.api('look', { files: refs })); } catch { /* The job explains what is wrong with a file. */ }
    for (const file of open) known.set(file.ref, moving.includes(file.ref));
    asking = false;
    if (refs.length) changed();
  };
  const page = host.fileTool({
    kinds: ['image', 'video', 'audio'],
    inside: t('Converted'),
    action: t('Convert'),
    reason: t('Videos and sound need FFmpeg, a free program. Pictures work without it.'),
    options: changed => ({
      element: area,
      update: files => {
        void look(files, changed);
        if (asking) return; // It is drawn when this is known, and not twice.
        const kinds = files.map(file => (known.get(file.ref) ? 'moving' : file.kind));
        draw(KINDS.filter(kind => kinds.includes(kind)));
      },
      read: () => (asking ? t('Looking at the pictures…') : { formats: chosen, motion }),
    }),
  });
  return { ...page, show: async path => {
    if (!formats.image) ({ formats, film } = await host.api('formats'));
    await page.show(path);
  } };
}
