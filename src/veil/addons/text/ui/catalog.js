/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All tools of Text. Those that are not there at first are only loaded when somebody opens them.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('./sections.js').Section} Section
 * @typedef {import('./desk.js').Desk} Desk
 * @typedef {Section & { stop?: () => void }} Tool
 * @typedef {{ id: string, label: string, sign: string, group: string, text: string, words: string, load?: () => Promise<(desk: Desk) => Tool> }} Entry
 */

/** @type {Entry[]} */
export const CATALOG = [
  { id: 'hidden', label: t('Hidden'), sign: 'scan-text', group: t('Clean up'), text: t('Find and remove hidden characters, also those of AI chats.'), words: t('invisible watermark zero width unicode ai marker nbsp') },
  { id: 'format', label: t('Clean up'), sign: 'eraser', group: t('Clean up'), text: t('Spaces, empty and repeated lines, sorting, quotes and HTML.'), words: t('trim whitespace duplicates sort quotes strip') },
  { id: 'lines', label: t('Lines'), sign: 'list-ordered', group: t('Clean up'), text: t('Number, wrap, filter, split and join lines, and make lists.'), words: t('prefix suffix number wrap unwrap filter shuffle split join extract emails links urls numbers dates ip list column'), load: () => import('./lines-tool.js').then(module => module.linesTool) },
  { id: 'recipes', label: t('Recipes'), sign: 'list-checks', group: t('Clean up'), text: t('Do several steps with one press, again and again.'), words: t('pipeline chain steps macro batch automatic saved'), load: () => import('./recipes-tool.js').then(module => module.recipesTool) },
  { id: 'letters', label: t('Letters'), sign: 'case-sensitive', group: t('Change'), text: t('Capital letters, and names for files and code.'), words: t('case upper lower title camel snake kebab slug') },
  { id: 'find', label: t('Find'), sign: 'search', group: t('Change'), text: t('Find and replace words.'), words: t('search replace') },
  { id: 'pattern', label: t('Patterns'), sign: 'regex', group: t('Change'), text: t('Try a regular expression, see its groups, and list what it finds.'), words: t('regex regexp regular expression groups match extract test'), load: () => import('./pattern-tool.js').then(module => module.patternTool) },
  { id: 'convert', label: t('Convert'), sign: 'binary', group: t('Change'), text: t('Base64, web addresses, HTML signs, JSON and single characters.'), words: t('base64 url encode decode percent entities json format minify unicode') },
  { id: 'data', label: t('Data'), sign: 'table', group: t('Change'), text: t('Turn JSON, YAML, TOML and tables into each other, and look at them as a table.'), words: t('json yaml yml toml csv tsv table spreadsheet config'), load: () => import('./data-tool.js').then(module => module.dataTool) },
  { id: 'markup', label: 'Markdown', sign: 'code', group: t('Change'), text: t('Markdown, HTML and plain text, with a preview.'), words: t('markdown html preview md plain text sanitize'), load: () => import('./markup-tool.js').then(module => module.markupTool) },
  { id: 'address', label: t('Web address'), sign: 'link', group: t('Change'), text: t('Take a link apart, change its parts, and remove those that track you.'), words: t('url uri query string parameter link tracking utm'), load: () => import('./address-tool.js').then(module => module.addressTool) },
  { id: 'encrypt', label: t('Encrypt & Decrypt'), sign: 'lock', group: t('Encrypt & Decrypt'), text: t('Lock a text with a password or a key, and open it again. AES-256-GCM and ChaCha20-Poly1305.'), words: t('encrypt decrypt cipher aes gcm chacha20 poly1305 password secret lock key secure'), load: () => import('./secret-tool.js').then(module => module.encryptTool) },
  { id: 'codes', label: t('Codes and ciphers'), sign: 'shield-exclamation-point', group: t('Encrypt & Decrypt'), text: t('Base64, Base32, Base58, Hex, binary, Morse, Caesar, Vigenère and more. Not for secrets.'), words: t('base64 base32 base58 hex binary morse rot13 caesar vigenere atbash xor encode decode cipher url'), load: () => import('./secret-tool.js').then(module => module.codesTool) },
  { id: 'token', label: t('Token'), sign: 'ticket', group: t('Encrypt & Decrypt'), text: t('Look inside a JWT without sending it anywhere.'), words: t('jwt json web token bearer decode claims expiry'), load: () => import('./secret-tool.js').then(module => module.tokenTool) },
  { id: 'compress', label: t('Compress'), sign: 'minimize', group: t('Change'), text: t('Put a long text into as few characters as possible, and bring back exactly the same text.'), words: t('compress decompress shorten pack unpack zip dense unicode emoji base65536 base32768 base2048 base91 fewer characters'), load: () => import('./pack-tool.js').then(module => module.packTool) },
  { id: 'compare', label: t('Compare'), sign: 'columns-2', group: t('View'), text: t('See what is different between two texts.'), words: t('diff difference versions') },
  { id: 'statistics', label: t('Statistics'), sign: 'chart-column', group: t('View'), text: t('Words, sentences, time to read, and which words come most often.'), words: t('count words frequency reading speaking time sentences paragraphs'), load: () => import('./statistics-tool.js').then(module => module.statisticsTool) },
  { id: 'checksums', label: t('Checksums'), sign: 'hash', group: t('View'), text: t('SHA-256, SHA-512, SHA-1, MD5 and CRC32 of your text.'), words: t('hash sha sha256 sha512 md5 crc digest fingerprint'), load: () => import('./make-tools.js').then(module => module.checksumTool) },
  { id: 'schedule', label: t('Schedule'), sign: 'calendar-clock', group: t('View'), text: t('What a cron line means, and when it runs next.'), words: t('cron crontab timer time job'), load: () => import('./schedule-tool.js').then(module => module.scheduleTool) },
  { id: 'password', label: t('Passwords'), sign: 'key-round', group: t('Make something new'), text: t('Make a password or a passphrase that no one can guess.'), words: t('password passphrase random generator secret pin secure'), load: () => import('./make-tools.js').then(module => module.passwordTool) },
  { id: 'ids', label: t('IDs'), sign: 'fingerprint-pattern', group: t('Make something new'), text: t('Make one or many UUIDs.'), words: t('uuid guid v4 v7 unique id random generator'), load: () => import('./make-tools.js').then(module => module.idTool) },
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
