/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Docs of the demo: documents, their versions, and PDFs that begin with an empty page, like addons/docs/store.py and papers.py.
// Files of other programs need the program. tests/test_ui_site_docs.py compares both.

import { number, t } from '../kit/i18n.js';
import { shrink } from './pictures.js';
import { keep } from './store.js';
import { line, next, one, problem, unreadable } from './typed.js';

/** @typedef {import('../../../src/veil/addons/docs/ui/model.js').Block} Block */
/** @typedef {{ paper: string, margin: string, face: string, size: number, numbers: boolean }} Look */
/** @typedef {{ id: number, title: string, blocks: Block[], look: Look, folder: string, pinned: boolean, version: number, created: number, changed: number }} Document */
/** @typedef {{ id: number, document: number, name: string, title: string, blocks: Block[], look: Look, created: number }} Version */
/** @typedef {{ id: number, title: string, folder: string, pinned: boolean, version: number, created: number, changed: number, pages: any[], values: Record<string, any> }} Paper */
/** @typedef {{ id: string, w: number, h: number, data: string }} Picture */
/** @typedef {{ last: Record<string, number>, documents: Document[], versions: Version[], papers: Paper[], signatures: { id: number }[], pictures: Picture[] }} State */

const [MAX_DOCUMENTS, MAX_PAPERS, MAX_NAMED, MAX_OWN, MAX_SIGNATURES, MAX_PICTURES, PAGE, EXCERPT] = [200, 50, 50, 12, 20, 12, 60, 180]; // The browser gives a website little room.
const BETWEEN = 20 * 60;
/** @type {Look} */
const USUAL = { paper: 'a4', margin: 'normal', face: 'sans', size: 11, numbers: false };
/** @type {Record<string, any[]>} */
const LOOKS = { paper: ['a4', 'a5', 'letter'], margin: ['narrow', 'normal', 'wide'], face: ['sans', 'serif', 'mono'], size: [9, 10, 11, 12, 14, 16] };
/** @type {Record<string, [number, number]>} */
const PAPERS = { a4: [595.28, 841.89], letter: [612, 792], a5: [419.53, 595.28] };
const now = () => Date.now() / 1000;

// --- Examples ---

/** @returns {State} */
function fresh() {
  const at = now();
  const document = (/** @type {number} */ id, /** @type {string} */ title, /** @type {string} */ folder, /** @type {Block[]} */ blocks) => ({ id, title, blocks, look: USUAL, folder, pinned: id === 1, version: 1, created: at - id * 7200, changed: at - id * 3600 });
  const p = (/** @type {any[]} */ ...r) => ({ t: 'p', r });
  const cell = (/** @type {string} */ text, /** @type {object} */ more = {}) => ({ b: [p(text)], ...more });
  const step = (/** @type {string} */ text, /** @type {object} */ more = {}) => ({ b: [p(text)], ...more });
  return {
    last: { documents: 2, papers: 1 }, versions: [], signatures: [], pictures: [],
    documents: [
      document(1, t('Welcome to Docs'), '', [p(t('This is a document. Click into the text and write.')), { t: 'h', n: 2, r: [t('What you can do here')] },
        { t: 'list', k: 'check', items: [step(t('Read this page'), { on: 1 }), step(t('Make a word bold, or give it a colour')), step(t('Add a list, a table or a picture'))] },
        p({ x: t('Bold'), b: 1 }, ', ', { x: t('italic'), i: 1 }, ', ', { x: t('marked'), m: 'yellow' }, ', ', { x: t('in colour'), c: 'teal' }), { t: 'quote', b: [p(t('On your computer, Docs also opens and writes Word, OpenDocument and PDF files.'))] }]),
      document(2, t('Pancakes for four'), t('Kitchen'), [{ t: 'table', rows: [[cell(t('Ingredient'), { h: 1 }), cell(t('How much'), { h: 1 })], [cell(t('Flour')), cell('250 g')], [cell(t('Milk')), cell('500 ml')], [cell(t('Eggs')), cell('3')]] },
        { t: 'list', k: 'ol', items: [step(t('Mix everything until it is smooth.')), step(t('Let it rest for 20 minutes.')), step(t('Bake thin pancakes in a hot pan.'))] }]),
    ],
    papers: [{ id: 1, title: t('Invitation'), folder: '', pinned: false, version: 1, created: at - 9e4, changed: at - 9e4, values: {}, pages: [{ s: '', at: 0, size: PAPERS.a5, turn: 0, items: [
      { k: 'shape', f: 'rect', x: 36, y: 60, w: 347, h: 150, c: '0c7a70', width: 2, fill: 'd8efec' }, { k: 'text', x: 60, y: 90, w: 300, h: 40, c: '1d2826', text: t('You are invited!'), size: 28, face: 'serif', b: 1 },
      { k: 'text', x: 60, y: 145, w: 300, h: 40, c: '1d2826', text: t('Saturday at seven, in the garden.'), size: 14, face: 'sans' }] }] }],
  };
}
const kept = keep('docs', fresh);

