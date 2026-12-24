/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Where the events of a day stand next to each other. This only counts and draws nothing.

const DAY = 1440;
/** An hour is as high as 1.25 places to touch. So nothing may be lower than 48 minutes, or a finger could not hit it. */
export const LEAST = 48;

/** @typedef {{ from: number, to: number }} Span in minutes since midnight */
/** @template T @typedef {{ from: number, to: number, column: number, columns: number, items: T[] }} Block several items in one block mean that there was no room for them */

/**
 * @template T
 * @param {{ item: T, from: number, to: number }[]} given @param {number} most how many fit next to each other
 * @returns {Block<T>[]}
 */
export function arrange(given, most) {
  const spans = given.map(({ item, from, to }) => { const start = Math.min(Math.max(0, from), DAY - LEAST); return { item, from: start, to: Math.min(DAY, Math.max(to, start + LEAST)) }; })
    .sort((one, other) => one.from - other.from || other.to - one.to);
  /** @type {Block<T>[]} */
  const blocks = [];
  /** @type {{ item: T, from: number, to: number, column: number }[]} */
  let group = [];
  let end = -1;
  const finish = () => {
    if (!group.length) return;
    const used = Math.max(...group.map(({ column }) => column)) + 1;
    const columns = Math.min(used, Math.max(1, most));
    const last = columns - 1;
    const crowd = used > columns ? group.filter(({ column }) => column >= last) : [];
    for (const { item, from, to, column } of group) if (!crowd.length || column < last) blocks.push({ from, to, column, columns, items: [item] });
    // What has no room becomes one block for each time without a gap.
    /** @type {Block<T> | null} */
    let open = null;
    for (const { item, from, to } of crowd) {
      if (open && from < open.to) { open.to = Math.max(open.to, to); open.items.push(item); } else { open = { from, to, column: last, columns, items: [item] }; blocks.push(open); }
    }
    group = [];
  };
  for (const span of spans) {
    if (span.from >= end) { finish(); end = -1; }
    let column = 0;
    while (group.some(other => other.column === column && other.to > span.from)) column += 1;
    group.push({ ...span, column });
    end = Math.max(end, span.to);
  }
  finish();
  return blocks;
}

/**
 * The hours that a page shows: the usual day, and more if something is earlier or later. Of what goes on over night, the last or the first hour is enough.
 * @param {(Span & { before?: boolean, after?: boolean })[]} spans @returns {[number, number]}
 */
export function hoursOf(spans) {
  const first = Math.min(8, ...spans.map(({ from, to, before }) => Math.floor((before ? Math.max(0, to - 60) : from) / 60)));
  const last = Math.max(19, ...spans.map(({ from, to, after }) => Math.ceil((after ? Math.min(1440, from + 60) : to) / 60)));
  return [first, Math.min(24, last)];
}
