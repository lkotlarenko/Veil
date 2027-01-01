/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Reads answers aloud: a button at each answer, which becomes a small player while it speaks. Only one answer is heard at a time.

import { LOCALE, t } from '../../kit/i18n.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Person} Person */
/** @typedef {Awaited<ReturnType<Host['voices']>>} Voices */
/** @typedef {ReturnType<Voices['createReader']>} Reader */

const SPEEDS = [70, 80, 90, 100, 110, 125, 140, 160];
export const speedText = (/** @type {number} */ percent) => `${(percent / 100).toLocaleString(LOCALE, { maximumFractionDigits: 2 })}×`;

/** Give a reader a text that grows. An agent begins a new text with each of its steps. @param {Reader} reader */
export function createFeed(reader) {
  let given = '';
  const text = (/** @type {string} */ whole) => {
    if (whole.startsWith(given)) reader.add(whole.slice(given.length));
    else if (given.startsWith(whole)) return; // Only spaces at the end are gone.
    else reader.add(`\n\n${whole}`);
    given = whole;
  };
  return { text, end: (/** @type {string} */ whole) => { text(whole); reader.finish(); } };
}

/**
 * Remember a voice for everything that this person has read aloud. @param {Host} host @param {{ voice: string, speed: number }} choice
 */
export const keepVoice = (host, choice) => host.attempt(async () => { await host.keepVoice(choice); });

