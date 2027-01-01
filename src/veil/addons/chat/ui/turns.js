/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who speaks when in a conversation: what can happen in each state, and nothing else. It touches no microphone and no page.

/** @typedef {'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking' | 'paused'} State */
/** ``heard``: somebody finished speaking. ``nothing``: it was no word. ``words``: they are written down. ``sound``: the first sentence is
 * heard. ``said``: the whole answer was said, or has no words. ``interrupt``: somebody wants to speak now. ``hold``: wait for me.
 * @typedef {'start' | 'heard' | 'nothing' | 'words' | 'sound' | 'said' | 'interrupt' | 'hold' | 'go' | 'end'} Happening */

/** @type {Record<State, Partial<Record<Happening, State>>>} */
const TURNS = {
  idle: { start: 'listening' },
  listening: { heard: 'transcribing', hold: 'paused' },
  transcribing: { words: 'thinking', nothing: 'listening', interrupt: 'listening', hold: 'paused' },
  thinking: { sound: 'speaking', said: 'listening', interrupt: 'listening', hold: 'paused' },
  speaking: { said: 'listening', interrupt: 'listening', hold: 'paused' },
  paused: { go: 'listening' },
};

/** @param {State} state @param {Happening} what @returns {State} the same one if that means nothing now */
export const nextTurn = (state, what) => (what === 'end' ? 'idle' : TURNS[state][what] || state);

/** Somebody who talks, and what has to begin or end with each turn. ``changed`` is called after every change. @param {(now: State, before: State) => void} changed */
export function createTurns(changed) {
  /** @type {State} */
  let state = 'idle';
  return {
    get state() { return state; },
    /** @param {Happening} what @returns {boolean} whether that changed something */
    tell: what => {
      const before = state;
      state = nextTurn(state, what);
      if (state !== before) changed(state, before);
      return state !== before;
    },
  };
}