// --- Texts ---

/** Every block, also those inside of others. @param {any[]} blocks @returns {any[]} */
const walk = blocks => blocks.flatMap(block => [block, ...walk([...(block.b || []), ...(block.items || []).flatMap((/** @type {any} */ item) => item.b), ...(block.rows || []).flat().flatMap((/** @type {any} */ cell) => cell.b)])]);
/** @param {any[]} blocks */
const plainText = blocks => walk(blocks).map(block => (block.t === 'pre' ? block.x : (block.r || []).map((/** @type {any} */ run) => (typeof run === 'string' ? run : run.br ? '\n' : run.x || '')).join(''))).filter(text => text.trim()).join('\n');
/** @param {string[]} texts */
const searchable = (...texts) => texts.join('\n').normalize('NFKC').toLowerCase();
/** @param {string} text */
const shorten = text => { const whole = text.split(/\s+/).join(' ').trim(); return whole.length <= EXCERPT ? whole : `${whole.slice(0, EXCERPT - 1).trimEnd()}…`; };
/** @param {Document} document */
const excerpt = ({ blocks }) => shorten(plainText(blocks).slice(0, 1000));

// --- Documents ---

/** @param {State} state @param {unknown} id */
const documentOf = (state, id) => one(state.documents, id, () => problem(t('This document no longer exists.'), 'gone'));
/** @param {State} state @param {any[]} blocks */
const shown = (state, blocks) => { const keys = walk(blocks).filter(block => block.t === 'img').map(block => block.src); return Object.fromEntries(state.pictures.filter(({ id }) => keys.includes(id)).map(({ id, w, h }) => [id, { w, h }])); };
/** @param {State} state @param {Document} document */
const opened = (state, document) => ({ document: { ...document, excerpt: excerpt(document), pictures: shown(state, document.blocks) } });

/** @param {State} state @param {any} data @returns {Document} */
function save(state, data) {
  /** @type {any} */
  const changes = {};
  for (const [name, most] of /** @type {[string, number][]} */ ([['title', 200], ['folder', 60]])) if (name in data) { if (typeof data[name] !== 'string') throw unreadable(); changes[name] = line(data[name], most); }
  if ('blocks' in data) changes.blocks = Array.isArray(data.blocks) ? data.blocks.filter((/** @type {any} */ block) => block.t !== 'img' || state.pictures.some(({ id }) => id === block.src)) : [];
  if (data.look) changes.look = Object.fromEntries(Object.entries(USUAL).map(([name, usual]) => [name, name === 'numbers' ? data.look.numbers === true : LOOKS[name].includes(data.look[name]) ? data.look[name] : usual]));
  if ('pinned' in data) changes.pinned = data.pinned === true;
  const at = now();
  if ((data.id ?? null) === null) {
    if (state.documents.length >= MAX_DOCUMENTS) throw problem(t('Docs holds up to {most} documents. Delete some of them first.', { most: number(MAX_DOCUMENTS) }));
    const document = { id: next(state, 'documents'), title: '', blocks: [], look: USUAL, folder: '', pinned: false, ...changes, version: 1, created: at, changed: at };
    state.documents.push(document);
    return document;
  }
  const old = documentOf(state, data.id);
  if (data.version !== old.version) throw problem(t('This document was changed on another device.'), 'changed');
  const differs = (/** @type {string[]} */ ...names) => names.some(name => name in changes && JSON.stringify(changes[name]) !== JSON.stringify(/** @type {any} */ (old)[name]));
  if (differs('blocks') && old.blocks.length && at - Math.max(old.created, ...versionsOf(state, old.id).map(version => version.created)) >= BETWEEN) {
    keepVersion(state, old, '');
    const away = versionsOf(state, old.id).filter(version => !version.name).slice(MAX_OWN);
    state.versions = state.versions.filter(version => !away.includes(version));
  }
  return Object.assign(old, { changed: differs('title', 'blocks', 'look', 'folder') ? at : old.changed, version: old.version + 1 }, changes);
}

