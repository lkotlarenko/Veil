/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One work: what it is, and its chapters.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { download, saveChapters } from './files.js';
import { chapterName, chooseShelves, chooseStatus, coverPicture, dateText, isOnline, progressText, statusName } from './parts.js';

/** A work can have thousands of chapters. So many are drawn at once. */
const PART = 100;
/** What somebody only looks at is asked for again after so many seconds. */
const FRESH = 3600;
const RATINGS = ['', t('For everyone'), t('Suggestive'), t('For adults')];
/** @type {Record<string, string>} */
const STATES = { ongoing: t('Ongoing'), completed: t('Finished'), cancelled: t('Cancelled'), hiatus: t('On a break') };

/** @typedef {import('./parts.js').Chapter} Chapter
 * @typedef {import('./parts.js').Work & { about: string, tags: string[], state: string, rating: number, link: string, notes: string, mode: string, shelves: number[], list: Chapter[], next: number, started: boolean, checked: number, source: string }} Details */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createWork(host) {
  const { h, fill, icon, button } = host;
  /** @type {Details | null} */
  let work = null;
  let newest = false;
  let shown = PART;
  let shownId = 0;
  let run = 0;
  /** Whether the site is being asked for the chapters. */
  let asking = false;
  /** What had the focus last. It can be drawn again while a dialog is open. */
  let lastKey = '';
  const element = h('div', { class: 'stack fill fo-work', on: { focusin: (/** @type {FocusEvent} */ event) => { lastKey = /** @type {HTMLElement} */ (event.target).dataset.key || ''; } } });

  /** Do something with the work and show the result. The focus stays on the same button. @param {() => Promise<unknown>} action */
  const then = async action => { await action(); await load(); };
  /** @param {Chapter[]} chapters @param {boolean} read */
  const mark = (chapters, read) => host.attempt(() => host.api('read', { ids: chapters.map(chapter => chapter.id), read }));

  /** Ask which chapters should come to this computer. @param {Chapter[]} away */
  const downloadSome = async away => {
    if (away.length === 1) { await download(host, [away[0].id]); return; }
    const unread = away.filter(chapter => !chapter.read);
    const chosen = await host.choose(t('Download'), [
      ...[5, 10, 25].filter(count => count < unread.length).map(count => ({ value: unread.slice(0, count), label: t`The next ${count} chapters`, icon: 'cloud-download' })),
      ...(unread.length && unread.length < away.length ? [{ value: unread, label: t('Everything unread'), note: many(unread.length, '{n} chapter', '{n} chapters'), icon: 'eye' }] : []),
      { value: away, label: t('Everything'), note: many(away.length, '{n} chapter', '{n} chapters'), icon: 'library' },
    ]);
    if (chosen) await download(host, chosen.map(chapter => chapter.id));
  };
  /** @param {boolean} kept */
  const keep = async kept => {
    if (!work) return;
    const { id } = work;
    if (await host.attempt(() => host.api('keep', { id, kept }))) host.toast(kept ? t('Added to your library.') : t('Removed from your library.'));
    await load();
  };
  /** Ask the source for news. @param {boolean} tell whether to say that there are none */
  const refresh = async tell => {
    if (!work) return;
    const { id } = work;
    const worked = await host.attempt(async () => {
      const { fresh } = await host.api('refresh', { id });
      if (tell) host.toast(fresh ? `${many(fresh, '{n} new chapter', '{n} new chapters')}.` : t('There are no new chapters.'));
    });
    if (worked && shownId === id) await load();
  };

  /** @param {Chapter} chapter */
  const chapterMenu = async chapter => {
    if (!work) return;
    const before = work.list.slice(0, work.list.indexOf(chapter) + 1);
    const online = isOnline(work);
    const own = chapter.here && work.origin !== 'folder';
    const chosen = await host.choose(chapterName(chapter), [
      { value: 'open', label: t('Start reading'), icon: 'book-open' },
      chapter.read ? { value: 'unread', label: t('Mark as unread'), icon: 'undo-2' } : { value: 'read', label: t('Mark as read'), icon: 'check' },
      ...(before.length > 1 ? [{ value: 'before', label: t('Mark everything up to here as read'), icon: 'list-checks' }] : []),
      ...(online && !chapter.here && !chapter.locked ? [{ value: 'download', label: t('Download'), icon: 'cloud-download' }] : []),
      ...(chapter.here && !chapter.problem ? [{ value: 'save', label: t('Save as a file…'), icon: 'download' }] : []),
      ...(own ? [{ value: 'delete', label: online ? t('Delete the download') : t('Delete this file from Folio'), icon: 'trash', danger: !online }] : []),
    ]);
    if (chosen === 'open') host.go(`read/${chapter.id}`);
    else if (chosen === 'read' || chosen === 'unread') await then(() => mark([chapter], chosen === 'read'));
    else if (chosen === 'before') await then(() => mark(before, true));
    else if (chosen === 'download') await download(host, [chapter.id]);
    else if (chosen === 'save') await saveChapters(host, [chapter.id]);
    else if (chosen === 'delete' && online) await then(() => host.attempt(() => host.api('delete', { ids: [chapter.id] })));
    else if (chosen === 'delete' && await host.ask({ title: t('Delete this file?'), text: t('Only the copy that Folio keeps is deleted. This cannot be undone.'), confirm: t('Delete') })) await then(() => host.attempt(() => host.api('delete', { ids: [chapter.id] })));
  };
  const more = async () => {
    if (!work) return;
    const { id, list, unread, origin } = work;
    const online = isOnline(work);
    const here = list.filter(chapter => chapter.here && !chapter.problem);
    const away = list.filter(chapter => !chapter.here && !chapter.locked);
    const chosen = await host.choose(work.title, [
      ...(unread ? [{ value: 'read', label: t('Mark everything as read'), icon: 'check' }] : []), ...(unread < list.length ? [{ value: 'unread', label: t('Mark everything as unread'), icon: 'undo-2' }] : []),
      ...(online ? [{ value: 'refresh', label: t('Check for new chapters'), icon: 'refresh-cw' }] : []),
      ...(online && away.length ? [{ value: 'download', label: t('Download'), note: t`${many(away.length, '{n} chapter', '{n} chapters')} not here yet`, icon: 'cloud-download' }] : []),
      ...(here.length ? [{ value: 'save', label: t('Save as files…'), note: many(here.length, '{n} chapter', '{n} chapters'), icon: 'download' }] : []),
      ...(online && here.length ? [{ value: 'free', label: t('Delete all downloads'), note: many(here.length, '{n} chapter', '{n} chapters'), icon: 'trash' }] : []),
      ...(online && work.kept ? [{ value: 'drop', label: t('Remove from the library'), icon: 'x' }] : []),
      ...(origin === 'own' ? [{ value: 'delete', label: t('Delete from Folio'), icon: 'trash', danger: true }] : []),
    ]);
    if (chosen === 'read' || chosen === 'unread') await then(() => host.attempt(() => host.api('read', { work: id, read: chosen === 'read' })));
    else if (chosen === 'refresh') await refresh(true);
    else if (chosen === 'download') await downloadSome(away);
    else if (chosen === 'save') await saveChapters(host, here.map(chapter => chapter.id));
    else if (chosen === 'free') await then(() => host.attempt(() => host.api('delete', { ids: here.map(chapter => chapter.id) })));
    else if (chosen === 'drop') await keep(false);
    else if (chosen === 'delete' && await host.ask({ title: t`Delete “${work.title}”?`, text: t`The ${many(list.length, '{n} copy', '{n} copies')} that Folio keeps will be deleted. This cannot be undone.`, confirm: t('Delete') })) {
      const before = id;
      shownId = 0; // Nobody asks for it while it goes away.
      if (await host.attempt(() => host.api('delete', { ids: list.map(chapter => chapter.id) }))) host.go(''); else shownId = before;
    }
  };

  /** @param {Chapter} chapter */
  const row = chapter => {
    const facts = [chapter.problem || progressText(chapter), chapter.locked && !chapter.here && t('Locked by its site'), chapter.online && chapter.here && t('Downloaded'), chapter.team, chapter.language, chapter.published > 0 && dateText(chapter.published)].filter(Boolean).join(' · ');
    return h('li', { class: `fo-chapter ${chapter.read ? 'read' : ''}` },
      h('button', { type: 'button', class: 'fo-open', data: { key: `open-${chapter.id}` }, on: { click: () => host.go(`read/${chapter.id}`) } },
        icon(chapter.problem ? 'triangle-exclamation-point' : chapter.read ? 'circle-check' : chapter.page > 0 ? 'book-open' : 'circle'),
        h('span', { class: 'fo-text' }, h('span', { class: 'any-name' }, chapterName(chapter)), h('span', { class: `small ${chapter.problem ? 'problem' : 'soft'}` }, facts))),
      h('button', { type: 'button', class: 'button quiet icon-only', 'aria-label': t`More for ${chapterName(chapter)}`, title: t('More'), data: { key: `more-${chapter.id}` }, on: { click: () => { void chapterMenu(chapter); } } }, icon('ellipsis')));
  };

  const draw = () => {
    if (!work) return;
    const now = work;
    const key = element.contains(document.activeElement) || document.activeElement === document.body ? lastKey : '';
    const next = now.list.find(chapter => chapter.id === now.next) || now.list[0];
    const facts = [now.people.join(', '), now.source, STATES[now.state], RATINGS[now.rating], many(now.list.length, '{n} chapter', '{n} chapters'), now.unread > 0 && t`${now.unread.toLocaleString(LOCALE)} unread`].filter(Boolean);
    const list = newest ? [...now.list].reverse() : now.list;
    const keyed = (/** @type {string} */ name, /** @type {HTMLElement} */ item) => { item.dataset.key = name; return item; };
    fill(element,
      h('div', { class: 'fo-head' }, coverPicture(host, now.cover), h('div', { class: 'stack' }, h('h1', { tabIndex: -1 }, now.title), h('p', { class: 'soft' }, facts.join(' · ')),
        h('div', { class: 'row' },
          next && keyed('go', button({ label: now.next ? (now.started ? t('Continue') : t('Start reading')) : t('Read again'), icon: 'book-open', kind: 'primary', first: true, onClick: () => host.go(`read/${next.id}`) })),
          isOnline(now) && !now.kept && keyed('keep', button({ label: t('Add to library'), icon: 'plus', onClick: () => { void keep(true); } })),
          keyed('status', button({ label: statusName(now.status), icon: 'flag', onClick: () => { void then(() => chooseStatus(host, now)); } })),
          keyed('shelves', button({ label: now.shelves.length ? many(now.shelves.length, '{n} shelf', '{n} shelves') : t('Shelves'), icon: 'library', onClick: () => { void then(() => chooseShelves(host, now.id)); } })),
          keyed('notes', button({ label: t('Notes'), icon: 'pencil', onClick: () => { void then(() => host.askText({ title: t('Notes'), label: t('Only you see this'), value: now.notes, confirm: t('Save'), multiline: true, maxLength: 20000 }, notes => host.api('work', { id: now.id, notes }))); } })),
          now.link && h('a', { class: 'button', href: now.link, target: '_blank', rel: 'noopener noreferrer', data: { key: 'link' } }, icon('external-link'), t('Web page')),
          keyed('menu', button({ label: t('More'), icon: 'ellipsis', iconOnly: true, onClick: () => { void more(); } }))))),
      now.notes && h('div', { class: 'card fo-notes' }, now.notes),
      now.about && h('details', { class: 'fo-about', open: now.about.length < 400 }, h('summary', { data: { key: 'about' } }, t('What it is about')), h('p', {}, now.about)),
      now.tags.length > 0 && h('ul', { class: 'row small soft', 'aria-label': t('Tags') }, now.tags.slice(0, 30).map(tag => h('li', { class: 'fo-tag' }, tag))),
      h('div', { class: 'row row-apart' }, h('h2', {}, t('Chapters')), list.length > 1 && keyed('order', button({ label: newest ? t('Newest first') : t('Oldest first'), icon: 'arrow-up-down', kind: 'quiet', onClick: () => { newest = !newest; draw(); } }))),
      asking && !list.length ? h('p', { class: 'row soft', role: 'status' }, icon('loader-circle', 'spinner'), t('Asking the site for the chapters…')) : !list.length && h('p', { class: 'soft' }, t('There are no chapters here.')),
      h('ul', { class: 'fo-chapters' }, list.slice(0, shown).map(row)),
      list.length > shown && h('div', {}, keyed('rest', button({ label: t`Show more of ${list.length.toLocaleString(LOCALE)} chapters`, icon: 'chevron-down', onClick: () => {
        const from = shown;
        shown += PART * 2;
        draw();
        /** @type {HTMLElement | null} */ (element.querySelector(`[data-key="open-${list[from].id}"]`))?.focus();
      } }))));
    if (key) /** @type {HTMLElement | null} */ (element.querySelector(`[data-key="${key}"]`) || element.querySelector('[data-key="go"]'))?.focus({ preventScroll: true });
  };
  const load = async () => {
    // Several changes can follow each other quickly. Only the answer to the last question is new enough.
    const mine = run += 1;
    /** @type {Details} */
    const found = await host.api(`work/${shownId}`);
    if (mine !== run || found.id !== shownId) return;
    work = found;
    draw();
  };
  /** A site that was only searched did not say yet which chapters there are. */
  const complete = async () => {
    if (!work || !isOnline(work) || asking) return;
    const { id, list, kept, checked } = work;
    if (list.length && (kept || !checked || Date.now() / 1000 - checked < FRESH)) return;
    asking = true;
    draw();
    try { await host.attempt(() => host.api('refresh', { id })); } finally { asking = false; }
    if (shownId === id) await load(); else await complete();
  };
  return {
    element,
    show: async next => { if (next !== shownId) { shownId = next; shown = PART; lastKey = ''; work = null; host.showLoading(element); } await load(); void complete(); },
    changed: () => { if (shownId) load().catch(() => {}); },
  };
}
