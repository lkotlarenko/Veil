/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Answers what the pages of Veil ask for. In the desktop app, the program does this.

import { VeilError } from '../kit/api.js';
import { chosenLanguage, LANGUAGE, t } from '../kit/i18n.js';
import { isTheme } from '../kit/theme.js';
import { bookFile, books, findBooks } from './books.js';
import { calendar, findEvents } from './calendar.js';
import { cards } from './cards.js';
import { docs, docsFile, findDocs } from './docs.js';
import { feeds, findArticles } from './feeds.js';
import { finances, findMoney } from './finances.js';
import { glances } from './glances.js';
import { findHealth, health } from './health.js';
import { kana } from './kana.js';
import { math } from './math.js';
import { findMedicines, meds } from './meds.js';
import { keepNotes, notes } from './notes.js';
import { scan } from './scan.js';
import { count, counts, forget, habits, opened, room, tool, use } from './statistics.js';
import { keep, notHere } from './store.js';
import LANGUAGES from './languages.js';
import { text } from './text.js';

/** @typedef {(path: string, query: URLSearchParams, data: any) => any} Tool */

/** @type {Record<string, Tool>} */
const TOOLS = { books, calendar, cards, docs, feeds, finances, health, kana, math, meds, notes, scan, text };
/** @type {Promise<any> | null} */
let list = null;
const themes = keep('themes', () => /** @type {{ id: string, theme: any }[]} */ ([]));

const bar = keep('bar', () => ({ mode: 'fixed', order: /** @type {string[]} */ ([]), hidden: /** @type {string[]} */ ([]), pinned: /** @type {string[]} */ ([]), used: /** @type {Record<string, number>} */ ({}) }));

/** What somebody changed about the homepage. */
const home = keep('home', () => /** @type {Record<string, any>} */ ({}));

const described = () => (list ??= fetch(`demo/addons.${LANGUAGE}.json`).then(reply => reply.json()));

/** The navigation bar. The program also lets old use fade. */
async function barNow() {
  const usual = (await described()).bar.order;
  const { mode, order, hidden, pinned, used } = bar.read();
  const all = [...order.filter(id => usual.includes(id)), ...usual.filter((/** @type {string} */ id) => !order.includes(id))];
  const rest = all.filter(id => !pinned.includes(id));
  return { bar: { mode, hidden, pinned, order: mode === 'smart' ? [...pinned, ...rest.sort((a, b) => (used[b] || 0) - (used[a] || 0))] : all } };
}

/** The homepage. */
async function homeNow() {
  const usual = (await described()).home;
  const now = { ...usual, ...home.read() };
  return { home: { ...now, order: [...now.order.filter((/** @type {string} */ id) => usual.order.includes(id)), ...usual.order.filter((/** @type {string} */ id) => !now.order.includes(id))] } };
}

