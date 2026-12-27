/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Sounds in Notes: recording and sending them, listening to them, and turning speech into text.

import { t } from '../../kit/i18n.js';
import { createPlayer } from './player.js';
import { record } from './recorder.js';

/**
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {{ id: string, name: string, file: string, size: number, seconds: number, heard: boolean, full: string, download: string, job: Job | null }} Sound
 * ``heard`` tells whether its text is there, and ``job`` is the task that writes it down right now.
 */

const MOST = 20;
const PATIENCE = 400; // Milliseconds until a task is worth showing.
const IN_TEXT = /!\[[^[\]\n]{0,200}\]\(sound:([0-9a-f]{32})\)/g;
const ENDINGS = /\.(?:mp3|m4a|aac|flac|wav|ogg|opus)$/i;

/** How a note names a sound. @param {{ id: string, name: string }} sound */
export const heardAs = ({ id, name }) => `![${name}](sound:${id})`;
/** The ids of the sounds of a note, in their order. @param {string} body */
export const soundsOf = body => [...new Set([...body.matchAll(IN_TEXT)].map(([, id]) => id))];
/** @param {DataTransfer | null | undefined} data */
export const soundsIn = data => [...(data?.files || [])].filter(file => file.type.startsWith('audio/') || ENDINGS.test(file.name));

/**
 * With ``put``, a page takes the text of a sound. Without it, the text is shown below the sound.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ put?: (sound: Sound, text: string) => void }} [options]
 */
