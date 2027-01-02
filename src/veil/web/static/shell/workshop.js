/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// For a page that lets people make addons: try one in the real frame, show what it may do, and install it like any file.
// The page itself cannot do more than ask. What a person has to confirm is a dialog of Veil.

import { jobCard } from '../components/job-card.js';
import { api, upload, VeilError } from '../kit/api.js';
import { openDialog } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { noteJob } from '../kit/events.js';
import { t } from '../kit/i18n.js';
import { ICONS } from '../kit/icons.js';
import { iconList } from '../studio/icon-list.js';
import { guestPage } from './guest.js';
import { confirmInstall, factsOf } from './stranger.js';

/** @typedef {import('./host.js').AddonInfo} AddonInfo */
/** @typedef {import('./stranger.js').Offer & { trust: string }} Draft */
/** @typedef {{ theme?: 'light' | 'dark', kind?: import('../input/actions.js').InputKind, path?: string, moved?: (path: string) => void, heard?: (event: Heard) => void, ask?: <T>(work: () => Promise<T>) => Promise<T> }} Trial */
/** @typedef {{ ask: string, given: any, problem: string, took: number }} Heard what a page asked for, and how that went */
/** @typedef {{ tables: { name: string, count: number, columns: string[], rows: any[][] }[], values: [string, string][], files: { name: string, size: number }[] }} Kept */

const ROWS = 50; // The newest ones of each table.
const PATIENCE = 5000; // So long a new draft waits for the questions of the one before.