/** Like the search of the real Veil, but in this browser. @param {string} text */
async function search(text) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
  if (!words.length) return { groups: [], complete: true };
  const query = new URLSearchParams({ search: words.join(' ') });
  const fits = (/** @type {string[]} */ ...texts) => { const all = texts.join('\n').toLowerCase(); return words.every(word => all.includes(word)); };
  const [noted, shared, decks, found, signs] = await Promise.all([notes('list', query, undefined), notes('clips', query, undefined), cards('overview', query, undefined), cards('find', query, undefined), kana('content', query, undefined)]);
  const inside = {
    calendar: findEvents(fits), meds: findMedicines(fits), health: findHealth(fits), finances: await findMoney(fits), books: await findBooks(fits), docs: findDocs(words.join(' ')), feeds: await findArticles(fits),
    notes: [...noted.notes.map((/** @type {any} */ note) => ({ title: note.title || note.excerpt, text: note.title ? note.excerpt : '', path: `note/${note.id}` })),
      ...shared.clips.filter((/** @type {any} */ clip) => clip.text && fits(clip.text)).map((/** @type {any} */ clip) => ({ title: clip.text.slice(0, 120), text: t('On all your devices'), icon: 'clipboard', path: `clip/${clip.id}` }))],
    cards: [...decks.decks.filter((/** @type {any} */ deck) => fits(deck.name)).map((/** @type {any} */ deck) => ({ title: deck.name, text: t('Deck'), icon: 'layers', path: `browse/${deck.id}` })),
      ...found.items.map((/** @type {any} */ card) => ({ title: card.title, text: card.deck, icon: 'square', path: `edit/${card.note}` }))],
    kana: [...signs.kana.filter((/** @type {any} */ item) => item.sign === text.trim() || item.answers.includes(words[0])).map((/** @type {any} */ item) => ({ title: `${item.sign} · ${item.romaji}`, text: '', path: `chart/${item.id}` })),
      ...signs.words.filter((/** @type {any} */ word) => fits(word.kana, word.romaji, word.meaning)).map((/** @type {any} */ word) => ({ title: `${word.kana} · ${word.romaji}`, text: word.meaning, path: `words/${word.romaji}` }))],
  };
  const { addons } = await described();
  return { complete: true, groups: Object.entries(inside).filter(([, items]) => items.length).map(([id, items]) => {
    const { name, icon } = addons.find((/** @type {any} */ addon) => addon.id === id);
    return { addon: id, name, icon, items: items.slice(0, 6).map(item => ({ icon, ...item })) };
  }) };
}

/** In the demo, there is only one person. */
const OWNER = { id: 'owner', name: t('Owner'), colour: 'teal', owner: true };
const ownThemes = () => ({ themes: themes.read(), format: 'veil-theme', format_version: 1 });

/** @param {any} theme @param {string} [id] */
function saveTheme(theme, id) {
  if (!isTheme(theme)) throw new VeilError(t('This is not a theme of Veil, or it is damaged.'), '');
  const known = themes.read();
  if (id) themes.write(known.map(item => (item.id === id ? { id, theme } : item)));
  else {
    id = crypto.randomUUID();
    themes.write([...known, { id, theme }]);
  }
  return { id, ...ownThemes() };
}

/** Programs that only a computer can run. @param {string} id @param {string} name @param {string} purpose @param {string} licence @param {string} homepage @param {string} unavailable */
const elsewhere = (id, name, purpose, licence, homepage, unavailable) => ({ id, name, purpose, licence, homepage, unavailable, state: 'missing', version: '', newest: '', size: 0, offered: false, from: [],
  from_system: false, outdated: false, can_look: false, previous: '', job: '', needed_by: [], part_of: '', parts_name: '', one_part: false, suits: [] });
const PROGRAMS = [elsewhere('ffmpeg', 'FFmpeg', t('Reads and writes sound and videos, on your computer.'), 'GPL-3.0-or-later', 'https://ffmpeg.org', t('This demo cannot keep sound. Veil on your computer can.')),
  elsewhere('tesseract', 'Tesseract', t('Reads the text in pictures, on your computer.'), 'Apache-2.0', 'https://github.com/tesseract-ocr/tesseract', t('This demo cannot read text. Veil on your computer can.')),
  elsewhere('whisper', 'whisper.cpp', t('Writes down what is said in recordings and videos, on this computer.'), 'MIT', 'https://github.com/ggml-org/whisper.cpp', t('This demo cannot write down speech. Veil on your computer can.')),
  elsewhere('speech', 'sherpa-onnx', t('Reads texts aloud with natural voices, on this computer.'), 'Apache-2.0', 'https://github.com/k2-fsa/sherpa-onnx', t('This demo only has the voices of your browser. Veil on your computer has more.'))];

/** Voices and microphones belong to the browser here. */
const voice = keep('voice', () => ({ voice: '', speed: 100 }));
const SPOKEN = ['en', 'es', 'pt', 'fr', 'de', 'it', 'ja'];
const namedIn = new Intl.DisplayNames(LANGUAGE, { type: 'language' });

