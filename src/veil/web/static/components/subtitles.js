/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Subtitles over a video: which ones, when, and how they look.
// They arrive as times and plain text, and are only ever shown as text.

import { api, upload } from '../kit/api.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { LOCALE, many, t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { pickOne } from './file-picker.js';
import { sliderField } from './slider-field.js';
import { memory } from '../kit/memory.js';

/** @typedef {[start: number, end: number, text: string, top: number]} Cue times are thousandths of a second */
/** @typedef {{ id: string, name: string, load: () => Promise<Cue[]>, cues?: Cue[], file?: { ref: string, name: string } }} Track */
/** @typedef {{ track: string, offset: number, file?: { ref: string, name: string } }} Remembered */

const KEY = 'veil.subtitles';
const MAX_REMEMBERED = 100;
const MAX_OFFSET = 10 * 60 * 1000;
const STEPS = [-500, -100, 100, 500];
/** Look again at least this often, because a video can wait for its data. */
const LONGEST_WAIT = 1000;
/** @type {[string, string][]} */
const COLOURS = [['white', t('White')], ['yellow', t('Yellow')], ['green', t('Green')], ['cyan', t('Light blue')]];

/** @param {string} label the part of the file name that tells these subtitles apart */
export function nameOf(label) {
  if (!label) return t('Subtitles');
  const parts = label.split('.');
  let language = '';
  const rest = parts.filter(part => {
    if (language || !/^[a-z]{2,3}([-_][a-z0-9]{2,8})*$/i.test(part)) return true;
    try { language = new Intl.DisplayNames(LOCALE, { type: 'language', fallback: 'none' }).of(part.replaceAll('_', '-')) || ''; } catch { /* It only looks like a language. */ }
    return !language;
  });
  return language ? `${language[0].toUpperCase()}${language.slice(1)}${rest.length ? ` (${rest.join(' ')})` : ''}` : label;
}

/** @returns {Record<string, Remembered>} */
function remembered() {
  try { const all = JSON.parse(memory.getItem(KEY) || '{}'); return all && typeof all === 'object' && !Array.isArray(all) ? all : {}; } catch { return {}; }
}

/** @param {number} value @param {number} low @param {number} high */
const within = (value, low, high) => Math.min(high, Math.max(low, Number.isFinite(value) ? value : low));
/** @param {string} seconds @param {boolean} earlier */
const lateText = (seconds, earlier) => (earlier ? t`${seconds} s earlier` : t`${seconds} s later`);
/** @param {number} offset */
const offsetText = offset => (offset ? lateText(Math.abs(offset / 1000).toLocaleString(LOCALE, { minimumFractionDigits: 1 }), offset < 0) : t('As in the file'));

/**
 * ``changed`` is called when subtitles were found, chosen or switched. ``made`` can have subtitles that are no file yet.
 * @param {{ changed: () => void, made?: (ref: string) => Promise<Track | null> }} options
 */
