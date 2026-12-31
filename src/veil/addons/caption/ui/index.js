/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Caption: all pictures and videos, or one of them with everything that is written about it.

import { many, t } from '../../kit/i18n.js';

/** @typedef {{ id: number, name: string, added: number, text: string, picture: string, film: string, subtitles: boolean }} Picture ``film`` is the video that the picture was made of */
/** @typedef {import('../../../web/static/kit/events.js').Job} Job */

const PAGE = 60;
const KINDS = ['image', 'video'];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, button, fill, icon, toast } = host;
  let search = '';
  let typing = 0;
  /** What is shown of the list. @type {Picture[]} */
  let pictures = [];
  let total = 0;
  let run = 0;
  /** Ends when another picture is shown. */
  let shown = new AbortController();

  // --- All pictures ---

  /** @type {string[]} */
  let chosen = [];
  const take = button({ label: t('Continue'), icon: 'arrow-right', kind: 'primary', disabled: true, onClick: () => { void bring(chosen); } });
  const go = h('div', { hidden: true }, take);
  const chooser = host.fileField({ kinds: KINDS, changed: files => { chosen = files.map(({ ref }) => ref); take.disabled = !chosen.length || chooser.busy(); go.hidden = !chosen.length; } });
  const progress = h('div', { class: 'fill', hidden: true });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search in names and texts'), 'aria-label': t('Search in names and texts'), autocomplete: 'off', data: { search: '' }, on: { input: () => {
    clearTimeout(typing);
    typing = setTimeout(() => { search = field.value.trim(); void load(true); }, 300);
  } } });
  const finder = h('div', { class: 'search', hidden: true }, icon('search'), field);
  const status = h('p', { class: 'soft', role: 'status' });
  const list = h('ul', { class: 'caption-grid' });
  const more = button({ label: t('Show more'), onClick: () => { void load(false); } });
  const subtitleAll = button({ label: t('Make subtitles for all videos'), icon: 'captions', onClick: () => { void hear(); } });
  const describeAll = button({ label: t('Describe all of them'), icon: 'captions', onClick: () => { void describe(); } });
  const all = h('div', { class: 'stack fill' },
    h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('New pictures and videos')), h('p', { class: 'soft' }, t('Veil describes them in words, and writes subtitles for videos. Everything is done on this computer, unless you connect a service for it. Your files are not changed.')), chooser.element, go, progress),
    h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Your pictures and videos')), h('div', { class: 'row' }, describeAll, subtitleAll)), finder, status, list, h('div', {}, more)));
  const single = h('div', { class: 'stack fill', hidden: true });

  const draw = () => {
    finder.hidden = !total && !search;
    describeAll.hidden = total < 2;
    subtitleAll.hidden = pictures.filter(({ film }) => film).length < 2;
    more.hidden = pictures.length >= total;
    fill(status, total ? many(total, '{n} picture', '{n} pictures') : search ? t('No matches.') : t('No pictures yet.'));
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.picture : undefined;
    fill(list, pictures.map(item => h('li', {}, h('a', { class: 'caption-tile', href: `#/caption/picture/${item.id}`, data: { picture: item.id } },
      h('img', { class: 'private', src: item.picture, alt: '', loading: 'lazy' }), h('strong', { class: 'cut' }, item.name), item.film && h('span', { class: 'soft small row' }, icon('film'), item.subtitles ? t('Video with subtitles') : t('Video')), h('span', { class: 'soft small caption-words' }, item.text || t('No text yet'))))));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-picture="${focused}"]`))?.focus();
  };
  /** @param {boolean} fresh begin at the top, and keep as many as there are now */
  const load = async fresh => {
    run += 1;
    const mine = run;
    await host.attempt(async () => {
      /** @type {Picture[]} */
      let found = fresh ? [] : pictures;
      const wanted = fresh ? Math.max(PAGE, pictures.length) : pictures.length + PAGE;
      let count = Infinity;
      while (found.length < Math.min(wanted, count)) {
        const reply = await host.api(`pictures?${new URLSearchParams({ search, from: String(found.length) })}`);
        count = reply.total;
        if (!reply.pictures.length) break;
        found = [...found, ...reply.pictures];
      }
      if (mine !== run) return;
      [pictures, total] = [found, Number.isFinite(count) ? count : found.length];
      draw();
    });
  };

  /** Everything that the search finds, not only what is drawn. */
  const everything = async () => {
    /** @type {Picture[]} */
    const found = [];
    while (found.length < total) {
      const reply = await host.api(`pictures?${new URLSearchParams({ search, from: String(found.length) })}`);
      if (!reply.pictures.length) break;
      found.push(...reply.pictures);
    }
    return found;
  };
  const describe = () => host.attempt(async () => {
    const ids = (await everything()).map(({ id }) => String(id));
    await (await host.captions()).many({ count: ids.length, send: choice => host.api('captions/write', { ...choice, ids }) });
  });
  const hear = () => host.attempt(async () => {
    const ids = (await everything()).filter(({ film }) => film).map(({ id }) => String(id));
    await (await host.spoken()).many({ count: ids.length, send: choice => host.api('subtitles/write', { ...choice, ids }) });
  });

  // --- New ones ---

  /** @param {string[]} refs */
  const bring = async refs => {
    if (!refs.length) return;
    await host.attempt(async () => {
      const { job } = await host.api('add', { files: refs });
      const card = host.jobCard(job, (/** @type {Job} */ now) => {
        if (now.state !== 'succeeded') return host.jobProblem(now, { label: t('Try again'), run: () => { void bring(refs); } });
        const { added, failed } = /** @type {{ added: number[], failed: number }} */ (/** @type {unknown} */ (now.result));
        queueMicrotask(() => {
          fill(progress);
          progress.hidden = true;
          chooser.set([]);
          if (failed) toast(many(failed, '{n} file could not be opened.', '{n} files could not be opened.'), { problem: true });
          if (added.length === 1) host.go(`picture/${added[0]}`); else void load(true);
        });
        return [];
      });
      fill(progress, card.element);
      progress.hidden = false;
    });
  };

  // --- One picture ---

  /** @param {number} id */
  const showOne = async id => {
    shown.abort();
    shown = new AbortController();
    const { signal } = shown;
    host.showLoading(single);
    try {
      const { picture } = /** @type {{ picture: Picture }} */ (await host.api(`one?${new URLSearchParams({ id: String(id) })}`));
      const [captions, spoken] = await Promise.all([host.captions(), picture.film ? host.spoken() : null]);
      if (signal.aborted) return;
      const remove = button({ label: t('Remove from this page'), icon: 'trash', onClick: async () => {
        if (await host.attempt(() => host.api('remove', { ids: [id] }))) { toast(t('Removed. What is written about it stays with the picture.')); host.go(''); }
      } });
      const title = h('h1', { class: 'any-name', tabIndex: -1 }, picture.name);
      fill(single, h('div', {}, h('a', { class: 'button quiet', href: '#/caption' }, icon('arrow-left'), t('All pictures'))), title,
        h('div', { class: 'caption-one' }, h('img', { class: 'private', src: picture.picture, alt: picture.text || picture.name }), h('div', { class: 'stack fill' },
          spoken && h('section', { class: 'card stack fill' }, h('h2', {}, t('Subtitles')), spoken.panel({ id, ref: picture.film, name: picture.name, signal, automatic: true })),
          h('section', { class: 'card stack fill' }, h('h2', {}, t('Description')), captions.panel({ id, signal }), h('div', {}, remove)))));
      title.focus();
    } catch (error) {
      fill(single, host.emptyState({ icon: 'image', title: t('This picture is no longer here'), text: host.explain(error), action: { label: t('All pictures'), run: () => host.go('') } }));
    }
  };

  host.onChange(() => { if (!all.hidden) void load(true); });
  host.onAction(host.root, ({ action }) => { if (action !== 'back' || single.hidden) return false; host.go(''); return true; });
  fill(host.root, h('div', { class: 'tool' }, all, single));

  return {
    show: async path => {
      const id = Number(/^picture\/(\d{1,15})$/.exec(path)?.[1] || 0);
      all.hidden = !!id;
      single.hidden = !id;
      if (id) return showOne(id);
      shown.abort();
      await Promise.all([chooser.load(), load(true)]);
      return undefined;
    },
    hide: () => shown.abort(),
    canClose: () => !progress.childElementCount,
    receive: files => { host.go(''); void bring(files.map(({ ref }) => ref)); },
  };
}