/** @type {Record<string, (data: any, query: URLSearchParams) => any>} */
const SHELL = {
  language: () => ({}),
  session: () => ({ authenticated: true, csrf: '', profile: OWNER, language: chosenLanguage() || 'auto', languages: LANGUAGES }),
  handover: () => ({ items: {} }),
  addons: async () => ({ ...await described(), ...await barNow(), ...await homeNow(), person: OWNER, household: false, language: chosenLanguage() || 'auto', languages: LANGUAGES, counts: counts() }),
  home: data => { home.write({ ...home.read(), ...data }); return homeNow(); },
  'home/reset': () => { home.write({}); return homeNow(); },
  'home/glances': async () => glances(home.read().widgets || [], (await described()).addons),
  navigation: data => { bar.write({ ...bar.read(), ...data, ...(data.mode === 'fixed' && { used: {} }) }); return barNow(); },
  'navigation/opened': ({ addon }) => { opened(addon); const now = bar.read(); bar.write({ ...now, used: { ...now.used, [addon]: (now.used[addon] || 0) + 1 } }); return barNow(); },
  'navigation/forget': () => { bar.write({ ...bar.read(), used: {} }); return barNow(); },
  search: (_, query) => search(query.get('text') || ''),
  statistics: async (_, query) => use((await described()).addons, query.get('range') || ''),
  'statistics/tool': async (_, query) => tool((await described()).addons, query.get('id') || '', query.get('range') || ''),
  'statistics/room': async () => room((await described()).addons),
  'statistics/habits': async () => habits((await described()).addons),
  'statistics/forget': forget,
  'statistics/choice': data => count(data.counts),
  dictation: () => ({ ready: false, seconds: 60, languages: SPOKEN.map(id => ({ id, name: namedIn.of(id) || id, usual: true })) }),
  speech: data => (data ? undefined : { voices: [{ id: 'kokoro', name: 'Kokoro', language: 'en-US', gender: '', pack: 'kokoro', engine: 'kokoro', ready: false }], // One that is not here, so that the page says where more are.
    services: [], slowest: 70, fastest: 160, samples: { [LANGUAGE.split('-')[0]]: t('Hello! This is how I sound when I read something to you.') }, ...voice.read() }),
  'speech/choice': ({ voice: name, speed }) => { voice.write({ voice: name, speed }); return voice.read(); },
  network: () => ({ enabled: false }),
  programs: () => ({ programs: PROGRAMS }),
  update: () => ({ notice: {} }),
  files: () => ({ sources: [], keepers: [] }),
  jobs: () => ({ jobs: [] }),
  themes: data => (data ? saveTheme(data.theme, data.id) : ownThemes()),
  'themes/import': ({ file }) => saveTheme(file?.format === 'veil-theme' && file.theme),
  settings: data => { if (data?.addon !== 'notes') return undefined; keepNotes(data.values.keep); return { values: data.values }; },
  'themes/remove': ({ id }) => { themes.write(themes.read().filter(item => item.id !== id)); return ownThemes(); },
};

/** Some files are a part of this website. @param {string} address */
export function place(address) {
  const [, tool, inside] = /^\/api\/addons\/([a-z]+)\/([^?]+)/.exec(address) || [];
  return (tool === 'books' ? bookFile(inside) : tool === 'docs' ? docsFile(inside) : '') || address;
}

/** @param {string} address @param {Record<string, unknown>} [data] */
export async function answer(address, data) {
  const { pathname, searchParams } = new URL(address, location.origin);
  const path = pathname.replace('/api/', '');
  const [, tool, inside] = /^addons\/([a-z]+)\/(.+)$/.exec(path) || [];
  const found = tool ? TOOLS[tool]?.(inside, searchParams, data) : SHELL[path]?.(data, searchParams);
  if (found === undefined) throw notHere();
  return structuredClone(await found); // Like an answer over the network, it belongs to the page.
}
