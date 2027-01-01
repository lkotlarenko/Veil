/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Feeds: what somebody follows, the list of articles, and the one that is open. A phone shows one of them at a time.

import { t } from '../../kit/i18n.js';
import { createArticle } from './article.js';
import { createList } from './list.js';
import { createManaging } from './manage.js';
import { choiceOf, LOOSE, pathOf } from './parts.js';
import { createSide } from './side.js';

/** @typedef {import('./parts.js').Choice} Choice @typedef {import('./parts.js').Sources} Sources @typedef {import('./parts.js').Article} Article */

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  /** @type {Choice} */
  let choice = { kind: 'unread', id: 0 };
  /** What is in the list, as a path. @type {string | null} */
  let listed = null;
  /** @type {Sources | null} */
  let sources = null;
  let following = 0;

  const title = h('h2', { class: 'grow any-name', tabIndex: -1 });
  const status = h('p', { class: 'soft small', role: 'status' });
  const welcome = h('div');
  const look = button({ label: t('Look for new articles'), icon: 'refresh-cw', onClick: () => { void refresh(); } });
  const more = button({ label: t('More'), icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void menu(); } });
  const read = button({ label: t('Mark all as read'), icon: 'check-check', iconOnly: true, kind: 'quiet', onClick: () => { void markAll(); } });

  const feedOf = (/** @type {number} */ id) => sources?.feeds.find(feed => feed.id === id);
  const add = () => { void managing.add(path => host.go(path)); };
  const side = createSide(host, { add });
  const list = createList(host, {
    changed: (feed, change) => side.count(feed, change),
    empty: words => words ? host.emptyState({ icon: 'search', title: t('No matches'), text: t('Veil looked in the titles and texts of these articles.') })
      : choice.kind === 'starred' ? host.emptyState({ icon: 'star', title: t('No stars yet'), text: t('Give a star to articles that you want to keep. Veil never deletes those.') })
        : choice.kind === 'unread' ? host.emptyState({ icon: 'circle-check', title: t('Everything read'), text: t('That was all for now.'), action: { label: t('Look for new articles'), icon: 'refresh-cw', run: () => { void refresh(); } } })
          : host.emptyState({ icon: 'newspaper', title: t('No articles yet'), text: t('They appear here after Veil has looked for them.') }),
  });
  const mark = (/** @type {Article} */ one, /** @type {boolean} */ on) => {
    one.read = on;
    article.drawTools();
    if (list.find(one.id)) void list.mark([one.id], on);
    else void host.attempt(async () => { await host.api('mark', { ids: [one.id], read: on }); side.count(one.feed, on ? -1 : 1); });
  };
  const star = (/** @type {Article} */ one, /** @type {boolean} */ on) => {
    /** @param {boolean} now */
    const show = now => { one.starred = now; article.drawTools(); list.star(one.id, now); side.count(one.feed, 0, now ? 1 : -1); };
    show(on);
    void host.attempt(() => host.api('star', { id: one.id, on })).then(worked => { if (!worked) show(!on); });
  };
  const article = createArticle(host, { back: () => host.go(pathOf(choice)), beside: way => { void step(way); }, mark, star, source: feedOf, keepers: () => sources?.keepers || [] });

  const draw = (/** @type {Sources} */ next) => {
    sources = next;
    side.draw(next);
    const some = next.feeds.length > 0;
    desk.hidden = !some;
    look.hidden = !some;
    fill(welcome, some ? null : host.emptyState({ icon: 'rss', title: t('Your own newspaper'), text: t('Follow the websites that you like to read. Their new articles then wait here, without advertising and without anybody watching. Veil suggests none.'), action: { label: t('Follow a website'), icon: 'plus', run: add }, also: { label: t('Bring a list of feeds'), icon: 'upload', run: () => { void managing.pickList(); } } }));
    if (next.job) follow(next.job);
    name();
  };
  const live = host.live(() => host.api('sources'), draw);

  /** @param {any} job */
  const follow = job => {
    if (following === job.id) return;
    following = job.id;
    look.disabled = true;
    host.watchJob(job, now => {
      if (['queued', 'running'].includes(now.state)) { fill(status, now.total > 1 ? t`Looking for new articles: ${now.done} of ${now.total}` : t('Looking for new articles …')); return; }
      following = 0;
      look.disabled = false;
      fill(status, now.result?.text || now.error || '');
      if (host.root.isConnected) { void live.reload(); if (listed !== null && !article.current()) void host.attempt(list.begin); }
    });
  };
  const managing = createManaging(host, { sources: () => sources, follow, reload: () => live.reload() });
  const refresh = (data = {}) => host.attempt(async () => { follow((await host.api('refresh', data)).job); });

  const name = () => {
    const names = { unread: t('Unread'), starred: t('With a star'), all: t('All articles'), feed: feedOf(choice.id)?.title, folder: choice.id === LOOSE ? t('Without a folder') : sources?.folders.find(folder => folder.id === choice.id)?.name };
    fill(title, names[choice.kind] || t('No longer there'));
    read.hidden = choice.kind === 'starred';
    const problem = choice.kind === 'feed' ? feedOf(choice.id)?.problem : '';
    fill(trouble, problem);
  };
  const trouble = h('p', { class: 'problem' });

  const markAll = async () => {
    /** @type {any} */
    let reply;
    if (!await host.attempt(async () => { reply = await host.api('mark/all', { ...(choice.kind === 'feed' ? { feed: choice.id } : choice.kind === 'folder' ? { folder: choice.id } : {}), until: list.until() }); })) return;
    const again = () => Promise.all([live.reload(), host.attempt(list.begin)]);
    host.toast(reply.changed ? reply.text : t('Everything was read already.'), reply.changed ? { action: { label: t('Undo'), run: () => { void host.attempt(async () => { await host.api('mark/undo', { undo: reply.undo }); await again(); }); } } } : {});
    await again();
  };

  const menu = async () => {
    const feed = choice.kind === 'feed' ? feedOf(choice.id) : undefined;
    const folder = choice.kind === 'folder' ? sources?.folders.find(one => one.id === choice.id) : undefined;
    const home = () => host.go('unread');
    const chosen = await host.choose(feed?.title || folder?.name || t('Feeds'), [
      ...(feed ? [{ value: 'look', label: t('Look for new articles here'), icon: 'refresh-cw' }, { value: 'change', label: t('Name, folder and whole text'), icon: 'pencil' }, { value: 'leave', label: t('Stop following'), icon: 'trash', danger: true }] : []),
      ...(folder ? [{ value: 'look', label: t('Look for new articles here'), icon: 'refresh-cw' }, { value: 'rename', label: t('Rename the folder'), icon: 'pencil' }, { value: 'unfold', label: t('Delete the folder'), icon: 'trash', danger: true }] : []),
      { value: 'settings', label: t('Settings of Feeds'), icon: 'settings' }, { value: 'bring', label: t('Bring a list of feeds'), note: t('An OPML file of another reader.'), icon: 'upload' }, { value: 'save', label: t('Save my list of feeds'), note: t('As an OPML file that other readers understand.'), icon: 'download' }]);
    if (chosen === 'look') void refresh({ [choice.kind]: choice.id });
    else if (chosen === 'change' && feed) managing.change(feed);
    else if (chosen === 'leave' && feed) void managing.leave(feed, home);
    else if (chosen === 'rename' && folder) void managing.rename(folder);
    else if (chosen === 'unfold' && folder) void managing.unfold(folder, home);
    else if (chosen === 'settings') { if (await host.openSettings()) await host.attempt(list.begin); }
    else if (chosen === 'bring') void managing.pickList();
    else if (chosen === 'save') managing.save();
  };

  const toSide = h('span', { class: 'fd-back' }, button({ label: t('Your feeds'), icon: 'panel-left', iconOnly: true, kind: 'quiet', onClick: () => host.go('') }));
  const middle = h('section', { class: 'fd-middle stack fill', 'aria-label': t('Articles') }, h('div', { class: 'row fd-listhead' }, toSide, title, read, more), trouble, list.element);
  const desk = h('div', { class: 'fd-desk', hidden: true }, side.element, middle, article.element);
  const page = h('div', { class: 'fd stack fill' }, h('div', { class: 'row row-apart fd-top' }, h('h1', { tabIndex: -1 }, host.addon.name), look), status, welcome, desk);
  fill(host.root, page);

  /** Go to the article before or after the open one. @param {1 | -1} way */
  const step = async way => {
    const next = await list.beside(article.current()?.id || 0, way);
    if (next) host.go(`article/${next.id}`); else host.toast(way > 0 ? t('This was the last article.') : t('This is the first article.'));
  };
  const withArticle = (/** @type {(one: Article) => void} */ work) => () => { const one = article.current(); if (one) work(one); };
  host.onKey({ j: () => { void step(1); }, k: () => { void step(-1); }, m: withArticle(one => mark(one, !one.read)), s: withArticle(one => star(one, !one.starred)), o: () => article.openPage(), w: () => { void article.whole(); } });
  host.onAction(host.root, ({ action }) => {
    const one = article.current();
    if (!one) return false;
    if (action === 'prevTab' || action === 'nextTab') void step(action === 'nextTab' ? 1 : -1);
    else if (action === 'extra' && article.element.contains(document.activeElement)) star(one, !one.starred);
    else if (action === 'back' && page.dataset.at === 'article') host.go(pathOf(choice));
    else return false;
    return true;
  });
  host.showPrompts(article.element, [[['l1', 'r1'], t('Previous or next article')], [['south'], t('Select')], [['west'], t('Star')], [['east'], t('Back to the list')]]);

  /** @param {string} path */
  const show = async path => {
    const number = Number(/^article\/(\d{1,15})$/.exec(path)?.[1] || 0);
    const before = page.dataset.at;
    page.dataset.at = number ? 'article' : path && path !== 'add' ? 'list' : 'side';
    if (!number) { article.close(); list.select(0); choice = choiceOf(path) || { kind: 'unread', id: 0 }; side.mark(choice); name(); }
    await Promise.all([
      number ? (async () => {
        const one = await article.open(number);
        if (!one) return;
        list.select(number);
        if (!one.read) mark(one, true);
        scrollTo({ top: 0 });
        if (before !== 'article' || document.activeElement === document.body) article.focus();
      })() : null,
      live.reload(),
      // Coming back from an article, the list stays as it was.
      number && listed !== null ? null : before === 'article' && listed === pathOf(choice) ? null : (async () => { listed = pathOf(choice); await list.open(choice); })(),
    ]);
    if (path === 'add') add();
  };
  return { show, receive: files => { void managing.bring({ file: files[0].ref }); }, settingsChanged: () => { if (host.root.isConnected) void host.attempt(list.begin); } };
}
