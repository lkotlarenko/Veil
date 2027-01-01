/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a voice: what is there, how it sounds, and how fast it speaks. New voices are set up here, too.

import { choose } from '../kit/choose.js';
import { openDialog } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { LANGUAGE, t } from '../kit/i18n.js';
import { setupCard } from './programs.js';
import { BROWSER, browserVoices, createReader, readingOptions } from './reading.js';
import { sliderField } from './slider-field.js';

/** @typedef {import('./reading.js').Options} Options */
/** One voice in the list. @typedef {{ id: string, name: string, language: string, gender: string, source: string, from: string, place: string }} Row ``place`` says how far a text travels */

const SHOWN = 60; // Some systems have hundreds of voices. The filters find the others.
const KINDS = { kokoro: 'Kokoro', piper: 'Piper' };
const genders = () => /** @type {Record<string, string>} */ ({ female: t('Female voice'), male: t('Male voice') });
export const speedText = (/** @type {number} */ percent) => `${(percent / 100).toLocaleString(LANGUAGE, { minimumFractionDigits: 1, maximumFractionDigits: 2 })}×`;

/** What a language is called. @param {string} code */
function languageName(code) {
  try { return new Intl.DisplayNames([LANGUAGE], { type: 'language' }).of(code.replace('_', '-')) || code; } catch { return code; }
}

/** @param {Options} options @param {SpeechSynthesisVoice[]} own @returns {Row[]} */
function rowsOf(options, own) {
  return [
    ...options.voices.filter(voice => voice.ready).map(({ id, name, language, gender, engine }) => ({ id, name, language, gender, source: engine, from: KINDS[engine], place: '' })),
    ...options.services.flatMap(service => service.voices.map(name => ({ id: `service:${service.id}:${name}`, name, language: '', gender: '', source: service.id, from: service.name, place: service.where }))),
    ...own.map(voice => ({ id: `${BROWSER}${voice.voiceURI}`, name: voice.name, language: voice.lang, gender: '', source: 'browser', from: t('This browser'), place: voice.localService ? '' : 'cloud' })),
  ];
}

/** Remember what a button is for, to find it again after a change. @param {string} name @param {string} value @param {HTMLElement} element */
const marked = (name, value, element) => { element.dataset[name] = value; return element; };

/** What a chosen voice is called. @param {string} id @returns {Promise<string>} */
export async function voiceName(id) {
  if (!id) return t('The best one for the language');
  const [options, own] = await Promise.all([readingOptions(), browserVoices()]);
  return rowsOf(options, own).find(row => row.id === id)?.name || t('This voice is not here at the moment.');
}

/**
 * Let somebody choose a voice and a speed. Returns nothing if they changed their mind.
 * @param {{ voice: string, speed: number, usual?: string, owner: boolean }} now ``usual`` is what it is called to choose no voice, ``owner`` says whether this person can set up voices
 * @returns {Promise<{ voice: string, speed: number } | undefined>}
 */
