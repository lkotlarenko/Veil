/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How small, in which format, and everything else that can be chosen. A preset is enough for most people.

import { t } from '../../kit/i18n.js';

/**
 * ``quality`` is the CRF of H.264. The server translates it for the other formats.
 * @typedef {{ preset: string, by: 'quality' | 'size', target: string, codec: string, quality: number, short_side: string, max_rate: string,
 *   sound: string, picture: string, graphics: boolean }} Choice
 * @typedef {{ formats: string[], graphics: string[], best: number, crf: Record<string, number[]> }} Ways
 */

const PRESETS = [
  { id: 'small', name: t('Smaller for sharing'), help: t('For messages and e-mail. Videos in 720p.'), icon: 'cloud-download' },
  { id: 'balanced', name: t('Balanced'), help: t('Looks good on every screen. Videos up to 1080p.'), icon: 'gauge' },
  { id: 'high', name: t('No visible loss'), help: t('Hard to tell from the original. The size of the picture stays.'), icon: 'star' },
  { id: 'archive', name: t('For keeping'), help: t('Saves space in your collection, with the original sound. Videos in HEVC, which older devices cannot play.'), icon: 'archive' },
  { id: 'target', name: t('Target size'), help: t('Each file becomes at most as large as you say.'), icon: 'shrink' },
  { id: 'custom', name: t('Custom settings'), help: t('Choose the format, the quality and more.'), icon: 'sliders-horizontal' },
];
/** What the presets stand for, as in plan.py. @type {Record<string, Partial<Choice>>} */
const MEANING = {
  small: { by: 'quality', codec: 'h264', quality: 28, short_side: '720', max_rate: '30', sound: 'aac' },
  balanced: { by: 'quality', codec: 'h264', quality: 25, short_side: '1080', max_rate: '60', sound: 'aac' },
  high: { by: 'quality', codec: 'h264', quality: 18, short_side: '0', max_rate: '0', sound: 'aac' },
  archive: { by: 'quality', codec: 'hevc', quality: 20, short_side: '0', max_rate: '0', sound: 'copy' },
  target: { by: 'size', codec: 'h264', short_side: '0', max_rate: '30', sound: 'aac' },
};
/** @type {[string, string][]} */
const SIZES = [['8', '8 MB'], ['25', '25 MB'], ['50', '50 MB'], ['100', '100 MB'], ['', t('Other')]];
/** @type {[string, string][]} */
export const FORMATS = [['h264', 'H.264'], ['hevc', 'HEVC (H.265)'], ['av1', 'AV1'], ['vp9', 'VP9']];
/** @type {Record<string, string>} */
const ABOUT = {
  h264: t('Plays everywhere.'),
  hevc: t('About a third smaller. Plays on most devices of the last years.'),
  av1: t('The smallest files. Plays in new browsers and on new devices.'),
  vp9: t('Small files in the format WebM, made for browsers. Takes the longest.'),
};
/** @type {[string, string][]} */
const SIDES = [['0', t('Keep')], ['1080', '1080p'], ['720', '720p'], ['480', '480p'], ['', t('Other')]];
/** @type {[string, string][]} */
const RATES = [['0', t('Keep')], ['60', '60'], ['30', '30'], ['24', '24']];
/** @type {[string, string][]} */
const SOUNDS = [['copy', t('Same as original')], ['aac', 'AAC'], ['opus', 'Opus'], ['none', t('No sound')]];
/** @type {[string, string][]} */
const PICTURES = [['auto', t('Automatic')], ['jpg', 'JPG'], ['webp', 'WebP'], ['avif', 'AVIF']];
const LEAST = 14;
const MOST = 38;

/** @param {number} quality */
const inWords = quality => (quality <= 18 ? t('excellent') : quality <= 22 ? t('very good') : quality <= 26 ? t('good') : quality <= 31 ? t('fair') : t('low'));

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {() => void} changed
 */
