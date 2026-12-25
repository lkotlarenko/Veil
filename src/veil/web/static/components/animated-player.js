/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plays pictures that move, with a pause, single frames and other speeds. The frames come from the browser if it can take
// a picture apart, and otherwise from Veil. While nothing moves on the screen, nothing runs.

import { api } from '../kit/api.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { LOCALE, t } from '../kit/i18n.js';

/**
 * What Veil knows about a moving picture. Times are thousandths of a second. ``plays`` is how often it runs, 0 is for ever.
 * @typedef {{ width: number, height: number, delays: number[], plays: number, name: string, version: string, sheets: Record<string, { width: number, height: number, count: number }> }} Facts
 * @typedef {{ width: number, height: number, frames: number, plays: number, delay: (index: number) => number,
 *   draw: (index: number, paint: (picture: CanvasImageSource, top: number, width: number, height: number) => void) => Promise<void>, prepare: (index: number) => void, close: () => void }} Frames
 */

export const CAN_MOVE = /\.(gif|webp|png|apng|avif)$/i;
const SPEEDS = [0.25, 0.5, 1, 1.5, 2];
/** Browsers show very short times like this, and so does Veil. */
const TOO_SHORT = 10;
const INSTEAD = 100;
const MOST_POINTS = 16_800_000; // Of one picture, as in animated_files.py.
const MOST_BYTES = 200_000_000;
const HEAD = 64 * 1024;
const MOST_SHEETS = 3;

/** @returns {any} what modern browsers use to take pictures apart. Only safe addresses have it. */
const decoderOf = () => /** @type {any} */ (globalThis).ImageDecoder;
/** Whether things on the page should keep still until somebody wants them to move. */
export const keepsStill = () => document.documentElement.dataset.motion === 'less';
/** @param {string} url */
const isOwn = url => new URL(url, location.href).origin === location.origin;

/** Which kind of moving picture begins like this, or nothing. @param {Uint8Array} data */
export function movingType(data) {
  const text = (/** @type {number} */ from, /** @type {number} */ to) => String.fromCharCode(...data.subarray(from, to));
  if (/^GIF8[79]a$/.test(text(0, 6))) return 'image/gif';
  if (text(0, 4) === 'RIFF' && text(8, 16) === 'WEBPVP8X') return data[20] & 2 ? 'image/webp' : '';
  if (text(4, 12) === 'ftypavis') return 'image/avif';
  if (text(1, 4) !== 'PNG') return '';
  for (let at = 8; at + 8 <= data.length;) {
    const kind = text(at + 4, at + 8);
    if (kind === 'acTL') return 'image/png';
    if (kind === 'IDAT') return '';
    at += 12 + new DataView(data.buffer, data.byteOffset + at, 4).getUint32(0);
  }
  return '';
}

/** Read only the beginning of a file, even if Veil or a website sends all of it. @param {string} url @param {AbortSignal} signal */
async function beginning(url, signal) {
  const response = await fetch(url, { headers: { Range: `bytes=0-${HEAD - 1}` }, signal, credentials: 'same-origin' });
  if (!response.ok || !response.body) return new Uint8Array();
  const reader = response.body.getReader();
  const data = new Uint8Array(HEAD);
  let size = 0;
  while (size < HEAD) {
    const { done, value } = await reader.read();
    if (done) break;
    data.set(value.subarray(0, HEAD - size), size);
    size += value.length;
  }
  void reader.cancel().catch(() => {});
  return data.subarray(0, Math.min(size, HEAD));
}

