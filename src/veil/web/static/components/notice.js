/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tells a voice from the room by how loud it is. It only gets numbers, and touches no microphone.

export const TICK = 50; // Milliseconds between two looks at how loud it is, only while somebody may speak.
export const SURE = 200; // So many milliseconds of a voice are a word.
export const WAIT = 4000; // So long without a voice, somebody should hear that nothing arrives.
const KEPT = 60; // The last three seconds.
const ROOM = 0.0015; // Of 1. What a room is like as long as nobody knows it.
const QUIET = 0.004; // Nothing below this is a voice.
const DEAD = 0.0002; // A microphone that works is never as silent as this.
const ECHO = 0.036;
const GAP = 500;

/**
 * Between words there are always short gaps. So the quiet moments of the last seconds are the room, and somebody who speaks softly is
 * never mistaken for it. A fan that runs all the time is part of the room as soon as it was heard for a while.
 */
export function createNotice() {
  /** @type {number[]} */
  let recent = [];
  let echo = ECHO / 5;
  let spoke = 0;
  let first = 0;
  let latest = 0;
  let loudest = 0;
  let most = 0;
  let began = 0;
  const forget = () => { spoke = 0; loudest = 0; };
  return {
    /** Listen anew. @param {number} now */
    begin: now => { recent = new Array(KEPT).fill(ROOM); echo = ECHO / 5; forget(); most = 0; began = now; },
    /** The next recording of the same silence. */
    forget,
    /** @param {number} level @param {number} now @param {number} [needed] of a voice while Veil speaks itself, which has to be much louder than its echo */
    hear: (level, now, needed = 0) => {
      recent.push(level);
      recent.shift();
      most = Math.max(most, level);
      const room = [...recent].sort((one, other) => one - other)[Math.floor(KEPT / 10)];
      const edge = needed ? Math.max(ECHO, echo * 5) : Math.max(QUIET, room * 2.5);
      if (level > edge) {
        if (!spoke) first = now;
        spoke += TICK;
        latest = now;
        loudest = Math.max(loudest, level);
      } else {
        if (needed) echo = echo * 0.95 + level * 0.05;
        // A door that shuts is no word.
        if (spoke < (needed || SURE) && now - latest > GAP) forget();
      }
      if (!needed && spoke && loudest < edge) forget(); // That was the room.
    },
    get spoke() { return spoke; },
    get first() { return first; },
    get latest() { return latest; },
    /** Why nobody was heard for a while, or nothing. @param {number} now @returns {'' | 'dead' | 'quiet'} */
    trouble: now => (spoke >= SURE || now - began < WAIT ? '' : most < DEAD ? 'dead' : 'quiet'),
  };
}
