/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Editor: choose files, edit pictures or videos, and follow the export.

import { createFilm } from './film.js';
import { createPictures } from './pictures.js';

/**
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {'image' | 'video'} Kind
 */

const REASON = 'Videos need FFmpeg, a free program. Pictures work without it.';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, toast } = host;
  let ready = false;
  const work = h('div', { class: 'tool', hidden: true });

  // --- Files ---

  const field = host.fileField({ kinds: ['image', 'video'], changed: files => { if (ready) take(files); } });
  /** Let the user add videos without leaving the film. */
  const addVideos = async () => {
    const room = 100 - field.files().length;
    let chosen = false;
    const use = button({ label: 'Add to the video', kind: 'primary', disabled: true, onClick: () => { chosen = true; dialog.close(); } });
    const more = host.fileField({ kinds: ['video'], most: Math.max(1, room), changed: files => { use.disabled = !files.length; } });
    const dialog = host.openDialog({ title: 'Add videos', content: [more.element, h('div', { class: 'dialog-actions' }, use)] });
    dialog.body.classList.add('fill');
    try { await more.load(); } catch (error) { toast(host.explain(error), { problem: true }); }
    /** @type {HTMLElement | null} */ (more.element.querySelector('button'))?.focus();
    await dialog.closed;
    if (!chosen) return;
    field.set([...new Map([...field.files(), ...more.files()].map(file => [file.ref, file])).values()]);
    await film.open();
  };
  const pictures = createPictures(host, { started: job => follow(job, 'image') });
  const film = createFilm(host, { started: job => follow(job, 'video'), add: () => { void addVideos(); }, lost: ref => field.set(field.files().filter(file => file.ref !== ref)) });

  /** @type {Record<Kind, { page: string, one: string, many: string, open: () => void }>} */
  const kinds = {
    image: { page: 'edit', one: 'Edit picture', many: 'pictures', open: () => host.go('edit') },
    video: { page: 'film', one: 'Edit video', many: 'videos', open: () => host.go('film') },
  };
  const edit = {
    image: button({ label: 'Edit', icon: 'image', kind: 'primary', onClick: kinds.image.open }),
    video: button({ label: 'Edit', icon: 'film', kind: 'primary', onClick: kinds.video.open }),
  };
  const none = button({ label: 'Edit', icon: 'sliders-horizontal', kind: 'primary', disabled: true });
  const setup = h('div', { class: 'stack fill' });
  const choosing = h('div', { class: 'tool' }, h('p', { class: 'soft' }, host.addon.description), setup,
    h('section', { class: 'card stack fill' }, h('h2', {}, 'Pictures and videos'), field.element),
    h('div', { class: 'stack stack-tight' }, h('div', { class: 'row' }, edit.image, edit.video, none), h('p', { class: 'soft small' }, 'Several videos can become one. Your original files always stay as they are.')));
  const back = button({ label: 'Files', icon: 'arrow-left', kind: 'quiet', onClick: () => host.go('') });
  const head = h('header', { class: 'row ed-head' }, back, h('h1', { tabIndex: -1 }, host.addon.name));
  const area = h('div', {});
  fill(host.root, head, choosing, area, work);

  /** @param {InputFile[]} files @param {Kind} kind */
  const only = (files, kind) => files.filter(file => file.kind === kind);
  /** @param {InputFile[]} files */
  const take = files => {
    pictures.take(only(files, 'image'));
    film.take(only(files, 'video'));
    for (const kind of /** @type {Kind[]} */ (['image', 'video'])) {
      const count = only(files, kind).length;
      edit[kind].hidden = !count;
      edit[kind].lastChild?.replaceWith(count > 1 ? `Edit ${count} ${kinds[kind].many}` : kinds[kind].one);
    }
    none.hidden = files.length > 0;
  };

  // --- Results ---

  /** @param {Job} job @param {Kind} kind */
  function follow(job, kind) {
    const again = () => { work.hidden = true; delete work.dataset.job; fill(work); void show(field.files().some(file => file.kind === kind) ? kinds[kind].page : ''); };
    const other = kind === 'image' ? 'Other pictures' : 'Other files';
    work.dataset.job = job.id;
    const { element } = host.resultCard(job, { owner: (kind === 'image' ? pictures : film).owner, back: again, more: [{ label: 'Keep editing', run: again }, { label: other, run: () => { field.set([]); host.go(''); again(); } }] });
    fill(work, element);
    work.hidden = false;
    pictures.close();
    film.close();
    choosing.hidden = true;
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('button')));
  }

  // --- Showing ---

  const checkPrograms = async () => {
    const card = only(field.files(), 'video').length ? await host.setupCard(REASON, () => { void checkPrograms(); }) : null;
    fill(setup, card);
    return !card;
  };
  const restore = () => {
    const old = [pictures.kept(), film.kept()].filter(item => item !== null);
    ready = true;
    field.set(old.flatMap(item => item.files));
    for (const item of old) item.use();
  };
  /** What is shown: the choice of files, or one of the workspaces. */
  let shown = '';
  /** @param {string} path */
  const show = async path => {
    const files = field.files();
    let page = path === 'edit' && only(files, 'image').length ? 'edit' : path === 'film' && only(files, 'video').length ? 'film' : '';
    if (page === 'film' && !await checkPrograms()) page = '';
    if (page !== 'film') film.close();
    if (page !== 'edit') pictures.close();
    fill(area, page === 'film' ? film.element : page && pictures.element);
    choosing.hidden = page !== '';
    back.hidden = page === '';
    head.classList.toggle('choosing', page === '');
    if (page === 'film') {
      host.showLoading(setup);
      const some = await film.open();
      fill(setup);
      if (!some) { host.go(''); page = ''; choosing.hidden = false; back.hidden = true; film.close(); fill(area); }
    } else if (page === 'edit') pictures.open();
    // The pressed button is gone, so go on with the first thing to do here.
    if (page !== shown) { if (page) (page === 'film' ? film : pictures).focus(); else [edit.image, edit.video].find(item => !item.hidden)?.focus({ preventScroll: true }); }
    shown = page;
  };

  return {
    hide: () => film.pause(),
    show: async path => {
      if (!ready) {
        const [options, films] = await Promise.all([host.api('options'), host.api('films/options'), field.load(), pictures.load(), film.load()]);
        film.setFormats(films);
        restore();
        pictures.setOptions(options);
      } else await Promise.all([field.load(), pictures.load(), film.load()]);
      const running = host.runningJob();
      if (running && running.kind !== 'still' && !work.dataset.job) { follow(running, running.kind === 'film' ? 'video' : 'image'); return; }
      if (!work.dataset.job) await show(path);
    },
    receive: async given => {
      if (work.dataset.job) { toast('Wait until the export is finished.'); return; }
      const files = given.filter(file => file.kind === 'image' || file.kind === 'video');
      if (!files.length) return;
      const page = files.every(file => file.kind === 'image') ? 'edit' : files.every(file => file.kind === 'video') ? 'film' : '';
      const news = files.some(({ ref }) => !field.files().some(file => file.ref === ref));
      const dirty = pictures.dirty() || film.dirty();
      if (news && dirty && !await host.ask({ title: 'Open the new files?', text: 'What you were editing is closed, and the edits are lost. Your files stay as they are.', confirm: 'Open new files' })) { host.go(film.dirty() ? 'film' : 'edit'); return; }
      if (news) { field.set([]); pictures.clear(); }
      field.set(files);
      host.go(page);
      if (!page) void show('');
    },
  };
}
