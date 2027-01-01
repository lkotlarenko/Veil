/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Colours code, so that it is easier to read. It only looks at the letters, and never runs anything.

const WORDS = {
  js: 'as|async|await|break|case|catch|class|const|continue|default|delete|do|else|export|extends|false|finally|for|from|function|get|if|import|in|instanceof|let|new|null|of|return|set|static|super|switch|this|throw|true|try|typeof|undefined|var|void|while|yield',
  sql: 'add|all|alter|and|as|asc|blob|by|check|column|create|default|delete|desc|drop|exists|foreign|from|group|having|if|in|index|insert|integer|into|is|join|key|left|like|limit|not|null|on|or|order|primary|real|references|select|set|table|text|trigger|unique|update|values|view|when|where',
};
/** The first thing that fits is taken, so comments and texts come before words. @type {Record<string, RegExp>} */
const RULES = {
  js: new RegExp(String.raw`(?<note>/\*[^]*?(?:\*/|$)|//[^\n]*)|(?<text>'(?:\\.|[^'\\\n])*'?|"(?:\\.|[^"\\\n])*"?|${'`'}(?:\\[^]|[^${'`'}\\])*${'`'}?)|(?<number>\b\d[\w.]*)|(?<word>\b(?:${WORDS.js})\b)|(?<name>\b[A-Za-z_$][\w$]*(?=\s*\())`, 'g'),
  json: /(?<name>"(?:\\.|[^"\\\n])*"(?=\s*:))|(?<text>"(?:\\.|[^"\\\n])*"?)|(?<number>-?\b\d[\d.eE+-]*)|(?<word>\b(?:true|false|null)\b)/g,
  css: /(?<note>\/\*[^]*?(?:\*\/|$))|(?<text>"[^"\n]*"?|'[^'\n]*'?)|(?<word>@[\w-]+)|(?<name>--[\w-]+|[\w-]+(?=\s*:[^{}]*[;}]))|(?<number>#[\da-fA-F]{3,8}\b|\b\d[\w.%]*)/g,
  sql: new RegExp(String.raw`(?<note>--[^\n]*|/\*[^]*?(?:\*/|$))|(?<text>'(?:''|[^'])*'?)|(?<name>"[^"\n]*"?)|(?<number>\b\d[\d.]*)|(?<word>\b(?:${WORDS.sql})\b)`, 'gi'),
  md: /(?<word>^#{1,6} .*$)|(?<text>`[^`\n]*`)|(?<name>\[[^\]\n]*\]\([^)\n]*\))|(?<number>\*\*[^*\n]+\*\*)/gm,
};
/** @type {Record<string, string>} */
const KINDS = { js: 'js', mjs: 'js', json: 'json', css: 'css', sql: 'sql', md: 'md' };
export const LONGEST = 200_000; // Letters that are coloured. Larger files stay plain.

/** The pieces of a text with their kind. @param {string} text @param {string} path @returns {[string, string][]} kind and text */
export function pieces(text, path) {
  const rule = RULES[KINDS[path.split('.').pop() || ''] || ''];
  if (!rule || text.length > LONGEST) return [['', text]];
  /** @type {[string, string][]} */
  const found = [];
  let at = 0;
  for (const match of text.matchAll(rule)) {
    if (!match[0]) continue;
    if (match.index > at) found.push(['', text.slice(at, match.index)]);
    found.push([Object.entries(match.groups || {}).find(([, value]) => value !== undefined)?.[0] || '', match[0]]);
    at = match.index + match[0].length;
  }
  if (at < text.length) found.push(['', text.slice(at)]);
  return found;
}
