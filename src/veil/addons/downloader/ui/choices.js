/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What to save, and what comes with it. The last choice comes back the next time, and others can be kept under a name.

import { LOCALE, t } from '../../kit/i18n.js';

/**
 * @typedef {{ sound: string, height: number, container: string, words: string[], chapters: boolean, cover: boolean }} Choice
 * @typedef {Choice & { id: number, name: string }} Preset
 * @typedef {{ sizes: { height: number, bytes: number }[], sound: { bytes: number } | null, words: { code: string, name: string, automatic: boolean }[], chapters: number, cover: boolean }} Offer
 */

const LAST = 'veil.downloader.choice';
/** @type {Record<number, string>} */
const NAMES = { 4320: '8K', 2160: '4K', 1440: '1440p', 1080: t('Full HD (1080p)'), 720: 'HD (720p)', 480: '480p', 360: '360p', 240: '240p', 144: '144p' };
/** @type {Record<number, string>} */
const HELP = { 4320: t('For very large screens'), 2160: t('For large televisions'), 1440: t('Sharper than Full HD'), 1080: t('Sharp on every usual screen'), 720: t('Good on phones and tablets'), 480: t('Small file'), 360: t('Smaller file'), 240: t('Very small file'), 144: t('The smallest file') };
const SOUNDS = [{ id: 'm4a', name: t('Only sound (M4A)'), help: t('Good quality') }, { id: 'mp3', name: t('Only sound (MP3)'), help: t('For older players') }, { id: 'opus', name: t('Only sound (Opus)'), help: t('The best quality for its size') }];
/** For a list, nobody knows before what each video offers. */
const USUAL = [0, 1080, 720, 480];
const LANGUAGES = ['en', 'pt', 'es', 'fr', 'de', 'it', 'ja', 'ko', 'zh'];
/** @type {Choice} */
const FIRST = { sound: '', height: 1080, container: '', words: [], chapters: true, cover: true };

/** @param {string} code */
function languageName(code) {
  try { return new Intl.DisplayNames(LOCALE, { type: 'language' }).of(code) || code; } catch { return code; }
}

/**
 * ``offer`` is what a video has, or nothing for a whole list. ``changed`` learns whether only sound is wanted.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ offer: Offer | null, presets: Preset[], changed: (sound: boolean) => void }} options
 */
