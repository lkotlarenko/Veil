/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Feeds of the demo: a few feeds with articles that are a part of this website, and what somebody does with them, like
// addons/feeds/store.py. Following another website needs the program.

import { VeilError } from '../kit/api.js';
import { LANGUAGE, many, t } from '../kit/i18n.js';
import { cards } from './cards.js';
import { keep, notHere } from './store.js';
import { line, next, one, plain, problem, words } from './typed.js';

/** @typedef {{ id: number, feed: number, title: string, author: string, published: number, excerpt: string, content: any[], words: string }} Story */
/** @typedef {{ id: number, title: string, folder: number | null }} Source */
/** @typedef {{ sources: Source[], folders: { id: number, name: string }[], read: Record<string, number>, starred: Record<string, number>, last: Record<string, number> }} State */

const PAGE = 50;
const SINCE = Date.now() / 1000;
const noFeed = () => problem(t('You do not follow this feed any more.'), 'missing');
const noArticle = () => problem(t('This article is no longer there.'), 'missing');
const noFolder = () => problem(t('This folder is no longer there.'), 'missing');
const now = () => Date.now() / 1000;

/** @type {Promise<{ stories: Story[], kept: ReturnType<typeof keep<State>> }> | null} */
let ready = null;
const open = () => (ready ??= fetch(`demo/feeds.${LANGUAGE}.json`).then(reply => reply.json()).then(given => {
  const names = [...new Set(given.map((/** @type {any} */ feed) => feed.folder).filter(Boolean))];
  let id = given.reduce((/** @type {number} */ sum, /** @type {any} */ feed) => sum + feed.articles.length, 0) + 1;
  const stories = given.flatMap((/** @type {any} */ feed, /** @type {number} */ at) => feed.articles.map((/** @type {any} */ { hours, ...story }) => ({ ...story, id: id -= 1, feed: at + 1, published: SINCE - hours * 3600 })));
  const kept = keep('feeds', () => /** @type {State} */ ({
    sources: given.map((/** @type {any} */ feed, /** @type {number} */ at) => ({ id: at + 1, title: feed.title, folder: names.indexOf(feed.folder) + 1 || null })),
    folders: names.map((name, at) => ({ id: at + 1, name })), read: {}, starred: {}, last: { folders: names.length },
  }));
  return { stories: stories.sort((/** @type {Story} */ a, /** @type {Story} */ b) => b.published - a.published), kept };
}));

/** @param {State} state @param {Story} story */
const item = (state, { id, feed, title, excerpt, published }) => ({ id, feed, source: one(state.sources, feed).title, icon: false, title, excerpt, picture: -1, published, read: !!state.read[id], starred: !!state.starred[id], sound: false, film: false });

/** @param {Story[]} stories @param {State} state @param {{ only?: string, feed?: number, folder?: number, search?: string, until?: number, since?: number }} which */
function choose(stories, state, { only = '', feed = 0, folder = 0, search = '', until = 0, since = 0 }) {
  const wanted = plain(search).split(/\s+/).filter(Boolean).slice(0, 8);
  return stories.filter(story => {
    const source = state.sources.find(known => known.id === story.feed);
    return source && (only !== 'unread' || !state.read[story.id] || (since > 0 && state.read[story.id] >= since)) && (only !== 'starred' || state.starred[story.id]) && (!feed || story.feed === feed)
      && (!folder || source.folder === (folder < 0 ? null : folder)) && (!until || story.id <= until) && wanted.every(word => plain(`${story.title}\n${story.author}\n${story.words}`).includes(word));
  });
}

/** The folder that somebody chose, or a new one. @param {State} state @param {any} data */
function folderOf(state, data) {
  const name = line(data.folder_name, 60);
  if (!name) return data.folder ? one(state.folders, data.folder, noFolder).id : null;
  const known = state.folders.find(folder => folder.name === name);
  if (known) return known.id;
  const id = next(state, 'folders');
  state.folders.push({ id, name });
  return id;
}