export function createSounds(host, { put } = {}) {
  const { h, fill, button } = host;
  /** What Veil said about sounds. @type {Map<string, Sound>} */
  const known = new Map();
  /** The part of the page of each sound. It stays, so a sound plays on while the page around it is drawn again. @type {Map<string, { element: HTMLElement, draw: () => void, stop: () => void, name: string }>} */
  const views = new Map();
  /** Sounds whose text somebody here asked for. @type {Set<string>} */
  const wanted = new Set();
  /** Texts that are shown. @type {Map<string, string>} */
  const texts = new Map();
  /** The tasks that are followed. @type {Set<string>} */
  const followed = new Set();
  /** Where people see what is being added. */
  const progress = h('div', { class: 'stack fill', hidden: true });

  /** @param {Sound[]} list */
  const learn = list => {
    for (const sound of list) {
      known.set(sound.id, sound);
      if (sound.job) follow(sound, sound.job);
      views.get(sound.id)?.draw();
    }
  };
  /** @param {string} id @param {Partial<Sound>} news */
  const change = (id, news) => {
    const sound = known.get(id);
    if (!sound) return;
    known.set(id, { ...sound, ...news });
    views.get(id)?.draw();
  };

  // --- Adding ---

  /** Show something in ``progress`` while it lasts. @param {HTMLElement} card */
  const show = card => {
    const box = h('div', { class: 'fill', hidden: true }, card);
    const timer = setTimeout(() => { box.hidden = false; progress.hidden = false; }, PATIENCE);
    progress.append(box);
    return { now: () => { clearTimeout(timer); box.hidden = false; progress.hidden = false; }, end: () => { clearTimeout(timer); box.remove(); progress.hidden = !progress.childElementCount; } };
  };
  /** Wait until Veil has made its own version of a sound. @param {Job} job @returns {Promise<Sound | null>} */
  const kept = job => new Promise(resolve => {
    const place = h('div', { class: 'fill' });
    const shown = show(place);
    // A short sound can be finished before its card is there, so the end comes first.
    place.append(host.jobCard(job, now => {
      if (now.state === 'succeeded') { shown.end(); learn([now.result.sound]); resolve(now.result.sound); return []; }
      resolve(null);
      if (now.state === 'cancelled') { shown.end(); return []; }
      shown.now();
      const [title, ...rest] = host.jobProblem(now, { label: t('Close'), run: shown.end });
      return [title, h('p', { class: 'soft small cut' }, now.title), ...rest];
    }).element);
  });
  /** @param {File} file @param {boolean} share @returns {Promise<Sound | null>} */
  const sendOne = async (file, share) => {
    const stop = new AbortController();
    const bar = h('progress', { class: 'progress', max: 1, value: 0, 'aria-label': t`Sending ${file.name}` });
    const shown = show(h('section', { class: 'card stack fill', 'aria-label': t`Sending ${file.name}` }, h('div', { class: 'row row-apart' }, h('h2', { class: 'grow any-name' }, t`Sending “${file.name}”`), button({ label: t('Stop'), icon: 'x', onClick: () => stop.abort() })), bar));
    try {
      const { job } = await host.upload('sound', { name: file.name || t('Sound'), ...(share ? { share: '1' } : {}) }, file, part => { bar.value = part; }, stop.signal);
      shown.end();
      return await kept(job);
    } catch (error) { if (!stop.signal.aborted) host.toast(host.explain(error), { problem: true }); return null; } finally { shown.end(); }
  };
  /** @param {string} reason @param {() => void} again @returns {Promise<boolean>} whether everything is there */
  const ready = async (reason, again) => {
    let setup;
    if (!(await host.attempt(async () => { setup = await host.setupCard(reason, () => { dialog.close(); again(); }, ['ffmpeg']); }))) return false;
    if (!setup) return true;
    const dialog = host.openDialog({ title: t('Sounds in Notes'), content: [setup] });
    dialog.body.classList.add('fill');
    return false;
  };
  const REASON = t('Notes needs a free program, so that every device can play your sounds.');
  /** Send sounds, one after the other. @param {File[]} files @param {{ share?: boolean, sent?: (sound: Sound) => unknown }} options */
  const send = async (files, { share = false, sent = () => {} }) => {
    if (files.length > MOST) { host.toast(t`Choose up to ${MOST} sounds at once.`, { problem: true }); return; }
    if (!(await ready(REASON, () => { void send(files, { share, sent }); }))) return;
    for (const file of files) { const sound = await sendOne(file, share); if (sound) await sent(sound); }
  };
  /** Take sounds of other addons. @param {string[]} files @param {boolean} share @returns {Promise<Sound[]>} */
  const bring = async (files, share) => {
    /** @type {{ jobs: Job[] }} */
    const { jobs } = await host.api('bring-sounds', { files, share });
    return (await Promise.all(jobs.map(kept))).flatMap(sound => sound || []);
  };
  /** The button that records something or takes files. @param {(files: File[]) => void} chosen */
  const picker = chosen => {
    const input = h('input', { type: 'file', accept: 'audio/*,.mp3,.m4a,.aac,.flac,.wav,.ogg,.opus', multiple: true, hidden: true, on: { change: () => { chosen([...(input.files || [])]); input.value = ''; } } });
    const start = async () => {
      if (!(await ready(REASON, () => { void start(); }))) return;
      const way = await host.choose(t('Add a sound'), [{ value: 'record', label: t('Record now'), note: t('With the microphone of this device'), icon: 'mic' }, { value: 'file', label: t('Choose a file'), note: t('Such as MP3, M4A, WAV or OGG'), icon: 'file-music' }]);
      if (way === 'file') void host.openFiles(input);
      if (way === 'record') { const file = await record(host); if (file) chosen([file]); }
    };
    return h('span', {}, button({ label: t('Sound'), icon: 'mic', onClick: () => { void start(); } }), input);
  };

  // --- Turning speech into text ---

  /** @param {string} id */
  const textOf = async id => /** @type {string} */ ((await host.api(`heard?id=${id}`)).text);
  /** Use the text of a sound as this page does it. @param {Sound} sound */
  const use = sound => host.attempt(async () => {
    const text = await textOf(sound.id);
    if (put) put(sound, text); else { texts.set(sound.id, text); views.get(sound.id)?.draw(); }
  });
  /** Follow the task that writes down a sound, also if another device started it. @param {Sound} sound @param {Job} job */
  const follow = (sound, job) => {
    if (followed.has(job.id)) return;
    followed.add(job.id);
    const stop = host.watchJob(job, now => {
      if (now.state === 'queued' || now.state === 'running') { change(sound.id, { job: now }); return; }
      stop();
      const asked = wanted.delete(sound.id);
      change(sound.id, { job: null, ...(now.state === 'succeeded' ? { heard: true } : {}) });
      if (now.state === 'failed' && asked) host.toast(now.error, { problem: true });
      if (now.state === 'succeeded' && asked) void use(known.get(sound.id) || sound);
    });
  };
  /** @param {Sound} sound */
  const transcribe = sound => host.attempt(() => host.askSpeech({ title: t`Transcribe “${sound.name}”`, confirm: t('Transcribe'), load: () => host.api('speech'), start: async choice => {
    const { job } = await host.api('transcribe', { sound: sound.id, ...choice });
    wanted.add(sound.id);
    texts.delete(sound.id);
    follow(sound, job);
  } }));
  /** Hand the text to a tool that cleans it up. @param {Sound} sound */
  const clean = sound => host.attempt(async () => { await host.shareFile({ name: `${sound.name}.txt`, kind: 'text', content: new Blob([await textOf(sound.id)], { type: 'text/plain' }) }); });
  /** @param {Sound} sound */
  const pass = sound => host.sendTo([{ id: `sound-${sound.id}`, name: sound.file, kind: 'audio', size: sound.size, thumb: '' }], [], { save: true });
  /** @param {Sound} sound */
  const more = async sound => {
    const way = await host.choose(sound.name, [
      ...(sound.heard ? [{ value: 'copy', label: t('Copy the text'), icon: 'copy' }, { value: 'clean', label: t('Clean up the text'), note: t('In another tool, or save it'), icon: 'wand-sparkles' }, { value: 'again', label: t('Transcribe again'), note: t('With another language or model'), icon: 'captions' }] : []),
      ...(put ? [{ value: 'pass', label: t('Use in another tool'), icon: 'wrench' }, { value: 'download', label: t('Download'), note: `${sound.file}, ${host.sizeText(sound.size)}`, icon: 'download' }] : [])]);
    if (way === 'copy') await host.attempt(async () => { await host.copyText(await textOf(sound.id), t('The text was copied.')); });
    if (way === 'clean') await clean(sound);
    if (way === 'again') await transcribe(sound);
    if (way === 'pass') await pass(sound);
    if (way === 'download') h('a', { href: sound.download, download: '' }).click();
  };

  // --- Showing them ---

  const quiet = () => { for (const view of views.values()) view.stop(); };
  /** @param {string} id @param {string} name */
  const make = (id, name) => {
    const sound = /** @type {Sound} */ (known.get(id));
    const player = createPlayer(host, { name, url: sound.full, seconds: sound.seconds, started: quiet });
    const tools = h('div', { class: 'row' });
    const status = h('span', { class: 'soft small grow' });
    const bar = h('progress', { class: 'progress', max: 1, 'aria-label': t`Transcribing ${name}` });
    const halt = button({ label: t('Stop'), icon: 'x', about: name, onClick: () => host.attempt(async () => { const job = known.get(id)?.job; if (job) await host.stopJob(job); }) });
    const working = h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, status, halt), bar);
    const text = h('div', { class: 'stack stack-tight fill' });
    let drawn = '';
    const draw = () => {
      const now = known.get(id) || sound;
      working.hidden = !now.job;
      tools.hidden = !!now.job;
      if (now.job) {
        fill(status, now.job.state === 'queued' || !now.job.part ? now.job.current || t('Waiting') : t`Transcribing · ${Math.floor(now.job.part * 100)} %`);
        if (now.job.part) bar.value = now.job.part; else bar.removeAttribute('value');
      }
      const words = put ? undefined : texts.get(id);
      const key = JSON.stringify([!!now.job, now.heard, words]);
      if (key === drawn) return;
      drawn = key;
      const focused = element.contains(document.activeElement) && document.activeElement !== player.play && document.activeElement?.tagName !== 'INPUT';
      fill(tools,
        !now.heard && button({ label: t('Transcribe'), about: name, icon: 'captions', onClick: () => { void transcribe(now); } }),
        now.heard && (put ? button({ label: t('Put the text into the note'), about: name, icon: 'text-cursor-input', onClick: () => { void use(now); } })
          : button({ label: words === undefined ? t('Show the text') : t('Hide the text'), about: name, icon: 'file-text', onClick: () => { if (words === undefined) void use(now); else { texts.delete(id); draw(); } } })),
        (now.heard || put) && button({ label: t('More'), about: name, icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void more(now); } }));
      fill(text, words !== undefined && h('p', { class: 'notes-text notes-heard', dir: 'auto', tabIndex: 0, role: 'region', 'aria-label': t`Text of ${name}` }, words));
      text.hidden = words === undefined;
      if (focused) /** @type {HTMLElement | null} */ ((now.job ? halt : tools.querySelector('button')))?.focus();
    };
    const element = h('div', { class: 'notes-sound', role: 'group', 'aria-label': t`Sound: ${name}` }, player.element, tools, working, text);
    draw();
    return { element, draw, stop: player.stop, name };
  };
  /** A sound that can be played. @param {string} id @param {string} name how the page calls it */
  const view = (id, name) => {
    if (!known.has(id)) return h('span', { class: 'notes-missing' }, host.icon('volume-x'), t`${name || t('Sound')}: this sound is missing.`);
    let found = views.get(id);
    if (!found || found.name !== (name || t('Sound'))) { found?.stop(); found = make(id, name || t('Sound')); views.set(id, found); }
    return found.element;
  };
  /** Forget what is no longer on the page. @param {string[]} ids */
  const only = ids => { for (const [id, found] of views) if (!ids.includes(id)) { found.stop(); views.delete(id); texts.delete(id); } };
  return { learn, send, bring, picker, view, only, quiet, pass, clean, progress, known: (/** @type {string} */ id) => known.get(id) };
}
