/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All tools of Text. Those that are not there at first are only loaded when somebody opens them.

/**
 * @typedef {import('./sections.js').Section} Section
 * @typedef {import('./desk.js').Desk} Desk
 * @typedef {Section & { stop?: () => void }} Tool
 * @typedef {{ id: string, label: string, sign: string, group: string, text: string, words: string, load?: () => Promise<(desk: Desk) => Tool> }} Entry
 */

/** @type {Entry[]} */
export const CATALOG = [
  { id: 'hidden', label: 'Hidden', sign: 'scan-text', group: 'Clean up', text: 'Find and remove hidden characters, also those of AI chats.', words: 'invisible watermark zero width unicode ai marker nbsp' },
  { id: 'format', label: 'Clean up', sign: 'eraser', group: 'Clean up', text: 'Spaces, empty and repeated lines, sorting, quotes and HTML.', words: 'trim whitespace duplicates sort quotes strip' },
  { id: 'lines', label: 'Lines', sign: 'list-ordered', group: 'Clean up', text: 'Number, wrap, filter, split and join lines, and make lists.', words: 'prefix suffix number wrap unwrap filter shuffle split join extract emails links urls numbers dates ip list column', load: () => import('./lines-tool.js').then(module => module.linesTool) },
  { id: 'recipes', label: 'Recipes', sign: 'list-checks', group: 'Clean up', text: 'Do several steps with one press, again and again.', words: 'pipeline chain steps macro batch automatic saved', load: () => import('./recipes-tool.js').then(module => module.recipesTool) },
  { id: 'letters', label: 'Letters', sign: 'case-sensitive', group: 'Change', text: 'Capital letters, and names for files and code.', words: 'case upper lower title camel snake kebab slug' },
  { id: 'find', label: 'Find', sign: 'search', group: 'Change', text: 'Find and replace words.', words: 'search replace' },
  { id: 'pattern', label: 'Patterns', sign: 'regex', group: 'Change', text: 'Try a regular expression, see its groups, and list what it finds.', words: 'regex regexp regular expression groups match extract test', load: () => import('./pattern-tool.js').then(module => module.patternTool) },
  { id: 'convert', label: 'Convert', sign: 'binary', group: 'Change', text: 'Base64, web addresses, HTML signs, JSON and single characters.', words: 'base64 url encode decode percent entities json format minify unicode' },
  { id: 'data', label: 'Data', sign: 'table', group: 'Change', text: 'Turn JSON, YAML, TOML and tables into each other, and look at them as a table.', words: 'json yaml yml toml csv tsv table spreadsheet config', load: () => import('./data-tool.js').then(module => module.dataTool) },
  { id: 'markup', label: 'Markdown', sign: 'code', group: 'Change', text: 'Markdown, HTML and plain text, with a preview.', words: 'markdown html preview md plain text sanitize', load: () => import('./markup-tool.js').then(module => module.markupTool) },
  { id: 'address', label: 'Web address', sign: 'link', group: 'Change', text: 'Take a link apart, change its parts, and remove those that track you.', words: 'url uri query string parameter link tracking utm', load: () => import('./address-tool.js').then(module => module.addressTool) },
  { id: 'compare', label: 'Compare', sign: 'columns-2', group: 'Look at it', text: 'See what is different between two texts.', words: 'diff difference versions' },
  { id: 'statistics', label: 'Statistics', sign: 'chart-column', group: 'Look at it', text: 'Words, sentences, time to read, and which words come most often.', words: 'count words frequency reading speaking time sentences paragraphs', load: () => import('./statistics-tool.js').then(module => module.statisticsTool) },
  { id: 'checksums', label: 'Checksums', sign: 'hash', group: 'Look at it', text: 'SHA-256, SHA-512, SHA-1, MD5 and CRC32 of your text.', words: 'hash sha sha256 sha512 md5 crc digest fingerprint', load: () => import('./make-tools.js').then(module => module.checksumTool) },
  { id: 'schedule', label: 'Schedule', sign: 'calendar-clock', group: 'Look at it', text: 'What a cron line means, and when it runs next.', words: 'cron crontab timer time job', load: () => import('./schedule-tool.js').then(module => module.scheduleTool) },
  { id: 'password', label: 'Passwords', sign: 'key-round', group: 'Make something new', text: 'Make a password or a passphrase that nobody can guess.', words: 'password passphrase random generator secret pin secure', load: () => import('./make-tools.js').then(module => module.passwordTool) },
  { id: 'ids', label: 'IDs', sign: 'fingerprint-pattern', group: 'Make something new', text: 'Make one or many UUIDs.', words: 'uuid guid v4 v7 unique id random generator', load: () => import('./make-tools.js').then(module => module.idTool) },
];
/** What is pinned until somebody chooses. */
export const USUAL = ['hidden', 'format', 'letters', 'find', 'compare', 'convert'];

/** The tools that fit to what somebody looks for. Every word must be somewhere. @param {string} search */
export function findTools(search) {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return CATALOG;
  const rank = (/** @type {Entry} */ entry) => (entry.label.toLowerCase().startsWith(words[0]) ? 0 : ` ${entry.words}`.includes(` ${words[0]}`) ? 1 : 2);
  return CATALOG.filter(({ label, text, words: more, group }) => { const all = `${label} ${text} ${more} ${group}`.toLowerCase(); return words.every(word => all.includes(word)); }).sort((a, b) => rank(a) - rank(b));
}
