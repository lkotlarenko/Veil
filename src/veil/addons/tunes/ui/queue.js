/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What plays now, and what comes after it. Nothing here knows how sound is made.

/** So many songs fit into the queue. */
export const MOST = 1000;

/**
 * A song is ``s`` with its number, an episode of a podcast is ``e`` with its number. ``uid`` tells two of the same song apart.
 * @typedef {{ key: string, uid: number }} Entry
 * @typedef {'off' | 'all' | 'one'} Repeat
 */

/** @template T @param {T[]} list @returns {T[]} */
export function mixed(list) {
  const next = [...list];
  for (let at = next.length - 1; at > 0; at -= 1) {
    const other = Math.floor(Math.random() * (at + 1));
    [next[at], next[other]] = [next[other], next[at]];
  }
  return next;
}

export function createQueue() {
  let uid = 0;
  /** @type {Entry[]} */
  let entries = [];
  /** The order before it was mixed. @type {Entry[]} */
  let plain = [];
  let index = -1;
  let shuffle = false;
  /** @type {Repeat} */
  let repeat = 'off';
  const make = (/** @type {string} */ key) => ({ key, uid: uid += 1 });
  const now = () => entries[index];

  const queue = {
    entries: () => entries, index: () => index, now, shuffle: () => shuffle, repeat: () => repeat,
    /** Start with these. @param {string[]} keys @param {number} start @param {boolean} [mix] */
    set: (keys, start, mix = shuffle) => {
      // Around the chosen song, if there are too many.
      const first = keys.length > MOST ? Math.max(0, Math.min(start, keys.length - MOST)) : 0;
      const chosen = keys.length > MOST && mix ? [keys[start], ...mixed(keys.filter((_, at) => at !== start)).slice(0, MOST - 1)] : keys.slice(first, first + MOST);
      plain = chosen.map(make);
      const at = keys.length > MOST && mix ? 0 : start - first;
      shuffle = mix;
      entries = mix ? [plain[at], ...mixed(plain.filter((_, other) => other !== at))] : plain;
      index = mix ? 0 : at;
    },
    /** @param {string[]} keys @param {boolean} next right after the present one, or at the end @returns {number} how many still fitted */
    add: (keys, next) => {
      const fresh = keys.slice(0, Math.max(0, MOST - entries.length)).map(make);
      const present = now();
      entries = next ? [...entries.slice(0, index + 1), ...fresh, ...entries.slice(index + 1)] : [...entries, ...fresh];
      const place = next && present ? plain.indexOf(present) + 1 : plain.length;
      plain = [...plain.slice(0, place), ...fresh, ...plain.slice(place)];
      if (index < 0 && entries.length) index = 0;
      return fresh.length;
    },
    /** Replace everything that comes later. @param {Entry[]} later */
    later: later => {
      entries = [...entries.slice(0, index + 1), ...later];
      const left = new Set(entries);
      plain = shuffle ? plain.filter(entry => left.has(entry)) : entries;
    },
    clear: () => { entries = plain = []; index = -1; },
    /** @param {number} to */
    go: to => { index = Math.max(0, Math.min(entries.length - 1, to)); },
    /** @param {boolean} on */
    setShuffle: on => {
      if (on === shuffle) return;
      const present = now();
      shuffle = on;
      if (!present) return;
      entries = on ? [present, ...mixed(plain.filter(entry => entry !== present))] : plain;
      index = entries.indexOf(present);
    },
    /** @param {Repeat} to */
    setRepeat: to => { repeat = to; },
    /** What follows, or -1. @param {boolean} byItself nobody pressed a button, the song is over */
    following: byItself => {
      if (byItself && repeat === 'one') return index;
      if (index + 1 < entries.length) return index + 1;
      return repeat !== 'off' && entries.length ? 0 : -1;
    },
    /** For the memory of this browser. */
    save: () => ({ keys: entries.map(entry => entry.key), index, shuffle, repeat }),
    /** @param {any} saved */
    restore: saved => {
      const keys = Array.isArray(saved?.keys) ? saved.keys.filter((/** @type {unknown} */ key) => typeof key === 'string' && /^[se]\d{1,15}$/.test(key)).slice(0, MOST) : [];
      entries = plain = keys.map(make);
      index = keys.length ? Math.max(0, Math.min(keys.length - 1, Number(saved.index) || 0)) : -1;
      shuffle = saved?.shuffle === true;
      repeat = ['all', 'one'].includes(saved?.repeat) ? saved.repeat : 'off';
    },
    /** Something is not there any more. @param {(entry: Entry) => boolean} stays */
    keep: stays => {
      const present = now();
      entries = entries.filter(entry => entry === present || stays(entry));
      plain = plain.filter(entry => entry === present || stays(entry));
      index = present ? entries.indexOf(present) : -1;
    },
  };
  return queue;
}
/** @typedef {ReturnType<typeof createQueue>} Queue */
