/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Saves what changes, a moment after the last change. Another device may have changed the same thing: then somebody decides.

import { t } from '../../kit/i18n.js';

const PAUSE = 900;
const AGAIN = 6000;

/**
 * ``send`` saves everything that is new and returns whether there was something. ``conflict`` runs when another device was
 * faster, ``gone`` when the thing was deleted there. Both return whether saving goes on.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ dirty: () => boolean, send: () => Promise<void>, conflict: () => Promise<boolean>, gone: () => Promise<boolean> }} options
 */
export function createSaver(host, { dirty, send, conflict, gone }) {
  const status = host.h('p', { class: 'soft small docs-saved', role: 'status' });
  /** @type {number | undefined} */
  let timer;
  /** @type {Promise<boolean> | null} */
  let running = null;
  let active = false;

  /** @returns {Promise<boolean>} whether everything is saved */
  const flush = async () => {
    clearTimeout(timer);
    while (running) await running;
    if (!active || !dirty()) return true;
    running = once();
    const done = await running;
    running = null;
    return done ? flush() : false;
  };
  const once = async () => {
    try {
      await send();
      host.fill(status, t('Saved'));
      return true;
    } catch (error) {
      const { code } = /** @type {{ code?: string }} */ (error);
      if (code === 'changed') return conflict();
      if (code === 'gone') return gone();
      host.fill(status, t`Not saved: ${host.explain(error)}`);
      if (active) timer = setTimeout(() => { void flush(); }, AGAIN);
      return false;
    }
  };
  addEventListener('beforeunload', event => { if (active && dirty()) event.preventDefault(); }, { signal: host.signal });
  return {
    status, flush,
    changed: () => {
      if (!active) return;
      host.fill(status, t('Not saved yet'));
      clearTimeout(timer);
      timer = setTimeout(() => { void flush(); }, PAUSE);
    },
    /** @param {boolean} on */
    use: on => { active = on; clearTimeout(timer); if (on) host.fill(status); },
    busy: () => !!running,
  };
}