/** @param {State} state @param {number} document */
const versionsOf = (state, document) => state.versions.filter(version => version.document === document).sort((a, b) => b.created - a.created || b.id - a.id);
/** @param {State} state @param {Document} document @param {string} name */
function keepVersion(state, { id, title, blocks, look }, name) { state.versions.push({ id: next(state, 'versions'), document: id, name, title, blocks, look, created: now() }); }
/** @param {State} state @param {unknown} id */
const versions = (state, id) => ({ versions: versionsOf(state, Number(id)).map(({ id: version, name, created, blocks }) => ({ id: version, name, created, size: JSON.stringify(blocks).length })) });
/** @param {State} state @param {unknown} id */
const versionOf = (state, id) => one(state.versions, id, () => problem(t('This version no longer exists.'), 'gone'));

/** @param {State} state @param {string} [search] @param {string} [folder] */
function find(state, search = '', folder = '') {
  const wanted = searchable(search).split(/\s+/).filter(Boolean).slice(0, 10);
  const rows = [
    ...state.documents.map(item => ({ item, type: 'document', text: excerpt(item), said: searchable(item.title, item.folder, plainText(item.blocks)) })),
    ...state.papers.map(item => ({ item, type: 'paper', text: '', said: searchable(item.title, item.folder, item.pages.flatMap(page => page.items).filter(thing => thing.k === 'text').map(thing => thing.text).join(' ')) })),
  ];
  return rows.filter(row => (!folder || row.item.folder === folder) && wanted.every(word => row.said.includes(word)))
    .sort((a, b) => Number(b.item.pinned) - Number(a.item.pinned) || b.item.changed - a.item.changed || (a.type < b.type ? -1 : a.type > b.type ? 1 : b.item.id - a.item.id))
    .map(({ type, text, item: { id, title, folder: place, pinned, changed, version } }) => ({ type, id, title, excerpt: text, folder: place, pinned, changed, version }));
}

// --- PDFs ---

/** @param {State} state @param {unknown} id */
const paperOf = (state, id) => one(state.papers, id, () => problem(t('This PDF is no longer available.'), 'gone'));

/** @param {State} state @param {any} data */
function savePaper(state, data) {
  const old = paperOf(state, data.id);
  if (data.version !== old.version) throw problem(t('This PDF was changed on another device.'), 'changed');
  const before = JSON.stringify([old.title, old.folder, old.pages]);
  if ('title' in data) old.title = line(data.title, 200);
  if ('folder' in data) old.folder = line(data.folder, 60);
  if ('pinned' in data) old.pinned = data.pinned === true;
  if ('pages' in data) {
    if (!Array.isArray(data.pages) || !data.pages.every((/** @type {any} */ page) => [0, 90, 180, 270].includes(page.turn) && !page.s && page.size?.length === 2 && Array.isArray(page.items))) throw unreadable();
    old.pages = data.pages.map((/** @type {any} */ { size, turn, items }) => ({ s: '', at: 0, size, turn, items: items.filter((/** @type {any} */ item) => item.k !== 'image' || state.pictures.some(({ id }) => id === item.src)) }));
  }
  if (JSON.stringify([old.title, old.folder, old.pages]) !== before) old.changed = now();
  old.version += 1;
  return { version: old.version, changed: old.changed, title: old.title };
}

/** @param {State} state */
const signatures = state => ({ signatures: [...state.signatures].reverse() });

/** Pictures that nothing shows any more make room. @param {State} state @param {File} file */
async function receive(state, file) {
  const { id, width: w, height: h, full: data } = await shrink(file, '');
  const used = JSON.stringify([state.documents, state.versions, state.papers]);
  state.pictures = state.pictures.filter(picture => used.includes(picture.id));
  if (state.pictures.length >= MAX_PICTURES) throw problem(t('The demo holds up to {0} pictures.', { 0: MAX_PICTURES }));
  state.pictures.push({ id, w, h, data });
  return { picture: { id, w, h } };
}

// --- Answers ---

/** @type {Record<string, (state: State, query: URLSearchParams) => any>} */
const SHOWN = {
  list: (state, query) => {
    const found = find(state, query.get('search') || '', query.get('folder') || '');
    const start = Math.max(0, Number(query.get('start')) || 0);
    const folders = [...state.documents, ...state.papers].map(item => item.folder).filter(Boolean);
    return { items: found.slice(start, start + PAGE), total: found.length, folders: [...new Set(folders)].sort((a, b) => a.localeCompare(b)).map(name => ({ name, count: folders.filter(folder => folder === name).length })) };
  },
  document: (state, query) => opened(state, documentOf(state, query.get('id'))),
  versions: (state, query) => versions(state, query.get('id')),
  version: (state, query) => { const version = versionOf(state, query.get('id')); return { version: { ...version, pictures: shown(state, version.blocks) } }; },
  paper: (state, query) => ({ paper: { ...paperOf(state, query.get('id')), sources: [] } }),
  signatures: state => signatures(state),
};