/** The browser takes the picture apart. It never keeps more than two frames. @param {string} url @param {string} type @param {Facts | null} facts @param {AbortSignal} signal @returns {Promise<Frames>} */
async function fromBrowser(url, type, facts, signal) {
  const Decoder = decoderOf();
  if (!Decoder || !await Decoder.isTypeSupported(type)) throw new Error(t('not supported'));
  const response = await fetch(url, { signal, credentials: 'same-origin' });
  if (!response.ok || !response.body || Number(response.headers.get('content-length')) > MOST_BYTES) throw new Error(t('not available'));
  const decoder = new Decoder({ data: response.body, type, preferAnimation: true });
  /** The next frame, already taken apart. @type {{ index: number, frame: Promise<any> } | null} */
  let ahead = null;
  /** @type {number[]} */
  const delays = facts ? [...facts.delays] : [];
  const take = (/** @type {number} */ index) => decoder.decode({ frameIndex: index }).then((/** @type {any} */ result) => {
    const time = (result.image.duration || 0) / 1000;
    if (!facts) delays[index] = time <= TOO_SHORT ? INSTEAD : Math.round(time);
    return result.image;
  });
  const forget = () => { ahead?.frame.then(frame => frame.close(), () => {}); ahead = null; };
  try {
    await decoder.tracks.ready;
    if (!facts) await decoder.completed; // Only then the number of frames is known.
    const track = decoder.tracks.selectedTrack;
    const frames = facts ? facts.delays.length : track.frameCount;
    const first = await take(0);
    const [width, height] = [first.displayWidth, first.displayHeight];
    ahead = { index: 0, frame: Promise.resolve(first) };
    if (frames < 2 || width * height > MOST_POINTS) throw new Error(t('nothing to play'));
    const plays = facts ? facts.plays : Number.isFinite(track.repetitionCount) ? track.repetitionCount + 1 : 0;
    return {
      width, height, frames, plays, delay: index => delays[index] || INSTEAD,
      draw: async (index, paint) => {
        const mine = ahead?.index === index ? ahead.frame : take(index);
        if (ahead?.index === index) ahead = null; else forget();
        const frame = await mine;
        try { paint(frame, 0, width, height); } finally { frame.close(); }
      },
      prepare: index => { if (ahead?.index === index) return; forget(); const frame = take(index); frame.catch(() => {}); ahead = { index, frame }; },
      close: () => { forget(); decoder.close(); },
    };
  } catch (error) { forget(); decoder.close(); throw error; }
}

/** Veil sends a few frames at a time as one picture. @param {string} ref @param {Facts} facts @param {number} room the longer side on the screen @returns {Frames} */
function fromVeil(ref, facts, room) {
  const edges = Object.keys(facts.sheets).map(Number).sort((one, two) => one - two);
  const edge = edges.find(value => value >= room) || edges[edges.length - 1];
  const { width, height, count } = facts.sheets[edge];
  /** @type {Map<number, Promise<HTMLImageElement>>} */
  const sheets = new Map();
  const get = (/** @type {number} */ number) => {
    const known = sheets.get(number);
    sheets.delete(number);
    const image = new Image();
    const sheet = known || (image.src = `/api/animated/sheet?${new URLSearchParams({ ref, version: facts.version, edge: String(edge), number: String(number) })}`, image.decode().then(() => image));
    sheets.set(number, sheet); // The one used last is the last to go.
    for (const old of [...sheets.keys()].slice(0, Math.max(0, sheets.size - MOST_SHEETS))) sheets.delete(old);
    sheet.catch(() => { if (sheets.get(number) === sheet) sheets.delete(number); });
    return sheet;
  };
  return {
    width, height, frames: facts.delays.length, plays: facts.plays, delay: index => facts.delays[index],
    draw: async (index, paint) => { paint(await get(Math.floor(index / count)), (index % count) * height, width, height); },
    prepare: index => {
      const next = Math.floor(index / count) + 1;
      get(Math.floor(index / count)).catch(() => {});
      if (next * count < facts.delays.length) get(next).catch(() => {});
    },
    close: () => sheets.clear(),
  };
}

/**
 * Find out whether a picture moves. With ``ref``, Veil knows it. Without, only the beginning of an own address is read.
 * @param {{ url: string, name: string, ref?: string }} picture @param {AbortSignal} signal
 * @returns {Promise<{ facts: Facts | null, type: string } | null>}
 */
