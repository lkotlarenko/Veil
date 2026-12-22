/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A list that Veil sends piece by piece.

import { explain } from './dom.js';

const PAUSE = 400;

/**
 * @typedef {{ items: any[], cursor: string, reset: boolean, more: boolean, loading?: boolean, error?: string | null, exhausted?: boolean, hidden?: number, estimated_total?: number | null }} Reply
 * @typedef {{ loading: boolean, error: string, exhausted: boolean, hidden: number, total: number }} FeedState
 */

/**
 * ``load`` asks for everything after a cursor. ``changed`` is called after each
 * answer and learns whether the list started again.
 * @param {{ load: (cursor: string, position: number) => Promise<Reply>, changed: (reset: boolean) => void }} options
 */
export function createFeed({ load, changed }) {
  /** @type {any[]} */
  let items = [];
  /** @type {FeedState} */
  const state = { loading: false, error: '', exhausted: false, hidden: 0, total: 0 };
  let cursor = '';
  let wanted = -1;
  let run = 0;
  let pulling = false;
  let timer = 0;
  let starting = false;
  let outdated = false; // The filter changed while the first answer was under way.

  /** @param {Reply} reply */
  const take = reply => {
    if (reply.reset) items = [];
    items.push(...reply.items);
    cursor = reply.cursor;
    Object.assign(state, { loading: !!reply.loading, error: reply.error || '', exhausted: !!reply.exhausted, hidden: reply.hidden || 0, total: Math.max(reply.estimated_total || 0, items.length) });
    changed(reply.reset);
  };
  const needsMore = () => !state.exhausted && !state.error && wanted >= items.length - 1;

  const pull = async () => {
    if (pulling) return;
    pulling = true;
    const mine = run;
    try {
      let reply;
      do {
        reply = await load(cursor, Math.min(wanted, items.length - 1));
        if (mine !== run) return;
        take(reply);
      } while (reply.more);
      clearTimeout(timer);
      if (state.loading || needsMore()) timer = setTimeout(pull, PAUSE);
    } catch (error) {
      if (mine !== run) return;
      Object.assign(state, { loading: false, error: explain(error) });
      changed(false);
    } finally { if (mine === run) pulling = false; }
  };

  return {
    state,
    items: () => items,
    /** Start again with the answer to a new search. @param {Promise<Reply>} first */
    start: async first => {
      run += 1;
      const mine = run;
      pulling = starting = true;
      outdated = false;
      clearTimeout(timer);
      items = [];
      wanted = -1;
      Object.assign(state, { loading: true, error: '', exhausted: false, hidden: 0, total: 0 });
      changed(true);
      try {
        let reply = await first;
        while (mine === run && outdated) {
          outdated = false;
          reply = await load('', -1);
        }
        if (mine !== run) return;
        take({ ...reply, reset: true });
      } catch (error) {
        if (mine !== run) return;
        Object.assign(state, { loading: false, exhausted: true, error: explain(error) });
        changed(true);
        return;
      } finally { if (mine === run) pulling = starting = false; }
      if (state.loading || (state.hidden && needsMore())) timer = setTimeout(pull, PAUSE);
    },
    /** Say that the item at this position will be shown soon. @param {number} position */
    need: position => {
      wanted = Math.max(wanted, position);
      if (needsMore()) void pull();
    },
    retry: () => { state.error = ''; void pull(); },
    /** Take over an answer to a changed filter. @param {Reply} reply */
    replace: reply => {
      if (starting) { outdated = true; return; }
      run += 1; // Answers that are still under way belong to the old filter.
      pulling = false;
      clearTimeout(timer);
      take({ ...reply, reset: true });
      if (state.loading || (!items.length && needsMore())) void pull();
    },
    cursor: () => cursor,
    stop: () => { run += 1; pulling = starting = false; clearTimeout(timer); },
  };
}
/** @typedef {ReturnType<typeof createFeed>} Feed */
