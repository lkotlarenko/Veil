/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The project that is open: its newest state, one change after another, and the way back.

import { t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/shell/host.js').Host} Host */
/** @typedef {Record<string, any>} Item */
/** @typedef {{ version: number, tables: Item[], pages: Item[] }} Design */
/**
 * @typedef {{ project: { id: string, name: string, icon: string, version: string, changed: number, revision: number }, design: Design | null, design_problem: string, about: Item,
 *   files: Record<string, string | { size: number }>, locked: string[], flaws: { text: string, page: string, part: string }[], needs: Item,
 *   words: { languages: Record<string, { page: Item, program: Item }>, texts: { part: 'page' | 'program', text: string }[], problem: string } }} Project
 */
/** @typedef {{ id: string, icon: string, name: string, text: string, usual?: string }} Start ``usual`` is a name for the new addon */
/** @typedef {{ projects: Item[], allowed: boolean, languages: string[], starts: Start[], blueprints: Start[], shapes: Record<string, Item>, actions: Record<string, Item>, categories: Record<string, string> }} State */
/** @typedef {{ element: HTMLElement, show?: (path: string) => void, changed?: () => void, hide?: () => void }} View */
/** @typedef {ReturnType<typeof createDesk>} Desk */

const MOST_BACK = 50;
const PAUSE = 450; // Milliseconds without typing, until something is saved.

/**
 * @param {Host} host @param {any} kit what ``host.workshop`` gives @param {State} state
 * @param {{ saved: () => void, state: (text: string, saving: boolean) => void, redraw: () => void, page: (page: string) => void }} tell
 */
export function createDesk(host, kit, state, tell) {
  /** @type {Project | null} */
  let project = null;
  /** What the builder shows. It may be ahead of what is saved. @type {Design} */
  let design = { version: 1, tables: [], pages: [] };
  /** @type {string[]} */
  let back = [];
  /** @type {string[]} */
  let forth = [];
  let last = '';
  let timer = 0;
  let work = Promise.resolve();
  let waiting = 0;

  /** The fields on the page belong to the design that is shown, so an answer only replaces it if the code is newer. @param {Project} next @param {boolean} [fresh] */
  const take = (next, fresh = false) => { project = next; if (fresh && !waiting && !timer && next.design) { design = structuredClone(next.design); last = JSON.stringify(design); } };

  /** Changes go one after another, so that none of them meets an old state. @param {string} path @param {Item} data @returns {Promise<boolean>} */
  function send(path, data) {
    waiting += 1;
    tell.state(t('Saving…'), true);
    const mine = work.then(async () => {
      if (!project) return false;
      try {
        const next = await host.api(path, { id: project.project.id, revision: project.project.revision, ...data });
        waiting -= 1;
        take(next, path === 'file' || path === 'move');
        if (!waiting) { tell.state(t('Saved'), false); tell.saved(); }
        return true;
      } catch (error) {
        waiting -= 1;
        tell.state(t('Not saved'), false);
        if (/** @type {any} */ (error).code === 'changed') { await open(project.project.id); tell.redraw(); }
        host.toast(host.explain(error), { problem: true });
        return false;
      }
    });
    work = mine.then(() => {});
    return mine;
  }

  /** @param {string} id */
  async function open(id) {
    const next = await host.api(`project?id=${encodeURIComponent(id)}`);
    if (id !== project?.project.id) { back = []; forth = []; }
    clearTimeout(timer);
    timer = 0;
    take(next, true);
  }
  const flush = () => { if (!timer) return; clearTimeout(timer); timer = 0; void send('design', { design }); };

  /** Remember a step, and save it soon. A pause between two keys makes them one step. */
  function commit() {
    const now = JSON.stringify(design);
    if (now === last) return;
    if (!timer) { back = [...back.slice(1 - MOST_BACK), last]; forth = []; }
    last = now;
    clearTimeout(timer);
    timer = setTimeout(flush, PAUSE);
    tell.state(t('Saving…'), true);
  }
  /** @param {string[]} from @param {string[]} to */
  const step = (from, to) => {
    const wanted = from.pop();
    if (wanted === undefined) return;
    to.push(last);
    last = wanted;
    design = JSON.parse(wanted);
    clearTimeout(timer);
    timer = 0;
    void send('design', { design });
    tell.redraw();
  };

  return {
    host, kit, state, open, send, commit, flush,
    project: () => /** @type {Project} */ (project),
    design: () => design,
    redraw: () => tell.redraw(),
    /** Show a page in the preview, too. @param {string} page */
    showPage: page => tell.page(page),
    undo: () => step(back, forth), redo: () => step(forth, back),
    canUndo: () => back.length > 0, canRedo: () => forth.length > 0,
    /** Whether everything is saved. */
    done: async () => { flush(); await work; },
    /** The names of all fields on all pages. @returns {string[]} */
    inputs: () => {
      /** @type {Set<string>} */
      const found = new Set();
      const walk = (/** @type {Item[]} */ parts) => { for (const part of parts) { if (part.kind === 'input' && part.name) found.add(part.name); walk(part.parts || []); } };
      for (const page of design.pages) walk(page.parts);
      return [...found];
    },
    /** Let somebody choose a picture, and put it into the project. @returns {Promise<string>} its name below ``ui`` */
    bringPicture: async () => {
      /** @type {any[]} */
      let chosen = [];
      const use = host.button({ label: t('Add'), kind: 'primary', disabled: true, onClick: () => { agreed = true; dialog.close(); } });
      let agreed = false;
      const field = host.fileField({ kinds: ['image'], most: 1, changed: files => { chosen = files; use.disabled = !files.length; } });
      const dialog = host.openDialog({ title: t('Add a picture'), content: [field.element, host.h('div', { class: 'dialog-actions sticky' }, use)] });
      dialog.body.classList.add('fill');
      await field.load();
      await dialog.closed;
      if (!agreed) return '';
      const before = Object.keys(project?.files || {});
      flush();
      if (!await send('bring', { files: chosen.map(file => file.ref) })) return '';
      const found = Object.keys(project?.files || {}).find(path => path.startsWith('ui/') && !before.includes(path)) || `ui/${chosen[0].name}`;
      return found.slice(3);
    },
  };
}
