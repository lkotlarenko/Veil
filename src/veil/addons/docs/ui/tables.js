/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Changes to a table: more or fewer rows and columns. Cells can reach over several of them.

import { caret, leavesOf } from './model.js';

/** @typedef {import('./model.js').Block} Block @typedef {import('./model.js').Holder} Cell @typedef {import('./model.js').Marked} Marked @typedef {import('./model.js').State} State */

/** @returns {Cell} */
const blank = () => ({ b: [{ t: 'p', r: [] }] });
/** @param {number} rows @param {number} columns @returns {Block} */
export const newTable = (rows, columns) => ({ t: 'table', rows: Array.from({ length: rows }, (_, row) => Array.from({ length: columns }, () => ({ ...blank(), ...(row === 0 && { h: 1 }) }))) });

/** Where each cell begins. @param {Cell[][]} rows @returns {{ cell: Cell, row: number, column: number }[]} */
export function placesOf(rows) {
  /** @type {boolean[][]} */
  const taken = rows.map(() => []);
  return rows.flatMap((cells, row) => {
    let column = 0;
    return cells.map(cell => {
      while (taken[row][column]) column += 1;
      const place = { cell, row, column };
      for (let down = row; down < Math.min(rows.length, row + (cell.rs || 1)); down += 1) for (let right = 0; right < (cell.cs || 1); right += 1) taken[down][column + right] = true;
      column += cell.cs || 1;
      return place;
    });
  });
}

/** The table around the cursor, and where the cursor is in it. @param {Block[]} blocks @param {Marked} marked */
export function tableAt(blocks, marked) {
  const step = leavesOf(blocks)[marked.a.leaf]?.way.findLast(one => one.block.t === 'table');
  if (!step?.block.rows) return null;
  const place = placesOf(step.block.rows).find(({ cell }) => cell === step.holder);
  return place ? { table: step.block, ...place } : null;
}

/** @param {Cell} cell @param {'cs' | 'rs'} name @param {number} by */
const stretch = (cell, name, by) => { const now = (cell[name] || 1) + by; if (now > 1) cell[name] = now; else delete cell[name]; };

/**
 * ``above``, ``below``, ``left`` and ``right`` add, ``row``, ``column`` and ``table`` delete, ``head`` marks the first row.
 * @param {Block[]} blocks @param {Marked} marked @param {string} what @returns {State}
 */
export function changeTable(blocks, marked, what) {
  const top = leavesOf(blocks)[marked.a.leaf].top;
  const next = [...blocks];
  next[top] = structuredClone(next[top]);
  const found = tableAt(next, marked);
  if (!found) return { blocks, marked };
  const { table, cell, row, column } = found;
  const rows = /** @type {Cell[][]} */ (table.rows);
  const places = placesOf(rows);
  const wide = Math.max(...places.map(place => place.column + (place.cell.cs || 1)));
  /** Put a cell into a row, at the right place among the others. @param {number} at @param {number} where @param {Cell} added */
  const put = (at, where, added) => { const now = places.filter(place => place.row === at && place.column < where && rows[at].includes(place.cell)).length; rows[at].splice(now, 0, added); };
  let target = cell;
  if (what === 'above' || what === 'below') {
    const at = what === 'above' ? row : row + (cell.rs || 1);
    const through = places.filter(place => place.row < at && place.row + (place.cell.rs || 1) > at);
    through.forEach(place => stretch(place.cell, 'rs', 1));
    const covered = new Set(through.flatMap(place => Array.from({ length: place.cell.cs || 1 }, (_, by) => place.column + by)));
    const cells = Array.from({ length: wide }, (_, index) => index).filter(index => !covered.has(index)).map(index => ({ index, cell: blank() }));
    rows.splice(at, 0, cells.map(one => one.cell));
    target = (cells.find(one => one.index >= column) || cells[0])?.cell || cell;
  } else if (what === 'left' || what === 'right') {
    const at = what === 'left' ? column : column + (cell.cs || 1);
    /** @type {Set<Cell>} */
    const grown = new Set();
    for (let index = 0; index < rows.length; index += 1) {
      const over = places.find(place => place.column < at && place.column + (place.cell.cs || 1) > at && place.row <= index && place.row + (place.cell.rs || 1) > index);
      if (over) { if (!grown.has(over.cell)) { grown.add(over.cell); stretch(over.cell, 'cs', 1); } continue; }
      const added = { ...blank(), ...(rows[index].length > 0 && rows[index].every(one => one.h) && { h: 1 }) };
      put(index, at, added);
      if (index === row) target = added;
    }
  } else if (what === 'row' && rows.length > 1) {
    for (const place of places) {
      const tall = place.cell.rs || 1;
      if (place.row < row && place.row + tall > row) stretch(place.cell, 'rs', -1);
      else if (place.row === row && tall > 1) { stretch(place.cell, 'rs', -1); put(row + 1, place.column, place.cell); }
    }
    rows.splice(row, 1);
    target = rows[Math.min(row, rows.length - 1)][0] || rows.flat()[0];
  } else if (what === 'column' && wide > 1) {
    for (const place of places) {
      const broad = place.cell.cs || 1;
      if (place.column > column || place.column + broad <= column) continue;
      if (broad > 1) stretch(place.cell, 'cs', -1); else rows[place.row].splice(rows[place.row].indexOf(place.cell), 1);
    }
    target = rows[row]?.[0] || rows.flat()[0];
  } else if (what === 'head') {
    const on = !rows[0].every(one => one.h);
    rows[0].forEach(one => { if (on) one.h = 1; else delete one.h; });
  } else {
    const list = /** @type {Block[]} */ (leavesOf(next)[marked.a.leaf].way.find(step => step.block === table)?.list);
    list.splice(list.indexOf(table), 1, { t: 'p', r: [] });
    return { blocks: next, marked: caret(leavesOf(blocks).findIndex(leaf => leaf.way.some(step => step.block.t === 'table' && step.block === tableAt(blocks, marked)?.table)), 0) };
  }
  table.rows = rows.filter(cells => cells.length || rows.length === 1);
  const leaf = leavesOf(next).findIndex(({ way }) => way.some(step => step.holder === target));
  return { blocks: next, marked: caret(Math.max(0, leaf), 0) };
}

/** The first leaf of the next or the last cell, for the Tab key. @param {Block[]} blocks @param {Marked} marked @param {number} step @returns {Marked | null} */
export function nextCell(blocks, marked, step) {
  const found = tableAt(blocks, marked);
  if (!found) return null;
  const cells = (found.table.rows || []).flat();
  const target = cells[cells.indexOf(found.cell) + step];
  const leaf = target ? leavesOf(blocks).findIndex(({ way }) => way.some(one => one.holder === target)) : -1;
  return leaf < 0 ? null : caret(leaf, 0);
}
