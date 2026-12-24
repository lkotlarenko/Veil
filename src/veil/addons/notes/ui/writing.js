/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Puts signs into a text field, so that nobody has to know them. The undo of the browser keeps working.

/** @param {HTMLTextAreaElement} area @param {number} from @param {number} to @param {string} text */
function put(area, from, to, text) {
  area.focus();
  area.setSelectionRange(from, to);
  // Old, but the only way that can be undone with Ctrl+Z.
  if (!document.execCommand('insertText', false, text)) { area.setRangeText(text, from, to, 'end'); area.dispatchEvent(new Event('input', { bubbles: true })); }
  area.setSelectionRange(from + text.length, from + text.length); // Browsers disagree about it if nothing is put in.
}

/** Put something on a line of its own. @param {HTMLTextAreaElement} area @param {string} text */
export function insert(area, text) {
  const { selectionStart: from, selectionEnd: to, value } = area;
  put(area, from, to, `${from && value[from - 1] !== '\n' ? '\n' : ''}${text}\n`);
}

/** Put a word where the cursor is, with a space where one is missing. @param {HTMLTextAreaElement} area @param {string} word */
export function insertHere(area, word) {
  const { selectionStart: from, selectionEnd: to, value } = area;
  put(area, from, to, `${from && !/\s/.test(value[from - 1]) ? ' ' : ''}${word}`);
}

/**
 * Put a text below the line with a mark, and leave the cursor of whoever writes where it is.
 * @param {HTMLTextAreaElement} area @param {string} mark @param {string} text @returns {string} what was put in
 */
export function insertBelow(area, mark, text) {
  const { value } = area;
  const line = value.indexOf('\n', Math.max(0, value.indexOf(mark)));
  const at = line < 0 ? value.length : line;
  const piece = `\n\n${text}${/^\n*$/.test(value.slice(at)) ? '' : value.startsWith('\n\n', at) ? '' : '\n'}`;
  change(area, at, at, piece);
  return piece;
}

/** Take away what ``insertBelow`` put in. @param {HTMLTextAreaElement} area @param {string} piece @returns {boolean} whether it was still there */
export function takeAway(area, piece) {
  const at = area.value.indexOf(piece);
  if (at < 0) return false;
  change(area, at, at + piece.length, '');
  return true;
}

/** Like ``put``, but only whoever is writing gets a step for Ctrl+Z, because the browser takes the focus for that. @param {HTMLTextAreaElement} area @param {number} from @param {number} to @param {string} text */
function change(area, from, to, text) {
  const { selectionStart, selectionEnd } = area;
  /** @param {number} at */
  const moved = at => (at <= from ? at : Math.max(from, at - (to - from)) + text.length);
  if (document.activeElement === area) put(area, from, to, text); else area.setRangeText(text, from, to);
  area.setSelectionRange(moved(selectionStart), moved(selectionEnd));
}

/** Put a sign before and behind the marked text, or take it away. @param {HTMLTextAreaElement} area @param {string} sign */
export function wrap(area, sign) {
  const { selectionStart: from, selectionEnd: to, value } = area;
  const text = value.slice(from, to);
  if (value.slice(from - sign.length, from) === sign && value.slice(to, to + sign.length) === sign) {
    put(area, from - sign.length, to + sign.length, text);
    area.setSelectionRange(from - sign.length, to - sign.length);
    return;
  }
  put(area, from, to, sign + text + sign);
  area.setSelectionRange(from + sign.length, to + sign.length);
}

/** Put a sign at the start of every marked line, or take it away. @param {HTMLTextAreaElement} area @param {string} sign */
export function prefix(area, sign) {
  const { selectionStart, selectionEnd, value } = area;
  const from = value.lastIndexOf('\n', selectionStart - 1) + 1;
  const end = value.indexOf('\n', selectionEnd);
  const to = end < 0 ? value.length : end;
  const lines = value.slice(from, to).split('\n');
  const has = lines.every(line => line.startsWith(sign));
  put(area, from, to, lines.map(line => (has ? line.slice(sign.length) : sign + line.replace(/^(?:#{1,6} |[-*+] (?:\[[ xX]\] )?)/, ''))).join('\n'));
}

/** A new line in a list begins like the one before. An empty item ends the list. @param {HTMLTextAreaElement} area @returns {boolean} whether something was done */
export function continueList(area) {
  const { selectionStart: at, selectionEnd, value } = area;
  if (at !== selectionEnd) return false;
  const from = value.lastIndexOf('\n', at - 1) + 1;
  const found = /^(\s*)(?:([-*+]) (\[[ xX]\] )?|(\d{1,8})([.)]) )(.*)$/.exec(value.slice(from, at));
  if (!found) return false;
  const [, space, dot, box, number, end, rest] = found;
  if (!rest.trim()) { put(area, from, at, ''); return true; }
  put(area, at, at, `\n${space}${dot ? `${dot} ${box ? '[ ] ' : ''}` : `${Number(number) + 1}${end} `}`);
  return true;
}