export function createChoices(host, { offer, presets, changed }) {
  const { h, fill, button, presetCards, switchField, choiceField, manyField, sizeText, choose, askText, attempt, toast } = host;
  const element = h('div', { class: 'stack fill' });
  let own = presets;
  let choice = { ...FIRST };
  try { choice = { ...FIRST, ...JSON.parse(host.memory.getItem(LAST) || '{}') }; } catch { /* Then the first one. */ }

  const size = (/** @type {number} */ bytes) => (bytes ? t`, about ${sizeText(Number(bytes.toPrecision(2)))}` : '');
  const cards = [
    ...(offer ? offer.sizes : USUAL.map(height => ({ height, bytes: 0 }))).map(({ height, bytes }) => ({ id: `v${height}`, icon: 'film', name: height ? NAMES[height] || `${height}p` : offer ? t('Video') : t('Best quality'), help: `${height ? HELP[height] || t('Video') : offer ? t('As the website offers it') : t('As large as each video is')}${size(bytes)}` })),
    ...(!offer || offer.sound ? SOUNDS.map(sound => ({ ...sound, icon: 'file-music', help: `${sound.help}${sound.id === 'm4a' && offer?.sound ? size(offer.sound.bytes) : ''}` })) : []),
  ];
  /** The card for a choice that was perhaps made for another video: the same one, or the best that is not larger. */
  const cardFor = () => {
    if (choice.sound) return cards.find(card => card.id === choice.sound) || cards[0];
    const heights = cards.filter(card => card.id.startsWith('v')).map(card => Number(card.id.slice(1)));
    const best = !choice.height ? heights[0] : heights.find(height => height && height <= choice.height) ?? heights.at(-1);
    return cards.find(card => card.id === `v${best}`) || cards[0];
  };

  const languages = offer ? offer.words.map(({ code, name, automatic }) => ({ value: code, label: name && name !== code ? name : languageName(code), note: automatic ? t('written by a computer') : '' })) : LANGUAGES.map(code => ({ value: code, label: languageName(code) }));

  function draw() {
    const card = cardFor();
    const sound = !card.id.startsWith('v');
    choice = { ...choice, sound: sound ? card.id : '', height: sound ? choice.height : offer && !choice.height ? 0 : Number(card.id.slice(1)) };
    const cover = switchField({ label: t('Cover and names'), help: sound ? t('The picture, the title, the artist and the album are put into the file.') : t('The picture and the title are put into the file.'), checked: choice.cover, onChange: on => { choice.cover = on; } });
    const chapters = switchField({ label: t('Chapters'), help: t('Players can then jump to the parts of it.'), checked: choice.chapters, onChange: on => { choice.chapters = on; } });
    const more = h('details', { class: 'dl-more', open: open(), on: { toggle: () => { wasOpen = more.open; } } }, h('summary', {}, t('More choices')), h('div', { class: 'stack fill' },
      cover.element, (!offer || offer.chapters > 0) && chapters.element,
      !sound && languages.length > 0 && manyField({ label: offer ? t('Subtitles') : t('Subtitles, if a video has them'), options: languages, chosen: choice.words, onChange: words => { choice.words = words.slice(0, 10); } }),
      !sound && choiceField({ label: t('Kind of file'), options: [['', t('Automatic')], ['mp4', 'MP4'], ['mkv', 'MKV']], value: choice.container, onChange: container => { choice.container = container; } })));
    fill(element, presetCards({ label: t('What to save'), presets: cards, value: card.id, onChange: id => {
      const only = !id.startsWith('v');
      choice.sound = only ? id : '';
      if (!only) choice.height = Number(id.slice(1));
      if (only !== sound) { draw(); /** @type {HTMLElement | null} */ (element.querySelector('.preset[aria-pressed="true"]'))?.focus(); }
    } }), more, h('div', {}, button({ label: t('My choices'), icon: 'star', onClick: () => { void openOwn(); } })));
    changed(sound);
  }
  let wasOpen = false;
  const open = () => wasOpen;

  async function openOwn() {
    const next = await choose(t('My choices'), [
      ...own.map(preset => ({ value: String(preset.id), label: preset.name, note: describe(preset), icon: preset.sound ? 'file-music' : 'film' })),
      { value: 'save', label: t('Keep the present choices…'), note: t('Under a name, for the next time.'), icon: 'plus' },
      ...(own.length ? [{ value: 'remove', label: t('Delete one…'), icon: 'trash' }] : []),
    ]);
    if (next === 'save') await askText({ title: t('Keep the present choices'), label: t('Name'), help: t('For example “Music for the car”.'), value: '', confirm: t('Save'), maxLength: 40 }, async name => { own = (await host.api('preset', { name, ...choice })).presets; toast(t('Saved.')); });
    else if (next === 'remove') {
      const gone = await choose(t('Which one should be deleted?'), own.map(preset => ({ value: preset.id, label: preset.name, icon: 'trash', danger: true })));
      if (gone !== undefined) await attempt(async () => { own = (await host.api('preset/remove', { id: gone })).presets; });
    } else if (next) {
      const { sound, height, container, words, chapters, cover } = /** @type {Preset} */ (own.find(preset => String(preset.id) === next));
      choice = { sound, height, container, words: [...words], chapters, cover };
      draw();
    }
  }

  draw();
  return {
    element,
    /** What the server needs. It is also remembered for the next time. @returns {Choice} */
    value: () => {
      host.memory.setItem(LAST, JSON.stringify(choice));
      const known = new Set(languages.map(({ value }) => value));
      return { ...choice, height: choice.sound ? 0 : choice.height, words: choice.sound ? [] : choice.words.filter(code => known.has(code)) };
    },
  };
}

/** @param {Choice} choice */
function describe({ sound, height, container, words, chapters, cover }) {
  const kind = sound ? SOUNDS.find(({ id }) => id === sound)?.name : height ? NAMES[height] || `${height}p` : t('Best quality');
  return [kind, container.toUpperCase(), words.map(languageName).join(', '), chapters && t('Chapters'), cover && t('Cover and names')].filter(Boolean).join(' · ');
}