/** @type {Record<string, (stories: Story[], state: State, query: URLSearchParams, id: string) => any>} */
const SHOWN = {
  sources: (stories, state) => {
    const byName = (/** @type {string} */ a, /** @type {string} */ b) => a.localeCompare(b, LANGUAGE);
    return {
      feeds: state.sources.map(({ id, title, folder }) => {
        const own = stories.filter(story => story.feed === id);
        return { id, title, folder, address: `https://example.org/${id}/feed.xml`, site: '', whole: false, icon: false, articles: own.length, unread: own.filter(story => !state.read[story.id]).length, checked: SINCE, problem: '' };
      }).sort((a, b) => byName(a.title, b.title)),
      folders: [...state.folders].sort((a, b) => byName(a.name, b.name)), starred: choose(stories, state, { only: 'starred' }).length, job: null, keepers: [{ id: 'cards', name: t('Cards') }],
    };
  },
  list: (stories, state, query) => {
    const from = Number(query.get('from')) || 0;
    const found = choose(stories, state, { only: query.get('only') || '', feed: Number(query.get('feed')) || 0, folder: Number(query.get('folder')) || 0, search: query.get('words') || '', until: Number(query.get('until')) || 0, since: Number(query.get('since')) || 0 });
    return { items: found.slice(from, from + PAGE).map(story => item(state, story)), total: found.length, until: Number(query.get('until')) || stories.length, now: now() };
  },
  article: (stories, state, _, id) => {
    const story = one(stories, id, noArticle);
    if (!state.sources.some(source => source.id === story.feed)) throw noArticle();
    return { ...item(state, story), author: story.author, link: '', content: story.content, whole: true, want_whole: false, pictures: true, files: [] };
  },
};

/** @type {Record<string, (stories: Story[], state: State, data: any) => any>} */
const DONE = {
  mark: (stories, state, { ids, read }) => {
    for (const id of ids) { if (read === false) delete state.read[id]; else if (stories.some(story => story.id === id)) state.read[id] ||= now(); }
    return {};
  },
  'mark/all': (stories, state, { feed, folder, until }) => {
    const found = choose(stories, state, { only: 'unread', feed, folder, until });
    const moment = now();
    for (const { id } of found) state.read[id] = moment;
    return { text: many(found.length, 'One article is marked as read.', '{n} articles are marked as read.'), changed: found.length, undo: String(moment) };
  },
  'mark/undo': (_, state, { undo }) => { for (const [id, moment] of Object.entries(state.read)) if (moment === Number(undo)) delete state.read[id]; return {}; },
  star: (stories, state, { id, on }) => { one(stories, id, noArticle); if (on) state.starred[id] = now(); else delete state.starred[id]; return {}; },
  'feed/change': (_, state, data) => { const feed = one(state.sources, data.id, noFeed); Object.assign(feed, { title: line(data.title, 60) || feed.title, folder: folderOf(state, data) }); return {}; },
  'feed/remove': (_, state, { id }) => { one(state.sources, id, noFeed); state.sources = state.sources.filter(feed => feed.id !== id); return {}; },
  'folder/change': (_, state, data) => { one(state.folders, data.id, noFolder).name = line(data.name, 60, t('Enter a name for the folder.')); return {}; },
  'folder/remove': (_, state, { id }) => { one(state.folders, id, noFolder); state.folders = state.folders.filter(folder => folder.id !== id); for (const feed of state.sources) if (feed.folder === id) feed.folder = null; return {}; },
  card: async (stories, state, data) => {
    const [front, back] = [words(data.front, 5000), words(data.back, 5000)];
    if (!front || !back) throw problem(t('Fill in both sides of the card.'));
    one(stories, data.id, noArticle);
    const none = new URLSearchParams();
    const { decks } = await cards('overview', none, undefined);
    const deck = decks.find((/** @type {any} */ known) => known.name === t('From articles'))?.id || cards('deck', none, { name: t('From articles') }).id;
    cards('add', none, { kind: 1, deck, fields: [front, back], tags: [] });
    return { text: t('The card is there.') };
  },
};
const AWAY = ['look', 'follow', 'import', 'refresh', 'whole'];

/** @type {import('./api.js').Tool} */
export function feeds(path, query, data) {
  const [name, id = ''] = path.split('/');
  if (AWAY.includes(path)) throw new VeilError(t('The demo only has these feeds. Veil on your computer follows every website with a feed.'), 'demo');
  if (data ? !Object.hasOwn(DONE, path) : !Object.hasOwn(SHOWN, name)) throw notHere();
  return open().then(async ({ stories, kept }) => {
    const state = structuredClone(kept.read());
    if (!data) return SHOWN[name](stories, state, query, id);
    const answer = await DONE[path](stories, state, data);
    kept.write(state);
    return answer;
  });
}

/** @param {(...texts: string[]) => boolean} fits */
export async function findArticles(fits) {
  const { stories, kept } = await open();
  const state = kept.read();
  return [...state.sources.filter(feed => fits(feed.title)).map(feed => ({ title: feed.title, text: t('Feed'), icon: 'rss', path: `feed/${feed.id}` })),
    ...choose(stories, state, {}).filter(story => fits(story.title, story.author, story.words)).map(story => ({ title: story.title, text: one(state.sources, story.feed).title, icon: 'newspaper', path: `article/${story.id}` }))];
}