export async function chooseVoice({ voice, speed, usual = t('The best one for the language'), owner }) {
  /** @type {Options} */
  let options = await readingOptions();
  const own = await browserVoices();
  /** @type {Row[]} */
  let rows = rowsOf(options, own);
  let chosen = voice;
  let pace = speed || options.speed;
  let done = false;
  const filters = { language: '', gender: '', source: '' };
  /** @type {ReturnType<typeof createReader> | null} */
  let playing = null;
  let heard = '';

  const list = h('div', { class: 'voice-list', role: 'group', 'aria-label': t('Voices') });
  const sieve = h('div', { class: 'row' });
  const note = h('p', { class: 'soft small', role: 'status' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const extra = h('div', { class: 'stack fill' });

  const silence = () => { const was = playing; playing = null; heard = ''; was?.stop(); };
  /** @param {Row} row */
  const listen = row => {
    const again = heard === row.id;
    silence();
    fill(problem);
    if (!again) {
      const reader = createReader({ voice: row.id, speed: pace, problem: error => fill(problem, explain(error)) });
      playing = reader;
      heard = row.id;
      const { samples } = options;
      reader.add(samples[(row.language || LANGUAGE).slice(0, 2).toLowerCase()] || samples.en);
      reader.finish();
      void reader.done.then(() => { if (playing === reader) { playing = null; heard = ''; drawSigns(); } });
    }
    drawSigns();
  };
  const drawSigns = () => {
    for (const one of /** @type {NodeListOf<HTMLButtonElement>} */ (list.querySelectorAll('[data-listen]'))) {
      const now = one.dataset.listen === heard;
      fill(one, icon(now ? 'square' : 'play'));
      one.setAttribute('aria-pressed', String(now));
    }
    for (const one of /** @type {NodeListOf<HTMLButtonElement>} */ (list.querySelectorAll('[data-voice]'))) {
      const now = one.dataset.voice === chosen;
      one.setAttribute('aria-pressed', String(now));
      one.querySelector('.voice-chosen')?.toggleAttribute('hidden', !now);
    }
  };
  /** @param {string} id @param {string} name @param {string} about @param {Row} [row] */
  const line = (id, name, about, row) => h('div', { class: 'voice-row' },
    h('button', { type: 'button', class: 'folder grow', 'aria-pressed': 'false', data: { voice: id }, on: { click: () => { chosen = id; drawSigns(); } } },
      h('span', { class: 'grow stack stack-none' }, h('span', { class: 'any-name' }, name), h('span', { class: 'soft small' }, about)), h('span', { class: 'voice-chosen', hidden: true }, icon('check'))),
    row && marked('listen', id, button({ label: t('Listen to it'), about: name, icon: 'play', iconOnly: true, kind: 'quiet', onClick: () => listen(row) })));
  const draw = () => {
    const fits = rows.filter(row => (!filters.language || !row.language || row.language.slice(0, 2).toLowerCase() === filters.language) && (!filters.gender || row.gender === filters.gender) && (!filters.source || row.source === filters.source));
    const at = fits.findIndex(row => row.id === chosen);
    const shown = at >= SHOWN ? [fits[at], ...fits.slice(0, SHOWN - 1)] : fits.slice(0, SHOWN);
    fill(list, line('', usual, t('Veil looks at the language of each text.')), shown.map(row => line(row.id, row.name,
      [row.language && languageName(row.language), genders()[row.gender], row.from, row.place === 'cloud' ? t('Sends the text to a cloud') : ''].filter(Boolean).join(' · '), row)));
    fill(note, fits.length > SHOWN ? t`${SHOWN} of ${fits.length} voices. Choose a language to see the others.` : !rows.length ? t('There are no voices yet.') : !fits.length ? t('No matches.') : '');
    drawSigns();
  };
  const languages = () => [...new Set(rows.map(row => row.language.slice(0, 2).toLowerCase()).filter(Boolean))].map(code => ({ value: code, label: languageName(code) })).sort((one, other) => one.label.localeCompare(other.label));
  const sources = () => [...new Map(rows.map(row => [row.source, row.from]))].map(([value, label]) => ({ value, label }));
  /** @param {'language' | 'gender' | 'source'} key @param {string} title @param {string} sign @param {() => { value: string, label: string }[]} known */
  const filter = (key, title, sign, known) => {
    const all = known();
    if (all.length < 2) return null;
    const name = all.find(one => one.value === filters[key])?.label;
    return marked('filter', key, button({ label: name ? `${title}: ${name}` : title, icon: sign, pressed: !!name, onClick: async () => {
      const next = await choose(title, [{ value: '', label: t('All') }, ...all], filters[key]);
      if (next !== undefined) { filters[key] = next; draw(); drawFilters(); }
      /** @type {HTMLElement | null} */ (sieve.querySelector(`[data-filter="${key}"]`))?.focus();
    } }));
  };
  const drawFilters = () => fill(sieve, filter('language', t('Language'), 'languages', languages), filter('gender', t('Kind of voice'), 'user', () => Object.entries(genders()).filter(([key]) => rows.some(row => row.gender === key)).map(([value, label]) => ({ value, label }))), filter('source', t('From'), 'layers', sources));
  const load = async () => { options = await readingOptions(); rows = rowsOf(options, own); drawFilters(); draw(); await drawExtra(); };
  const drawExtra = async () => {
    const packs = new Set(options.voices.filter(one => !one.ready).map(one => one.pack));
    if (!packs.size) { fill(extra); return; }
    if (!owner) { fill(extra, h('p', { class: 'soft small' }, t('The owner of this Veil can set up more voices.'))); return; }
    const card = options.voices.some(one => one.ready) ? null : await setupCard({ programs: ['speech'], reason: t('Natural voices need a free program. Your texts are then read by this computer, and nothing is sent anywhere.'), ready: () => { void load(); } }).catch(() => null);
    fill(extra, card || h('a', { class: 'button quiet', href: '#/settings/advanced' }, icon('cloud-download'), t('More voices')));
  };

  const slider = sliderField({ label: t('Speaking speed'), min: options.slowest, max: options.fastest, step: 5, value: pace, usual: 100, text: speedText, changed: next => { pace = next; } });
  const dialog = openDialog({ title: t('Voice'), content: [sieve, note, list, problem, extra], className: 'large voice-window', foot: [h('div', { class: 'grow' }, slider.element), button({ label: t('Use this voice'), kind: 'primary', onClick: () => { done = true; dialog.close(); } })] });
  dialog.body.classList.add('fill');
  extra.addEventListener('click', event => { if (event.target instanceof Element && event.target.closest('a')) dialog.close(); });
  drawFilters();
  draw();
  void drawExtra();
  /** @type {HTMLElement | null} */ (list.querySelector('[data-voice][aria-pressed="true"]') || list.querySelector('[data-voice]'))?.focus({ preventScroll: false });
  await dialog.closed;
  silence();
  return done ? { voice: chosen, speed: pace } : undefined;
}
