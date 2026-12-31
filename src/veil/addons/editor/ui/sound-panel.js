/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tools next to a sound: clean up, sound and export. Trimming is the same as for videos.

import { t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { createDetails } from './details.js';
import { timeText, totalOf } from './cuts.js';
import { same } from './edits.js';
import { choices } from './sections.js';
import { BANDS, lookToSend, PLAIN, TONES } from './sound-look.js';

/**
 * ``change`` sets something of the look. ``name`` joins quick changes of the same kind into one step.
 * @typedef {import('./cuts.js').Part} Part
 * @typedef {import('./sound-look.js').Look} Look
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ parts: Part[], look: Look }} Now
 * @typedef {{ element: HTMLElement, update: (now: Now) => void }} Section
 * @typedef {(values: Partial<Look>, name?: string) => void} Change
 */

const INSIDE = t('Edited');
const PAUSE = 400;
const NOISE = 50;
const RUMBLE = 80;
const HISS = 8000;
/** @type {[string, string][]} */
const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3].map(value => [String(value), `${value}×`]);
/** @param {number} value */
const signed = value => t`${value > 0 ? '+' : ''}${value} dB`;
/** @param {number} value */
const pitch = value => (value < 1000 ? t`${value} Hz` : t`${value / 1000} kHz`);

/**
 * ``silence`` cuts out pauses: only at the ends, or everywhere. Videos do not have it.
 * @param {Host} host @param {{ change: Change, silence?: (level: number, everywhere: boolean) => void }} actions
 */
export function cleanSection(host, { change, silence }) {
  const { h, button } = host;
  let level = -45;
  let own = false;
  /** A switch, and a slider that only shows up while it is on. @param {string} label @param {string} help @param {number} usual @param {'noise' | 'low' | 'high'} key @param {{ label: string, min: number, max: number, step?: number, text: (value: number) => string }} slider */
  const pair = (label, help, usual, key, slider) => {
    const toggle = host.switchField({ label, help, checked: false, onChange: on => change({ [key]: on ? usual : 0 }) });
    const strength = host.sliderField({ ...slider, value: usual, usual, changed: (value, reset) => change({ [key]: value }, reset ? '' : key) });
    return {
      element: h('div', { class: 'stack fill stack-tight' }, toggle.element, strength.element),
      update: (/** @type {Look} */ look) => {
        toggle.input.checked = look[key] > 0;
        strength.element.hidden = !look[key];
        if (look[key] && Number(strength.input.value) !== look[key]) strength.set(look[key]);
      },
    };
  };
  const pairs = [
    pair(t('Remove background noise'), t('For a fan, traffic or a hissing microphone.'), NOISE, 'noise', { label: t('Strength'), min: 5, max: 100, text: value => `${value} %` }),
    pair(t('Remove rumble'), t('Removes everything below a voice, such as wind and steps.'), RUMBLE, 'low', { label: t('Remove below'), min: 20, max: 300, step: 5, text: pitch }),
    pair(t('Remove hiss'), t('Takes away the highest tones.'), HISS, 'high', { label: t('Remove above'), min: 3000, max: 16000, step: 500, text: pitch }),
  ];
  const hum = choices(host, { label: t('Mains hum'), options: [['0', t('Leave as is')], ['50', t('50 Hz')], ['60', t('60 Hz')]], choose: key => change({ hum: Number(key) }) });
  const border = host.sliderField({ label: t('Counts as silence below'), min: -60, max: -20, value: level, usual: level, text: value => t`${value} dB`, changed: value => { level = value; own = true; } });
  return {
    element: h('div', { class: 'stack fill' }, pairs.map(item => item.element),
      fold(host, t('Mains hum'), hum.element, h('p', { class: 'soft small' }, t('50 Hz in most countries, 60 Hz in North America and parts of Asia.'))),
      silence && h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Cut out silence')), h('div', { class: 'ed-pairs' },
        button({ label: t('At the ends'), icon: 'scissors', onClick: () => silence(level, false) }), button({ label: t('Everywhere'), icon: 'scissors', onClick: () => silence(level, true) }))),
      silence && fold(host, t('What counts as silence'), border.element)),
    /** A good value for these sounds. The user's own one stays. @param {number} value */
    suggest: value => { if (own) return; level = value; border.set(value); },
    /** @param {Now} now */
    update: ({ look }) => { for (const item of pairs) item.update(look); hum.set(String(look.hum)); },
  };
}

