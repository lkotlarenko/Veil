/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Editor: choose files, edit pictures, moving pictures, videos or sound, and follow the export.

import { t } from '../../kit/i18n.js';
import { createFilm } from './film.js';
import { createMotion } from './motion.js';
import { createPictures } from './pictures.js';
import { same } from './edits.js';
import { createSound } from './sound.js';

/**
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {'motion' | 'image' | 'video' | 'audio'} Kind ``motion`` are pictures that move, or that shall
 */

const REASON = t('Videos and sound need FFmpeg, a free program. Pictures work without it.');
/** @type {Kind[]} */
const KINDS = ['motion', 'image', 'video', 'audio'];
const CAN_MOVE = /\.(gif|webp|png|apng|avif)$/i;

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, toast } = host;
  let ready = false;
  /** Photos that are frames of a moving picture. @type {Set<string>} */
  let framed = new Set();
  const work = h('div', { class: 'tool', hidden: true });

  // --- Files ---

  const field = host.fileField({ kinds: ['image', 'video', 'audio'], changed: files => { if (ready) taking = take(files); } });
  /** Ends when it is known which of the chosen files move. */
  let taking = Promise.resolve();
  /** Let the user add files without leaving the workspace. @param {'motion' | 'video' | 'audio'} kind */
  const addFiles = async kind => {
    const what = { motion: 'pictures', video: 'videos', audio: 'sounds' }[kind];
    let chosen = false;
    const use = button({ label: t`Add these ${what}`, kind: 'primary', disabled: true, onClick: () => { chosen = true; dialog.close(); } });
    const more = host.fileField({ kinds: [kind === 'motion' ? 'image' : kind], most: Math.max(1, 100 - field.files().length), changed: files => { use.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t`Add ${what}`, content: [more.element, h('div', { class: 'dialog-actions' }, use)] });
    dialog.body.classList.add('fill');
    try { await more.load(); } catch (error) { toast(host.explain(error), { problem: true }); }
    /** @type {HTMLElement | null} */ (more.element.querySelector('button'))?.focus();
    await dialog.closed;
    if (!chosen) return;
    if (kind === 'motion') framed = new Set([...framed, ...more.files().map(file => file.ref)]);
    field.set([...new Map([...field.files(), ...more.files()].map(file => [file.ref, file])).values()]);
    await taking;
    await spaces[kind].open();
  };
  const lost = (/** @type {string} */ ref) => field.set(field.files().filter(file => file.ref !== ref));
  const named = (/** @type {string} */ text) => { title.textContent = text; };
  const pictures = createPictures(host, { started: job => follow(job, 'image'), named });
  const film = createFilm(host, { started: job => follow(job, 'video'), add: () => { void addFiles('video'); }, lost, named, made: (file, here) => { void openFrames([file], here); } });
  const motion = createMotion(host, { started: job => follow(job, 'motion'), add: () => { void addFiles('motion'); }, lost, named });
  const sound = createSound(host, { started: job => follow(job, 'audio'), add: () => { void addFiles('audio'); }, lost, named });

  const spaces = { motion, image: pictures, video: film, audio: sound };
  /** @type {Record<Kind, { page: string, one: string, many: string, open: () => void }>} */
  const kinds = {
    motion: { page: 'moving', one: t('Edit moving picture'), many: t('moving pictures'), open: () => host.go('moving') },
    image: { page: 'edit', one: t('Edit picture'), many: 'pictures', open: () => host.go('edit') },
    video: { page: 'film', one: t('Edit video'), many: 'videos', open: () => host.go('film') },
    audio: { page: 'sound', one: t('Edit sound'), many: 'sounds', open: () => host.go('sound') },
  };
  const edit = {
    motion: button({ label: t('Edit'), icon: 'image-play', kind: 'primary', onClick: kinds.motion.open }),
    image: button({ label: t('Edit'), icon: 'image', kind: 'primary', onClick: kinds.image.open }),
    video: button({ label: t('Edit'), icon: 'film', kind: 'primary', onClick: kinds.video.open }),
    audio: button({ label: t('Edit'), icon: 'file-music', kind: 'primary', onClick: kinds.audio.open }),
  };
  /** Use pictures as frames, next to those that are there already. Nobody is taken away from another page. @param {InputFile[]} files @param {boolean} [here] */
  const openFrames = async (files, here = true) => {
    framed = new Set([...framed, ...files.map(file => file.ref)]);
    field.set([...new Map([...field.files(), ...files].map(file => [file.ref, file])).values()]);
    await taking;
    if (here) host.go('moving'); else toast(t('The frames are ready in the Editor.'));
  };
  const join = button({ label: t('Make them move'), icon: 'image-play', onClick: () => { void openFrames(only(field.files(), 'image')); } });
  const none = button({ label: t('Edit'), icon: 'sliders-horizontal', kind: 'primary', disabled: true });
  const setup = h('div', { class: 'stack fill' });
  const choosing = h('div', { class: 'tool' }, h('p', { class: 'soft' }, host.addon.description), setup,
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Pictures, videos and sound')), field.element),
    h('div', { class: 'stack stack-tight' }, h('div', { class: 'row' }, edit.motion, edit.image, edit.video, edit.audio, join, none), h('p', { class: 'soft small' }, t('Several videos or sounds can become one, and several pictures can become a moving one. Your original files always stay as they are.'))));
  const back = button({ label: t('Files'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => host.go('') });
  const title = h('h1', { tabIndex: -1, class: 'cut grow' }, host.addon.name);
  const tools = h('div', { class: 'ed-tools' });
  const head = h('header', { class: 'ed-head' }, back, title, tools);
  const area = h('div', {});
  fill(host.root, head, choosing, area, work);

  /** @param {InputFile[]} files @param {Kind} kind */
  const only = (files, kind) => files.filter(file => (kind === 'motion' ? file.kind === 'image' && (motion.moves(file.ref) || framed.has(file.ref)) : file.kind === kind && !motion.moves(file.ref)));
  /** @param {InputFile[]} files */
  const take = async files => {
    const unknown = files.filter(({ kind, ref, name }) => kind === 'image' && CAN_MOVE.test(name) && motion.moves(ref) === undefined);
    if (unknown.length) {
      for (const item of [...Object.values(edit), join]) item.hidden = true;
      none.hidden = false;
      await host.attempt(() => motion.learn(unknown.map(({ ref }) => ref)));
      if (!same(field.files().map(({ ref }) => ref), files.map(({ ref }) => ref))) return; // Somebody chose others meanwhile.
    }
    motion.take(only(files, 'motion'));
    pictures.take(only(files, 'image'));
    film.take(only(files, 'video'));
    sound.take(only(files, 'audio'));
    for (const kind of KINDS) {
      const count = only(files, kind).length;
      edit[kind].hidden = !count;
      edit[kind].lastChild?.replaceWith(count > 1 ? t`Edit ${count} ${kinds[kind].many}` : kinds[kind].one);
    }
    join.hidden = !only(files, 'image').some(({ ref }) => !framed.has(ref)) || files.filter(({ kind }) => kind === 'image').length < 2;
    none.hidden = files.length > 0;
  };

  // --- Results ---

  /** @param {Job} job @param {Kind} kind @param {boolean} [quiet] */
  function follow(job, kind, quiet = false) {
    const again = () => { work.hidden = true; delete work.dataset.job; fill(work); void show(only(field.files(), kind).length ? kinds[kind].page : ''); };
    const other = kind === 'image' ? t('Other pictures') : t('Other files');
    work.dataset.job = job.id;
    const { element } = host.resultCard(job, { quiet, owner: spaces[kind].owner, back: again, more: [{ label: t('Keep editing'), run: again }, { label: other, run: () => { framed.clear(); field.set([]); host.go(''); again(); } }] });
    fill(work, element);
    work.hidden = false;
    for (const space of Object.values(spaces)) space.close();
    choosing.hidden = true;
    fill(tools);
    named(host.addon.name);
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  }

  // --- Showing ---

  const checkPrograms = async () => {
    const card = field.files().some(file => file.kind !== 'image') ? await host.setupCard(REASON, () => { void checkPrograms(); }, ['ffmpeg']) : null;
    fill(setup, card);
    return !card;
  };
  const restore = async () => {
    const moving = motion.kept();
    const old = [moving, pictures.kept(), film.kept(), sound.kept()].filter(item => item !== null);
    ready = true;
    framed = new Set(moving?.files.map(({ ref }) => ref));
    // Somebody may have chosen files while the page was still loading.
    field.set([...new Map([...old.flatMap(item => item.files), ...field.files()].map(file => [file.ref, file])).values()]);
    await taking;
    for (const item of old) item.use();
  };
  /** What is shown: the choice of files, or one of the workspaces. @type {Kind | ''} */
  let shown = '';
  /** @param {string} path */
  const show = async path => {
    const kind = KINDS.find(item => kinds[item].page === path && only(field.files(), item).length);
    /** @type {Kind | ''} */
    let now = kind || '';
    if ((now === 'video' || now === 'audio') && !await checkPrograms()) now = '';
    for (const item of KINDS) if (item !== now) spaces[item].close();
    const change = () => {
      fill(area, now && spaces[now].element);
      fill(tools, now && spaces[now].bar);
      choosing.hidden = now !== '';
      back.hidden = now === '';
      head.classList.toggle('choosing', now === '');
      if (!now) named(host.addon.name);
    };
    change();
    if (now) {
      if (now !== 'image') host.showLoading(setup);
      const some = await spaces[now].open();
      if (now !== 'image') fill(setup);
      if (some === false) { spaces[now].close(); now = ''; host.go(''); change(); }
    }
    // The pressed button is gone, so go on with the first thing to do here.
    if (now !== shown) { if (now) spaces[now].focus(); else KINDS.map(item => edit[item]).find(item => !item.hidden)?.focus({ preventScroll: true }); }
    shown = now;
  };

  return {
    hide: () => { motion.pause(); film.pause(); sound.pause(); },
    show: async path => {
      if (!ready) {
        const [options, films, sounds, frames] = await Promise.all([host.api('options'), host.api('films/options'), host.api('sounds/options'), host.api('motion/options'), field.load(), pictures.load(), film.load(), sound.load(), motion.load()]);
        film.setFormats(films);
        sound.setFormats(sounds.formats);
        await restore();
        pictures.setOptions(options);
        motion.setOptions(frames, options.presets);
      } else await Promise.all([field.load(), pictures.load(), film.load(), sound.load(), motion.load()]);
      const running = ['export', 'film', 'sound', 'details', 'motion'].map(kind => host.runningJob(kind)).find(Boolean);
      if (running && !work.dataset.job) { follow(running, running.kind === 'motion' ? 'motion' : running.kind === 'film' ? 'video' : running.kind === 'sound' ? 'audio' : running.kind === 'export' ? 'image' : KINDS.find(kind => only(field.files(), kind).length) || 'image', true); return; }
      if (!work.dataset.job) await show(path);
    },
    receive: async given => {
      if (work.dataset.job) { toast(t('Wait until the export is finished.')); return; }
      const files = given.filter(({ kind }) => ['image', 'video', 'audio'].includes(kind));
      if (!files.length) return;
      const news = files.some(({ ref }) => !field.files().some(file => file.ref === ref));
      const dirty = KINDS.find(kind => spaces[kind].dirty());
      if (news && dirty && !await host.ask({ title: t('Open the new files?'), text: t('What you were editing is closed, and the edits are lost. Your files stay as they are.'), confirm: t('Open new files') })) { host.go(kinds[dirty].page); return; }
      if (news) { framed.clear(); field.set([]); pictures.clear(); }
      field.set(files);
      await taking;
      const kind = KINDS.find(item => only(files, item).length === files.length);
      const page = kind ? kinds[kind].page : '';
      host.go(page);
      if (!page) void show('');
    },
  };
}