/** @param {Host} host */
export function createAloud(host) {
  const { h, fill, button } = host;
  /** The answer that is heard. @type {{ id: number, reader: Reader, feed: ReturnType<typeof createFeed>, context: AudioContext, state: string, speed: number, text: () => string, who: Person | null } | null} */
  let now = null;
  /** Where the buttons of each answer are. @type {Map<number, { element: HTMLElement, text: () => string, who: Person | null }>} */
  const places = new Map();
  let run = 0;

  const stop = () => {
    run += 1;
    const was = now;
    if (!was) return;
    now = null;
    was.reader.stop();
    void was.context.close();
    draw(was.id);
  };
  /** @param {number} id @param {() => string} text @param {Person | null} who */
  const begin = async (id, text, who) => {
    stop();
    const mine = run;
    // Browsers only allow sounds while somebody presses something, so this cannot wait for anything.
    const context = new AudioContext();
    void context.resume();
    try {
      const { createReader, readingOptions } = await host.voices();
      const speed = who?.voice_speed || (await readingOptions()).speed;
      if (mine !== run) { void context.close(); return null; }
      const reader = createReader({
        voice: who?.voice || '', speed, context,
        state: state => { if (now?.reader === reader) { now.state = state; draw(id); } },
        problem: error => { host.toast(host.explain(error), { problem: true }); if (/** @type {{ code?: string }} */ (error).code === 'no_voice') void pick(); },
      });
      now = { id, reader, feed: createFeed(reader), context, state: 'waiting', speed, text, who };
      void reader.done.then(() => { if (now?.reader === reader) stop(); });
      draw(id);
      return now;
    } catch (error) { void context.close(); host.toast(host.explain(error), { problem: true }); return null; }
  };
  /** @param {number} id */
  const read = async id => {
    const place = places.get(id);
    if (!place) return;
    const begun = await begin(id, place.text, place.who);
    begun?.feed.end(place.text());
    if (begun) { /** @type {HTMLElement | null} */ (place.element.querySelector('button'))?.focus({ preventScroll: true }); }
  };
  /** Choose the voice of this person, and go on with it. */
  const pick = async () => {
    const was = now;
    const { chooseVoice, readingOptions } = await host.voices();
    const { voice, speed } = await readingOptions();
    was?.reader.pause();
    const chosen = await chooseVoice({ voice, speed, owner: host.isOwner });
    if (!chosen) { if (now === was) was?.reader.resume(); return; }
    await keepVoice(host, chosen);
    if (was && now === was) await read(was.id);
  };
  const hurry = async () => {
    const was = now;
    if (!was) return;
    const next = await host.choose(t('Speaking speed'), SPEEDS.map(speed => ({ value: speed, label: speedText(speed) })), was.speed);
    if (next && now === was) {
      was.speed = next;
      was.reader.faster(next);
      const { readingOptions } = await host.voices();
      if (!was.who?.voice_speed) await keepVoice(host, { voice: (await readingOptions()).voice, speed: next });
      draw(was.id);
    }
    /** @type {HTMLElement | null} */ (places.get(was.id)?.element.querySelector('.chat-speed'))?.focus();
  };
  /** @param {number} id */
  const save = async id => {
    const place = places.get(id);
    if (!place) return;
    now?.reader.pause();
    const life = new AbortController();
    const bar = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': t('Making the sound file') });
    const dialog = host.openDialog({ title: t('Save as a sound file'), content: [h('p', { class: 'soft' }, t('Veil reads the whole answer once. That takes a moment.')), bar], foot: [button({ label: t('Cancel'), onClick: () => dialog.close() })] });
    void dialog.closed.then(() => life.abort());
    try {
      const { soundFile } = await host.voices();
      const made = await soundFile(place.text(), { voice: place.who?.voice || '', speed: place.who?.voice_speed || 0, signal: life.signal, progress: part => { bar.value = part; } });
      dialog.close();
      if (made) host.saveFile(`${t('Answer')}.wav`, made); else host.toast(t('Voices of the browser cannot be saved. Choose another voice for that.'), { problem: true });
    } catch (error) { if (!life.signal.aborted) { dialog.close(); host.toast(host.explain(error), { problem: true }); } }
  };

  /** @param {number} id */
  const draw = id => {
    const place = places.get(id);
    if (!place) return;
    const { element } = place;
    const inside = element.contains(document.activeElement) ? [...element.querySelectorAll('button')].indexOf(/** @type {HTMLButtonElement} */ (document.activeElement)) : -1;
    const mine = now?.id === id ? now : null;
    element.classList.toggle('on', !!mine);
    if (!mine) fill(element, button({ label: t('Read aloud'), icon: 'volume-2', iconOnly: true, kind: 'quiet', onClick: () => { void read(id); } }));
    else {
      const paused = mine.state === 'paused';
      const pace = button({ label: speedText(mine.speed), about: t('Speaking speed'), kind: 'quiet', onClick: () => { void hurry(); } });
      pace.classList.add('chat-speed');
      fill(element,
        button({ label: paused ? t('Go on reading') : t('Pause'), icon: paused ? 'play' : 'pause', iconOnly: true, kind: 'quiet', onClick: () => { if (paused) mine.reader.resume(); else mine.reader.pause(); } }),
        button({ label: t('Stop reading'), icon: 'square', iconOnly: true, kind: 'quiet', onClick: stop }),
        h('span', { class: `chat-waves ${mine.state}`, role: 'img', 'aria-label': mine.state === 'waiting' ? t('The voice gets ready…') : paused ? t('Paused') : t('Speaking…') }, h('span'), h('span'), h('span'), h('span')), pace,
        button({ label: t('Voice'), icon: 'mic-vocal', iconOnly: true, kind: 'quiet', onClick: () => { void pick(); } }),
        button({ label: t('Save as a sound file'), icon: 'download', iconOnly: true, kind: 'quiet', onClick: () => { void save(id); } }));
    }
    if (inside >= 0) ([...element.querySelectorAll('button')][inside] || element.querySelector('button'))?.focus({ preventScroll: true });
  };
  host.signal.addEventListener('abort', stop);
  return {
    stop, pick,
    /** The buttons of one answer. @param {number} id @param {() => string} text @param {Person | null} who */
    part: (id, text, who) => {
      const element = h('span', { class: 'chat-aloud', role: 'group', 'aria-label': t('Read aloud') });
      places.set(id, { element, text, who });
      draw(id);
      return element;
    },
    /** Read an answer while it is being written. @param {number} id @param {Person | null} who */
    follow: async (id, who) => { await begin(id, () => places.get(id)?.text() || '', who); },
    /** What an answer says so far, or all of it. @param {number} id @param {string} text @param {boolean} ended */
    grow: (id, text, ended) => { if (now?.id !== id) return; if (ended) now.feed.end(text); else now.feed.text(text); },
    /** Only the answers of this chat are there now. @param {number[]} ids */
    only: ids => { for (const id of places.keys()) if (!ids.includes(id)) places.delete(id); if (now && !ids.includes(now.id)) stop(); },
    get reading() { return now?.id || 0; },
  };
}