/** In a ``film``, each part has its own speed and volume, see film-panel.js. @param {Host} host @param {{ change: Change, film?: boolean }} actions @returns {Section} */
export function toneSection(host, { change, film = false }) {
  const { h, button } = host;
  /** @type {Look} */
  let last = PLAIN;
  const loudness = choices(host, { label: t('Normalize loudness'), options: [['off', t('Leave as is')], ['voice', t('Podcast')], ['music', t('Music')], ['broadcast', t('Radio and TV')]], choose: key => change({ loudness: key }) });
  const gain = host.sliderField({ label: t('Volume'), min: -30, max: 30, value: 0, text: signed, changed: (value, reset) => change({ gain: value }, reset ? '' : 'gain') });
  const tone = choices(host, { label: t('Tone'), options: TONES.map(([key, name]) => [key, name]), choose: key => change({ bands: TONES.find(entry => entry[0] === key)?.[2] || PLAIN.bands }) });
  const bands = BANDS.map((band, index) => host.sliderField({ label: pitch(band), min: -12, max: 12, value: 0, text: signed, changed: (value, reset) => change({ bands: last.bands.with(index, value) }, reset ? '' : `band-${index}`) }));
  const speed = choices(host, { label: t('Speed'), options: SPEEDS, choose: key => change({ speed: Number(key) }) });
  const tape = host.switchField({ label: t('Pitch changes with speed'), help: t('Faster is higher, slower is deeper.'), checked: false, onChange: on => change({ tape: on }) });
  const fades = /** @type {const} */ (['fade_in', 'fade_out']).map(key => ({ key, field: host.sliderField({ label: key === 'fade_in' ? t('Fade in') : t('Fade out'), min: 0, max: 30, step: 0.5, value: 0, text: value => `${value} s`, changed: (value, reset) => change({ [key]: value }, reset ? '' : key) }) }));
  const sides = choices(host, { label: t('Channels'), options: [['stereo', t('Unchanged')], ['mono', 'Mono']], choose: key => change({ mono: key === 'mono' }) });
  return {
    element: h('div', { class: 'stack fill' }, loudness.element, !film && gain.element, tone.element,
      fold(host, t('Custom equalizer'), ...bands.map(field => field.element)), !film && speed.element, !film && tape.element,
      fold(host, film ? t('Fades') : t('Fades and channels'), ...fades.map(({ field }) => field.element), !film && sides.element),
      h('div', {}, button({ label: t('Reset this section'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => { const { noise, hum, low, high } = last; change(film ? PLAIN : { ...PLAIN, noise, hum, low, high }); } }))),
    update: ({ look }) => {
      last = look;
      loudness.set(look.loudness);
      if (Number(gain.input.value) !== look.gain) gain.set(look.gain);
      tone.set(TONES.find(([, , values]) => same(values, look.bands))?.[0] || '');
      bands.forEach((field, index) => { if (Number(field.input.value) !== look.bands[index]) field.set(look.bands[index]); });
      speed.set(String(look.speed));
      tape.input.checked = look.tape;
      tape.element.hidden = look.speed === 1;
      for (const { key, field } of fades) if (Number(field.input.value) !== look[key]) field.set(look[key]);
      sides.set(look.mono ? 'mono' : 'stereo');
    },
  };
}

/**
 * @param {Host} host
 * @param {{ now: () => Now, started: (job: import('../../../web/static/kit/events.js').Job) => void, changed: () => void }} actions
 */
export function soundExport(host, { now, started, changed }) {
  const { h, button } = host;
  let format = 'mp3';
  let together = true;
  const formats = h('div', { class: 'stack fill' });
  const files = choices(host, { label: t('Create'), options: [['one', t('Combine into one file')], ['each', t('One file for each part')]], choose: key => { together = key === 'one'; changed(); } });
  const folder = host.folderField({ inside: INSIDE, both: true });
  folder.prefer('audio');
  const details = createDetails(host, { first: () => now().parts[0]?.ref || '', files: () => [...new Set(now().parts.map(part => part.ref))], fits: name => format !== 'wav' || name !== 'author', remove: false, where: folder.question, started, changed });
  const guess = h('div', { class: 'stack stack-tight', role: 'status' });
  const go = button({ label: t('Export'), icon: 'download', kind: 'primary', onClick: () => { void begin(); } });

  const question = () => ({ parts: now().parts.map(({ ref, from, to }) => ({ ref, from, to })), look: lookToSend(now().look), format, together });
  const begin = async () => {
    go.disabled = true;
    try {
      const { details: keep, tags } = details.question();
      const { job } = await host.api('sounds/start', { ...question(), keep_tags: keep, tags, ...folder.question() });
      started(job);
    } catch (error) { host.toast(host.explain(error), { problem: true }); } finally { go.disabled = false; }
  };

  let timer = 0;
  let asked = '';
  const check = () => {
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      if (element.hidden || !now().parts.length) return;
      const wanted = JSON.stringify(question());
      if (wanted === asked) return;
      asked = wanted;
      try {
        const reply = await host.api('sounds/check', JSON.parse(wanted));
        if (wanted !== asked) return;
        host.fill(guess, h('p', {}, t`About ${timeText(reply.seconds, 0)} · ${host.sizeText(reply.bytes)}`), reply.copied && h('p', { class: 'soft small' }, t('The sound is copied, so it stays exactly as it is.')));
      } catch (error) { asked = ''; host.fill(guess, h('p', { class: 'soft small' }, host.explain(error))); }
    }, PAUSE);
  };

  const element = h('div', { class: 'stack fill' }, files.element, formats,
    h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Save results to')), folder.element),
    details.element, guess, h('div', {}, go), h('p', { class: 'soft small' }, t('Your original files always stay as they are.')));
  return {
    element, load: folder.load, owner: folder.owner,
    written: details.written, setWritten: details.setWritten,
    /** @param {import('../../../web/static/components/preset-cards.js').Preset[]} list */
    setFormats: list => host.fill(formats, host.presetCards({ label: t('Format'), presets: list, value: format, onChange: id => { format = id; changed(); } })),
    /** @param {Now} state */
    update: ({ parts }) => {
      files.element.hidden = parts.length < 2;
      folder.expect(together ? 1 : parts.length);
      files.set(together ? 'one' : 'each');
      details.update();
      go.disabled = !totalOf(parts);
      go.lastChild?.replaceWith(together || parts.length < 2 ? t('Export sound') : t`Export ${parts.length} sounds`);
      check();
    },
  };
}