export function createSubtitles({ changed, made }) {
  const lines = h('div', { class: 'subtitle-lines' });
  const element = h('div', { class: 'subtitles', hidden: true }, lines);
  /** @type {HTMLVideoElement | null} */
  let video = null;
  let ref = '';
  /** @type {Track[]} */
  let tracks = [];
  /** @type {Track | null} */
  let track = null;
  let offset = 0;
  /** At which time of the player the video begins. Browsers disagree about files that do not begin at 0, and subtitles always do. */
  let begins = 0;
  let run = 0;
  let timer = 0;
  let shown = '';

  // --- Showing the right ones at the right time ---

  const look = () => {
    element.dataset.colour = COLOURS.some(([key]) => key === prefs.subtitleColour) ? prefs.subtitleColour : 'white';
    element.dataset.outline = prefs.subtitleOutline ? 'on' : 'off';
    element.style.setProperty('--subtitle-scale', String(within(prefs.subtitleSize, 50, 250) / 100));
    element.style.setProperty('--subtitle-box', `${within(prefs.subtitleBox, 0, 100)}%`);
    element.style.setProperty('--subtitle-place', `${within(prefs.subtitlePlace, 0, 80)}%`);
  };
  const isOn = () => prefs.subtitles && !!track?.cues;
  const draw = () => {
    clearTimeout(timer);
    const cues = track?.cues;
    if (!video || !cues || !prefs.subtitles) { element.hidden = true; shown = ''; return; }
    begins = Math.min(begins, video.currentTime); // Nothing is before the beginning.
    const now = Math.round((video.currentTime - begins) * 1000) - offset;
    const current = cues.filter(([start, end]) => start <= now && now < end).slice(0, 4);
    const text = JSON.stringify(current);
    if (text !== shown) {
      shown = text;
      element.classList.toggle('top', current.length > 0 && current.every(cue => cue[3]));
      fill(lines, current.map(cue => h('p', { dir: 'auto' }, cue[2])));
    }
    element.hidden = !current.length;
    if (video.paused || video.ended) return;
    let next = now + LONGEST_WAIT;
    for (const [start, end] of cues) {
      if (start > next) break;
      if (start > now) next = Math.min(next, start);
      if (end > now) next = Math.min(next, end);
    }
    timer = window.setTimeout(draw, Math.max(15, (next - now) / (video.playbackRate || 1)));
  };
  /** When the first picture arrives, the player stands at the beginning, whatever time that is for it. On a slow computer, it may play already, and ``draw`` corrects that. */
  let moved = false;
  const arrive = () => { if (video && !moved && video.readyState >= 2) begins = video.currentTime; moved = true; draw(); };
  const leave = () => { moved = true; };
  const EVENTS = ['play', 'pause', 'seeking', 'seeked', 'ratechange', 'timeupdate'];

  // --- Choosing ---

  const remember = () => {
    if (!ref) return;
    const all = remembered();
    delete all[ref];
    if (track) all[ref] = { track: track.id, offset, ...(track.file && !track.file.ref.startsWith('upload:') && { file: track.file }) };
    const kept = Object.entries(all).slice(-MAX_REMEMBERED);
    try { memory.setItem(KEY, JSON.stringify(Object.fromEntries(kept))); } catch { /* A private window may refuse. */ }
  };
  /** @param {Track | null} next */
  const use = async next => {
    const mine = run;
    track = next;
    shown = '';
    if (next && !next.cues) {
      try { next.cues = await next.load(); } catch (error) {
        if (mine !== run || track !== next) return;
        track = null;
        tracks = tracks.filter(item => item !== next);
        toast(explain(error), { problem: true });
      }
      if (mine !== run) return;
    }
    draw();
    changed();
  };
  /** @param {{ ref: string, name: string }} file @returns {Track} */
  const fromFile = file => ({ id: `file:${file.ref}`, name: file.name, file, load: async () => (await api(`/api/subtitles/cues?${new URLSearchParams({ ref: file.ref })}`)).cues });

  /** The best ones for these people: as last time, in their language, or the first. @param {{ label: string, track: Track }[]} found */
  const best = found => {
    const languages = navigator.languages.map(language => language.toLowerCase());
    const speaks = (/** @type {string} */ label) => languages.findIndex(language => label.toLowerCase().split('.').some(part => part === language || part === language.split('-')[0] || part.split('-')[0] === language));
    const fitting = found.filter(item => speaks(item.label) >= 0).sort((one, two) => speaks(one.label) - speaks(two.label));
    return (fitting[0] || found.find(item => !item.label) || found[0])?.track || null;
  };

  const add = async () => {
    const mine = run;
    try {
      const file = await pickOne(['subtitle'], t('Veil reads it and does not keep it.'));
      if (!file || mine !== run) return;
      /** @type {Track} */
      let next;
      if (file instanceof File) {
        // Only Veil reads such files. It keeps nothing of them.
        const sent = (await upload('/api/files/upload', file, () => {}, new AbortController().signal)).file;
        next = fromFile({ ref: sent.ref, name: file.name });
        try { next.cues = await next.load(); } finally { void api('/api/files/remove', { ref: sent.ref }).catch(() => {}); }
      } else {
        next = fromFile(file);
        next.cues = await next.load();
      }
      if (mine !== run) return;
      tracks = [...tracks.filter(item => item.id !== next.id), next];
      setPrefs({ subtitles: true });
      offset = 0;
      await use(next);
      remember();
    } catch (error) { toast(explain(error), { problem: true }); }
  };
  /** @param {boolean} on */
  const switchTo = on => {
    setPrefs({ subtitles: on });
    if (on && !track && tracks.length) void use(tracks[0]); else { draw(); changed(); }
  };
  /** @param {number} next */
  const shift = next => { offset = within(next, -MAX_OFFSET, MAX_OFFSET); draw(); remember(); };

  return {
    element, isOn, add,
    /** Show new subtitles for the open video, or a corrected version of them. ``now`` also switches them on. @param {Track} next @param {boolean} now */
    offer: (next, now) => {
      if (!ref) return;
      const same = track?.id === next.id;
      tracks = [...tracks.filter(item => item.id !== next.id), next];
      if (now) { setPrefs({ subtitles: true }); offset = 0; }
      if (now || same) void use(next).then(remember); else if (!track && prefs.subtitles) void use(next); else changed();
    },
    /** These are gone. @param {string} id */
    withdraw: id => {
      tracks = tracks.filter(item => item.id !== id);
      if (track?.id === id) void use(null); else changed();
    },
    /** Where the player has to go for a time in the subtitles, in seconds. @param {number} at */
    place: at => at + begins + offset / 1000,
    /** Whether there is something to show. */
    any: () => tracks.length > 0,
    /** Belong to this video from now on. ``of`` is its reference, if it is one of Veil's files. @param {HTMLVideoElement} next @param {string} [of] */
    open: async (next, of = '') => {
      if (video !== next) {
        EVENTS.forEach(name => { video?.removeEventListener(name, draw); next.addEventListener(name, draw); });
        video?.removeEventListener('loadeddata', arrive);
        video?.removeEventListener('seeking', leave);
        next.addEventListener('loadeddata', arrive);
        next.addEventListener('seeking', leave);
        [video, begins, moved] = [next, 0, false];
        if (next.readyState >= 2 && next.paused) arrive();
      }
      if (of && of === ref) { draw(); return; }
      run += 1;
      const mine = run;
      [ref, tracks, track, offset] = [of, [], null, 0];
      look();
      draw();
      changed();
      if (!of) return;
      const before = remembered()[of];
      /** @type {{ id: string, label: string, type: string }[]} */
      let known = [];
      try { known = (await api(`/api/subtitles?${new URLSearchParams({ ref: of })}`)).tracks; } catch { /* The video itself says what is wrong. */ }
      const own = await made?.(of).catch(() => null) || null;
      if (mine !== run) return;
      const found = known.map(({ id, label, type }) => ({ label, track: /** @type {Track} */ ({ id, name: known.some(other => other.id !== id && other.label === label) ? `${nameOf(label)}, ${type}` : id === 'veil' && label ? t`${nameOf(label)}, as it is spoken` : nameOf(label),
        load: async () => (await api(`/api/subtitles/cues?${new URLSearchParams({ ref: of, track: id })}`)).cues }) }));
      tracks = found.map(item => item.track);
      if (typeof before?.file?.ref === 'string') tracks.push(fromFile({ ref: before.file.ref, name: String(before.file.name) }));
      if (own) tracks.push(own);
      if (!tracks.length) return;
      const again = tracks.find(item => item.id === before?.track);
      if (again && Number.isFinite(before.offset)) offset = within(before.offset, -MAX_OFFSET, MAX_OFFSET);
      // Nothing is loaded while they are switched off.
      if (prefs.subtitles) await use(again || own || best(found)); else { track = null; changed(); }
    },
    /** Let go of the video. */
    close: () => {
      run += 1;
      EVENTS.forEach(name => video?.removeEventListener(name, draw));
      video?.removeEventListener('loadeddata', arrive);
      video?.removeEventListener('seeking', leave);
      [video, ref, tracks, track, offset] = [null, '', [], null, 0];
      draw();
    },
    toggle: () => { if (tracks.length) switchTo(!isOn()); else toast(t('There are no subtitles yet. Choose “Subtitles” to add a file.')); },
    /** What the panel for subtitles contains. ``more`` comes before the looks. @param {HTMLElement | null} [more] */
    controls: (more = null) => {
      const state = h('p', { class: 'soft small', role: 'status' }, offsetText(offset));
      const move = (/** @type {number} */ by) => { shift(by ? offset + by : 0); state.textContent = offsetText(offset); };
      const styled = (/** @type {Partial<import('../kit/prefs.js').Prefs>} */ change) => { setPrefs(change); look(); };
      return [
        tracks.length ? choiceField({ label: t('Show'), options: [['', t('Off')], .../** @type {[string, string][]} */ (tracks.map(item => [item.id, item.name]))], value: isOn() ? track?.id || '' : '', onChange: id => {
          const next = tracks.find(item => item.id === id);
          setPrefs({ subtitles: !!next });
          if (!next) { draw(); changed(); return; }
          if (next !== track) { offset = 0; state.textContent = offsetText(0); }
          void use(next).then(remember);
        } }) : h('p', { class: 'soft' }, t('There are none next to this video. You can add a file with the ending .srt, .vtt, .ass or .ssa.')),
        h('div', {}, button({ label: t('Add a file'), icon: 'plus', onClick: () => { void add(); } })),
        track && h('div', { class: 'field' }, h('span', { class: 'label' }, t('Out of sync?')), h('div', { class: 'row', role: 'group', 'aria-label': t('Timing') },
          STEPS.map(step => h('button', { type: 'button', class: 'button', 'aria-label': step < 0 ? many(Math.abs(step / 1000), '{n} second earlier', '{n} seconds earlier') : many(step / 1000, '{n} second later', '{n} seconds later'), on: { click: () => move(step) } }, `${step < 0 ? '−' : '+'}${Math.abs(step / 1000).toLocaleString(LOCALE)} s`)),
          button({ label: t('Reset timing'), icon: 'rotate-ccw', iconOnly: true, onClick: () => move(0) })), state),
        more,
        sliderField({ label: t('Size'), min: 50, max: 250, step: 10, value: prefs.subtitleSize, usual: 100, text: value => `${value} %`, changed: subtitleSize => styled({ subtitleSize }) }).element,
        choiceField({ label: t('Colour'), options: COLOURS, value: prefs.subtitleColour, onChange: subtitleColour => styled({ subtitleColour }) }),
        sliderField({ label: t('Dark background'), min: 0, max: 100, step: 5, value: prefs.subtitleBox, usual: 60, text: value => `${value} %`, changed: subtitleBox => styled({ subtitleBox }) }).element,
        switchField({ label: t('Dark outline'), checked: prefs.subtitleOutline, onChange: subtitleOutline => styled({ subtitleOutline }) }).element,
        sliderField({ label: t('Position from the bottom'), min: 0, max: 80, step: 2, value: prefs.subtitlePlace, usual: 6, text: value => `${value} %`, changed: subtitlePlace => styled({ subtitlePlace }) }).element,
      ];
    },
  };
}