export async function lookForMotion({ url, name, ref }, signal) {
  if (ref) {
    if (!CAN_MOVE.test(name)) return null;
    /** @type {Facts | null} */
    const facts = (await api(`/api/animated?${new URLSearchParams({ ref })}`)).moving;
    return facts && { facts, type: /** @type {Record<string, string>} */ ({ GIF: 'image/gif', WebP: 'image/webp', APNG: 'image/png', AVIF: 'image/avif' })[facts.name] };
  }
  if (!isOwn(url) || !decoderOf()) return null;
  const type = movingType(await beginning(url, signal));
  return type ? { facts: null, type } : null;
}

/**
 * A picture that moves, with its buttons. It begins by itself, unless somebody wants less motion. ``failed`` is called if it
 * cannot be played, and ``ready`` when the first frame is there.
 * @param {{ url: string, name: string, ref?: string, motion: { facts: Facts | null, type: string }, ready?: () => void, failed?: () => void, changed?: () => void }} options
 */
export function createAnimatedPlayer({ url, name, ref, motion, ready = () => {}, failed = () => {}, changed = () => {} }) {
  const stop = new AbortController();
  const canvas = h('canvas', { class: 'private', role: 'img', 'aria-label': name });
  const pen = canvas.getContext('2d');
  const tool = (/** @type {string} */ label, /** @type {string} */ sign, /** @type {() => void} */ onClick) => button({ label, icon: sign, iconOnly: true, onClick });
  const playButton = tool(t('Play'), 'play', () => toggle());
  const speedButton = h('button', { type: 'button', class: 'button speed', on: { click: () => { speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]; due = 0; show(); plan(); } } });
  const loopButton = button({ label: t('Repeat'), icon: 'repeat', iconOnly: true, pressed: true, onClick: () => { loop = !loop; round = 0; show(); } });
  const counter = h('span', { class: 'counter' });
  const controls = h('div', { class: 'player-row', role: 'group', 'aria-label': t('Moving picture'), hidden: true },
    tool(t('One frame back'), 'step-back', () => { step(-1); }), playButton, tool(t('One frame forward'), 'step-forward', () => { step(1); }), counter, speedButton, loopButton);

  /** @type {Frames | null} */
  let frames = null;
  let at = 0;
  let round = 0;
  let speed = 1;
  let loop = true;
  let playing = false;
  let wanted = !keepsStill(); // What somebody wants before there is anything to play.
  let seen = true; // Whether it is on the screen.
  let drawing = false;
  let timer = 0;
  let due = 0;

  const show = () => {
    const label = playing ? t('Pause') : t('Play');
    fill(playButton, icon(playing ? 'pause' : 'play', 'icon-filled'));
    playButton.setAttribute('aria-label', label);
    playButton.title = label;
    const text = `${speed.toLocaleString(LOCALE)}×`;
    speedButton.textContent = text;
    speedButton.setAttribute('aria-label', t`Speed ${text}`);
    loopButton.setAttribute('aria-pressed', String(loop));
    counter.textContent = frames ? `${(at + 1).toLocaleString(LOCALE)} / ${frames.frames.toLocaleString(LOCALE)}` : '';
    canvas.dataset.frame = String(at);
    canvas.dataset.state = playing ? 'playing' : 'paused';
  };
  const giveUp = () => { if (stop.signal.aborted) return; close(); failed(); };
  /** @param {number} index */
  const draw = async index => {
    if (!frames) return;
    drawing = true;
    try {
      await frames.draw(index, (picture, top, width, height) => {
        if (!pen || stop.signal.aborted) return;
        pen.clearRect(0, 0, canvas.width, canvas.height);
        pen.drawImage(picture, 0, top, width, height, 0, 0, canvas.width, canvas.height);
      });
      at = index;
      show();
    } finally { drawing = false; }
  };
  /** Wait for the next frame, but only while somebody can see it. */
  const plan = () => {
    clearTimeout(timer);
    timer = 0;
    if (!playing || !frames || !seen || document.hidden || drawing || stop.signal.aborted) return;
    frames.prepare((at + 1) % frames.frames);
    const now = performance.now();
    const wait = frames.delay(at) / speed;
    // Late frames are not skipped, but they do not run after each other either.
    due = due && now - due < wait ? due + wait : now + wait;
    timer = window.setTimeout(() => { void next(); }, Math.max(0, due - now));
  };
  const next = async () => {
    if (!frames) return;
    if (at + 1 >= frames.frames) {
      round += 1;
      if (!loop && round >= Math.max(1, frames.plays)) { pause(); return; }
    }
    try { await draw((at + 1) % frames.frames); } catch { giveUp(); return; }
    plan();
  };
  const play = () => {
    if (!frames) wanted = true;
    if (!frames || playing) return;
    playing = true;
    due = 0;
    if (!loop && at + 1 >= frames.frames) { round = 0; at = -1; void next(); } else plan();
    show();
    changed();
  };
  const pause = () => { playing = false; clearTimeout(timer); timer = 0; show(); changed(); };
  const toggle = () => { if (playing) pause(); else play(); };
  /** @param {number} by */
  const step = by => {
    if (!frames) return;
    if (playing) pause();
    if (!drawing) draw((at + by + frames.frames) % frames.frames).then(plan, giveUp);
  };
  const wake = () => { due = 0; plan(); };
  const wishes = () => { if (!keepsStill()) return; wanted = false; if (playing) pause(); };
  const watch = new IntersectionObserver(entries => { seen = entries[entries.length - 1].isIntersecting; wake(); });
  const close = () => {
    stop.abort();
    pause();
    watch.disconnect();
    document.removeEventListener('visibilitychange', wake);
    document.removeEventListener('veil:prefs', wishes);
    frames?.close();
    frames = null;
  };

  const start = async () => {
    if (stop.signal.aborted) return;
    document.addEventListener('veil:prefs', wishes);
    try { frames = await fromBrowser(url, motion.type, motion.facts, stop.signal); } catch {
      if (stop.signal.aborted) return;
      if (!ref || !motion.facts) { giveUp(); return; }
      const box = canvas.parentElement?.getBoundingClientRect();
      frames = fromVeil(ref, motion.facts, Math.max(box?.width || 0, box?.height || 0) * devicePixelRatio);
    }
    if (stop.signal.aborted) { frames.close(); return; }
    [canvas.width, canvas.height] = [frames.width, frames.height];
    loop = frames.plays === 0;
    try { await draw(0); } catch { giveUp(); return; }
    if (stop.signal.aborted) return;
    controls.hidden = false;
    watch.observe(canvas);
    document.addEventListener('visibilitychange', wake);
    show();
    ready();
    if (wanted) play();
  };
  show();
  queueMicrotask(() => { void start(); }); // First the page puts the picture into its place.

  return { element: canvas, controls, play, pause, toggle, step, close, isPlaying: () => playing, focus: () => playButton.focus() };
}

/**
 * A small picture between other things that can begin to move. ``still`` never moves and ``moving`` always does, so that
 * the browser does all of the work. For less motion, it waits for the button.
 * @param {{ still: string, moving: string, name: string, image: HTMLImageElement }} options ``image`` shows it
 */
export function movingPreview({ still, moving, name, image }) {
  let playing = false;
  const sign = button({ label: t('Play'), icon: 'play', iconOnly: true, onClick: () => { set(!playing); } });
  sign.classList.add('preview-play');
  /** @param {boolean} on */
  const set = on => {
    playing = on;
    image.src = on ? moving : still;
    fill(sign, icon(on ? 'pause' : 'play', 'icon-filled'));
    sign.setAttribute('aria-label', `${on ? t('Pause') : t('Play')} ${name}`);
    sign.title = on ? t('Pause') : t('Play');
  };
  set(!keepsStill());
  return { button: sign, set, isPlaying: () => playing };
}