/** @type {Record<string, (state: State, data: any) => any>} */
const DONE = {
  save: (state, data) => opened(state, save(state, data)),
  copy: (state, { id }) => { const { title, blocks, look, folder } = documentOf(state, id); return opened(state, save(state, { title: t('Copy of {name}', { name: title || t('Document') }).slice(0, 200), blocks, look, folder })); },
  remove: (state, { documents = [], papers = [] }) => {
    if (!Array.isArray(documents) || !Array.isArray(papers) || !(documents.length + papers.length)) throw problem(t('Choose at least one document.'));
    state.documents = state.documents.filter(({ id }) => !documents.includes(id));
    state.versions = state.versions.filter(({ document }) => !documents.includes(document));
    state.papers = state.papers.filter(({ id }) => !papers.includes(id));
    return {};
  },
  'versions/keep': (state, { id, name }) => {
    const words = line(name, 80, t('Give this version a name first.'));
    const document = documentOf(state, id);
    if (versionsOf(state, document.id).filter(version => version.name).length >= MAX_NAMED) throw problem(t('A document can have up to {most} versions with a name. Delete an old one first.', { most: MAX_NAMED }));
    keepVersion(state, document, words);
    return versions(state, document.id);
  },
  'versions/take': (state, { id, version }) => {
    const old = versionOf(state, id);
    const document = documentOf(state, old.document);
    if (version !== document.version) throw problem(t('This document was changed on another device.'), 'changed');
    if (document.blocks.length) keepVersion(state, document, '');
    return opened(state, save(state, { id: document.id, version, title: old.title, blocks: old.blocks, look: old.look }));
  },
  'versions/remove': (state, { id }) => { const old = versionOf(state, id); state.versions = state.versions.filter(version => version !== old); return versions(state, old.document); },
  'paper/new': (state, { size = 'a4' }) => {
    if (!Object.hasOwn(PAPERS, size)) throw problem(t('Choose a size for the pages.'));
    if (state.papers.length >= MAX_PAPERS) throw problem(t('Docs holds up to {most} PDFs. Delete some of them first.', { most: number(MAX_PAPERS) }));
    const at = now();
    const id = next(state, 'papers');
    state.papers.push({ id, title: '', folder: '', pinned: false, version: 2, created: at, changed: at, values: {}, pages: [{ s: '', at: 0, size: PAPERS[size], turn: 0, items: [] }] });
    return { id };
  },
  'paper/save': savePaper,
  'signatures/keep': (state, { lines, w, h, c, width }) => {
    if (!Array.isArray(lines) || !lines.length) throw unreadable();
    if (state.signatures.length >= MAX_SIGNATURES) throw problem(t('Docs keeps up to {most} signatures. Delete one of them first.', { most: MAX_SIGNATURES }));
    state.signatures.push(/** @type {any} */ ({ id: next(state, 'signatures'), lines, w, h, c, width }));
    return signatures(state);
  },
  'signatures/remove': (state, { id }) => { state.signatures = state.signatures.filter(signature => signature.id !== id); return signatures(state); },
  picture: (state, { file }) => receive(state, file),
};

/** @type {import('./api.js').Tool} */
export function docs(path, query, data) {
  const known = data ? DONE : SHOWN;
  if (!Object.hasOwn(known, path)) return undefined; // Files of other programs need the program.
  const state = structuredClone(kept.read()); // What fails half-way changes nothing.
  if (!data) return SHOWN[path](state, query);
  return Promise.resolve(DONE[path](state, data)).then(answer => { kept.write(state); return answer; });
}

/** Pictures of this browser take the place of those that the program would send. @param {string} path */
export const docsFile = path => { const [, key] = /^picture\/([0-9a-f]{32})$/.exec(path) || []; return key ? kept.read().pictures.find(({ id }) => id === key)?.data || '' : ''; };

/** @param {string} text */
export const findDocs = text => find(kept.read(), text).map(row => ({ title: row.title || row.excerpt || (row.type === 'document' ? t('Document') : 'PDF'), text: (row.title && row.excerpt) || row.folder, icon: row.type === 'document' ? 'file-pen-line' : 'file-stack', path: `${row.type}/${row.id}` }));