export function createSettings(host, changed) {
  const { h, fill, textField, choiceField, switchField, sliderField, presetCards } = host;
  /** @type {Choice} */
  let now = { preset: 'balanced', by: 'quality', target: '25', codec: 'h264', quality: 25, short_side: '1080', max_rate: '60', sound: 'aac', picture: 'auto', graphics: false };
  /** @type {Ways} */
  let ways = { formats: FORMATS.map(([id]) => id), graphics: [], best: LEAST, crf: {} };
  let otherSize = false;
  let otherSide = false;

  const cards = h('div', { class: 'fill' });
  const sizes = h('div', { class: 'stack fill' });
  const more = h('div', { class: 'stack fill' });
  const details = h('details', { class: 'fill' }, h('summary', {}, t('All settings')), more);
  const element = h('div', { class: 'stack fill' }, cards, sizes, details, h('p', { class: 'soft small' }, t('Pictures that move still move afterwards.')));

  /** Change one thing by hand. Then it is no longer the preset. @param {Partial<Choice>} what @param {boolean} [again] draw the fields again */
  const set = (what, again = false) => {
    now = { ...now, ...what };
    if (now.preset !== 'custom') { now.preset = 'custom'; drawCards(); }
    if (again) { drawSizes(); drawMore(); }
    changed();
  };
  const drawCards = () => fill(cards, presetCards({ label: t('How much smaller?'), presets: PRESETS, value: now.preset, onChange: choose }));
  /** @param {string} preset */
  function choose(preset) {
    now = { ...now, ...MEANING[preset], preset };
    otherSide = false;
    if (preset === 'custom') details.open = true;
    drawSizes();
    drawMore();
    changed();
  }

  function drawSizes() {
    sizes.hidden = now.by !== 'size';
    if (sizes.hidden) { fill(sizes); return; }
    otherSize ||= !SIZES.some(([value]) => value === now.target);
    const other = textField({ label: t('Size in MB'), type: 'number', steps: true, inputMode: 'numeric', min: 1, max: 4000, value: now.target, on: { input: () => { now.target = other.input.value; changed(); } } });
    other.element.hidden = !otherSize;
    fill(sizes, choiceField({ label: t('Maximum size of each file'), options: SIZES, value: otherSize ? '' : now.target, onChange: value => { otherSize = !value; other.element.hidden = !otherSize; now.target = value || other.input.value; changed(); } }), other.element);
  }

  function drawMore() {
    const about = h('p', { class: 'soft small' });
    const card = switchField({ label: t('Use the graphics card'), help: t('Much faster, but the files become larger for the same quality.'), checked: now.graphics, onChange: graphics => set({ graphics }) });
    const format = () => {
      about.textContent = ABOUT[now.codec];
      card.element.hidden = !ways.graphics.includes(now.codec);
    };
    const quality = sliderField({
      label: t('Quality'), min: LEAST, max: MOST, value: LEAST + MOST - now.quality, usual: LEAST + MOST - 25, text: place => {
        const value = LEAST + MOST - place;
        return `${inWords(value)} (CRF ${ways.crf[now.codec]?.[value - ways.best] ?? value})`;
      }, changed: place => set({ quality: LEAST + MOST - place }),
    });
    otherSide ||= !SIDES.some(([value]) => value === now.short_side);
    const side = textField({ label: t('Shorter side in pixels'), type: 'number', steps: true, step: 2, inputMode: 'numeric', min: 120, max: 4320, value: otherSide ? now.short_side : '540', on: { input: () => set({ short_side: side.input.value }) } });
    side.element.hidden = !otherSide;
    fill(more,
      choiceField({ label: t('Priority'), options: [['quality', t('Quality')], ['size', t('File size')]], value: now.by, onChange: by => { quality.element.hidden = by === 'size'; now.by = by; drawSizes(); set({}); } }), quality.element,
      h('div', { class: 'stack stack-tight fill' }, choiceField({ label: t('Video format'), options: FORMATS.filter(([id]) => ways.formats.includes(id)), value: now.codec, onChange: codec => { set({ codec }); quality.set(LEAST + MOST - now.quality); format(); } }), about), card.element,
      choiceField({ label: t('Video resolution'), options: SIDES, value: otherSide ? '' : now.short_side, onChange: value => { otherSide = !value; side.element.hidden = !otherSide; set({ short_side: value || side.input.value }); } }), side.element,
      choiceField({ label: t('Maximum frame rate'), options: RATES, value: now.max_rate, onChange: value => set({ max_rate: value }) }),
      choiceField({ label: t('Video sound'), options: SOUNDS, value: now.sound, onChange: sound => set({ sound }) }),
      choiceField({ label: t('Picture format'), options: PICTURES, value: now.picture, onChange: picture => set({ picture }) }));
    quality.element.hidden = now.by === 'size';
    format();
  }

  drawCards();
  drawSizes();
  drawMore();
  return {
    element,
    /** Learn what this computer can do. The page works without it. */
    load: async () => {
      ways = await host.api('ways');
      if (!element.contains(document.activeElement)) drawMore();
    },
    /** Take settings that a check found better. @param {{ quality?: number, target?: number, short_side?: number }} better */
    improve: better => {
      set({ ...(better.quality && { quality: better.quality }), ...(better.target && { target: String(better.target) }), ...(better.short_side && { short_side: String(better.short_side) }) }, true);
    },
    /** @param {number} quality @param {string} codec */
    describe: (quality, codec) => `${inWords(quality)} (CRF ${ways.crf[codec]?.[quality - ways.best] ?? quality})`,
    read: () => {
      const target = now.by === 'size' ? Number(now.target) : 0;
      if (now.by === 'size' && !(Number.isInteger(target) && target >= 1 && target <= 4000)) return t('Enter a whole number between 1 and 4000.');
      if (now.preset !== 'custom') return { preset: now.preset, ...(target && { target }) };
      const side = Number(now.short_side);
      if (side !== 0 && !(Number.isInteger(side) && side >= 120 && side <= 4320)) return t('Enter a whole number between 120 and 4320.');
      const { codec, quality, sound, picture, graphics } = now;
      return { preset: 'custom', target, codec, quality, short_side: side, max_rate: Number(now.max_rate), sound, picture, graphics: graphics && ways.graphics.includes(codec) };
    },
  };
}