/** @param {any} shell */
export function createWorkshop(shell) {
  /** Questions of a draft that are on their way. @type {Set<Promise<unknown>>} */
  const underway = new Set();
  /** Frames that still load their files. @type {Set<Promise<unknown>>} */
  const opening = new Set();
  let held = false;
  /** @type {Promise<unknown>} */
  let last = Promise.resolve();

  /** @param {Set<Promise<unknown>>} those */
  async function settled(those) {
    if (!those.size) return;
    let timer = 0;
    await Promise.race([Promise.allSettled([...those]), new Promise(resolve => { timer = setTimeout(resolve, PATIENCE); })]);
    clearTimeout(timer);
  }
  /** @template T @param {Set<Promise<unknown>>} those @param {Promise<T>} run @returns {Promise<T>} */
  async function noted(those, run) {
    those.add(run);
    try { return await run; } finally { those.delete(run); }
  }

  /** Ask the server something in the name of a draft, but never while the draft is exchanged. @template T @param {() => Promise<T>} work @returns {Promise<T>} */
  async function askDraft(work) {
    while (held) await last;
    return noted(underway, work());
  }

  /**
   * Exchange or end a draft. The server ends the old one first, so its page has to be open and its questions answered before. New ones wait.
   * @template T @param {() => Promise<T>} work @returns {Promise<T>}
   */
  function change(work) {
    const mine = last.then(async () => {
      await settled(opening);
      held = true;
      await settled(underway);
      return work();
    }).finally(() => { held = false; });
    last = mine.catch(() => {});
    return mine;
  }

  return {
    change,
    icons: Object.keys(ICONS),
    iconList,
    /** What people read about an addon before they install it, with the risk of each permission. @param {Draft} draft */
    facts: draft => factsOf(draft),

    /** Ask whether a draft may do what it wants to do. It could come from somebody else. @param {Draft} draft @returns {Promise<string>} what the server wants to hear, or an empty text */
    agree: async draft => {
      let agreed = '';
      const dialog = openDialog({ title: t`Try “${draft.name}”?`, className: 'large', content: [
        h('p', {}, t('While you try it, it can really do these things. Only go on if you know where its files come from.')), ...factsOf(draft),
        h('div', { class: 'dialog-actions sticky' }, button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }), button({ label: t('Try it'), kind: 'primary', onClick: () => { agreed = draft.trust; dialog.close(); } }))] });
      dialog.body.classList.add('fill');
      await dialog.closed;
      return agreed;
    },

    /**
     * Show a draft in the same locked frame as an installed addon.
     * @param {HTMLElement} root @param {AddonInfo} addon @param {Trial} trial
     */
    preview: (root, addon, trial) => {
      const page = guestPage(addon, root, { ...shell, switchTab: () => {}, back: () => {}, search: () => {} }, { ...trial, ask: askDraft });
      let over = () => {};
      /** @type {Promise<void>} */
      const ended = new Promise(resolve => { over = resolve; });
      return { show: (/** @type {string} */ path) => noted(opening, Promise.race([page.show(path), ended])), end: () => { over(); page.end(); } };
    },

    /**
     * What a draft has saved so far, for the person who makes it. It asks in the name of the draft, so it sees the same as the draft and nothing else, and it only reads.
     * @param {AddonInfo} addon @param {{ database?: boolean, storage?: boolean, library?: boolean }} rights @returns {Promise<Kept>}
     */
    kept: async (addon, rights) => {
      const ask = async (/** @type {string} */ service, /** @type {Record<string, unknown>} */ given = {}) => (await askDraft(() => api(`/api/addons/${addon.id}/ask`, { service, given }))).answer;
      const quoted = (/** @type {string} */ name) => `"${name.replaceAll('"', '""')}"`;
      /** @type {Kept} */
      const found = { tables: [], values: [], files: [] };
      if (rights.database) {
        const [{ rows: names }] = await ask('db.run', { statements: [["SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%' ORDER BY name LIMIT 30", []]] });
        const statements = names.flatMap((/** @type {{ name: string }} */ { name }) => [[`SELECT COUNT(*) AS many FROM ${quoted(name)}`, []], [`PRAGMA table_info(${quoted(name)})`, []], [`SELECT * FROM ${quoted(name)} ORDER BY rowid DESC LIMIT ${ROWS}`, []]]);
        const answers = statements.length ? await ask('db.run', { statements }) : [];
        found.tables = names.map((/** @type {{ name: string }} */ { name }, /** @type {number} */ at) => {
          const columns = answers[at * 3 + 1].rows.map((/** @type {{ name: string }} */ row) => row.name);
          return { name, count: answers[at * 3].rows[0].many, columns, rows: answers[at * 3 + 2].rows.map((/** @type {Record<string, unknown>} */ row) => columns.map((/** @type {string} */ column) => row[column])) };
        });
      }
      if (rights.storage) found.values = Object.entries(await ask('store.all')).slice(0, ROWS).map(([name, value]) => [name, JSON.stringify(value)]);
      if (rights.library) found.files = (await ask('library.list', { limit: ROWS })).files;
      return found;
    },

    /** Install a finished package. The same question as for every file comes first. @param {string} name @param {BlobPart} content @returns {Promise<boolean>} */
    install: async (name, content) => {
      if (!shell.list().person.owner) throw new VeilError(t('Only the owner of this Veil can install addons by other people.'), '');
      const { ref } = (await upload('/api/files/upload', new File([content], name), () => {}, new AbortController().signal)).file;
      const { addon } = await api('/api/community/file', { ref });
      if (!await confirmInstall(addon)) { void api('/api/files/remove', { ref }).catch(() => {}); return false; }
      const { job } = await api('/api/community/file/install', { ref, sha256: addon.sha256 });
      noteJob(job);
      let installed = false;
      const actions = h('div', { class: 'dialog-actions' }, button({ label: t('Close'), onClick: () => dialog.close() }));
      const card = jobCard(job, done => {
        installed = done.state === 'succeeded';
        // The new tool has to be known before somebody goes there.
        if (installed) void shell.reload().catch(() => {}).then(() => { actions.append(h('a', { class: 'button primary', href: `#/${addon.id}`, on: { click: () => dialog.close() } }, icon('arrow-right'), t('Open'))); });
        return [];
      });
      const dialog = openDialog({ title: t`Installing “${addon.name}”`, content: [card.element, actions] });
      await dialog.closed;
      card.stop();
      return installed;
    },
  };
}
