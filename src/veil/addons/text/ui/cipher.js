/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Real encryption of a text, with a password or a key. The browser does AES-256-GCM and makes keys out of passwords
// (PBKDF2 with SHA-256). ChaCha20-Poly1305 is written here as RFC 8439 describes it, because browsers do not have it.
//
// What comes out is Base64 between two lines. Its bytes, with large numbers first:
//   "VT", 1, the cipher (1 AES-256-GCM, 2 ChaCha20-Poly1305), where the key comes from (0 a key, 1 PBKDF2 with SHA-256),
//   4 bytes how often PBKDF2 repeats, 16 bytes salt, 12 bytes nonce, then the encrypted text and its 16 bytes of proof.
// Everything before the encrypted text is protected against changes, too.

import { t } from '../../kit/i18n.js';
import { bytesOf, fromBase, textOf, toBase } from './codes.js';
import { TextProblem } from './convert.js';

/** @typedef {'aes' | 'chacha'} Cipher */
/** @typedef {{ kind: 'password' | 'key', value: string }} Secret */

const HEAD = 37;
const PROOF = 16;
/** What is recommended for PBKDF2 with SHA-256. */
const TURNS = 600_000;
/** Somebody else's text may not keep this device busy for minutes, nor pretend that its key was made well. */
const [LEAST_TURNS, MOST_TURNS] = [100_000, 5_000_000];
const BEGIN = '-----BEGIN VEIL ENCRYPTED TEXT-----';
const END = '-----END VEIL ENCRYPTED TEXT-----';
const CIPHERS = /** @type {const} */ (['', 'aes', 'chacha']);
const WRONG = t('This did not open. The password or the key is wrong, or the text was changed.');

/** @typedef {Uint8Array<ArrayBuffer>} Bytes */

// --- ChaCha20-Poly1305 ---

/** @param {Uint32Array} s @param {number} a @param {number} b @param {number} c @param {number} d */
function quarter(s, a, b, c, d) {
  s[a] += s[b]; s[d] ^= s[a]; s[d] = (s[d] << 16) | (s[d] >>> 16);
  s[c] += s[d]; s[b] ^= s[c]; s[b] = (s[b] << 12) | (s[b] >>> 20);
  s[a] += s[b]; s[d] ^= s[a]; s[d] = (s[d] << 8) | (s[d] >>> 24);
  s[c] += s[d]; s[b] ^= s[c]; s[b] = (s[b] << 7) | (s[b] >>> 25);
}

/** Mix the bytes with the stream of a key. Doing it twice brings them back. @param {Bytes} key @param {Bytes} nonce @param {number} counter @param {Uint8Array} bytes @returns {Bytes} */
export function chacha20(key, nonce, counter, bytes) {
  const start = new Uint32Array(16);
  start.set([0x61707865, 0x3320646e, 0x79622d32, 0x6b206574]);
  const [keys, nonces] = [new DataView(key.buffer, key.byteOffset, 32), new DataView(nonce.buffer, nonce.byteOffset, 12)];
  for (let at = 0; at < 8; at += 1) start[4 + at] = keys.getUint32(at * 4, true);
  for (let at = 0; at < 3; at += 1) start[13 + at] = nonces.getUint32(at * 4, true);
  const out = new Uint8Array(bytes.length);
  const state = new Uint32Array(16);
  for (let from = 0, block = counter; from < bytes.length; from += 64, block += 1) {
    start[12] = block;
    state.set(start);
    for (let round = 0; round < 10; round += 1) {
      quarter(state, 0, 4, 8, 12); quarter(state, 1, 5, 9, 13); quarter(state, 2, 6, 10, 14); quarter(state, 3, 7, 11, 15);
      quarter(state, 0, 5, 10, 15); quarter(state, 1, 6, 11, 12); quarter(state, 2, 7, 8, 13); quarter(state, 3, 4, 9, 14);
    }
    for (let at = 0; at < 16; at += 1) state[at] += start[at];
    const most = Math.min(64, bytes.length - from);
    for (let at = 0; at < most; at += 1) out[from + at] = bytes[from + at] ^ (state[at >> 2] >>> ((at & 3) * 8));
  }
  return out;
}

/** A number from bytes, the smallest first. @param {Uint8Array} bytes @param {number} from @param {number} to */
const little = (bytes, from, to) => { let value = 0n; for (let at = to - 1; at >= from; at -= 1) value = (value << 8n) | BigInt(bytes[at]); return value; };

const PRIME = (1n << 130n) - 5n;
/** @param {Uint8Array} key @param {Uint8Array} bytes @returns {Bytes} */
export function poly1305(key, bytes) {
  const factor = little(key, 0, 16) & 0x0ffffffc0ffffffc0ffffffc0fffffffn;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  let sum = 0n;
  for (let from = 0; from < bytes.length; from += 16) {
    const size = Math.min(16, bytes.length - from);
    const block = size === 16 ? view.getBigUint64(from, true) | (view.getBigUint64(from + 8, true) << 64n) : little(bytes, from, from + size);
    sum = ((sum + (block | (1n << BigInt(size * 8)))) * factor) % PRIME;
  }
  sum += little(key, 16, 32);
  return Uint8Array.from({ length: 16 }, (_, at) => Number((sum >> BigInt(at * 8)) & 255n));
}

/** The proof that nobody changed anything. @param {Bytes} key @param {Bytes} nonce @param {Uint8Array} head @param {Uint8Array} body */
function proofOf(key, nonce, head, body) {
  const [first, second] = [Math.ceil(head.length / 16) * 16, Math.ceil(body.length / 16) * 16];
  const all = new Uint8Array(first + second + 16);
  all.set(head);
  all.set(body, first);
  const view = new DataView(all.buffer);
  view.setBigUint64(first + second, BigInt(head.length), true);
  view.setBigUint64(first + second + 8, BigInt(body.length), true);
  return poly1305(chacha20(key, nonce, 0, new Uint8Array(32)), all);
}

/** @param {Bytes} key @param {Bytes} nonce @param {Uint8Array} head @param {Uint8Array} bytes */
export function chachaSeal(key, nonce, head, bytes) {
  const body = chacha20(key, nonce, 1, bytes);
  return joined(body, proofOf(key, nonce, head, body));
}

/** @param {Bytes} key @param {Bytes} nonce @param {Uint8Array} head @param {Uint8Array} sealed @returns {Bytes | null} nothing if the proof is wrong */
export function chachaOpen(key, nonce, head, sealed) {
  const body = sealed.subarray(0, sealed.length - PROOF);
  const proof = proofOf(key, nonce, head, body);
  let wrong = 0;
  for (let at = 0; at < PROOF; at += 1) wrong |= proof[at] ^ sealed[body.length + at];
  return wrong ? null : chacha20(key, nonce, 1, body);
}

// --- Keys ---

/** @param {Uint8Array[]} parts @returns {Bytes} */
function joined(...parts) {
  const all = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
  let at = 0;
  for (const part of parts) { all.set(part, at); at += part.length; }
  return all;
}

/** A new key that nobody can guess, as Base64. */
export const newKey = () => toBase(crypto.getRandomValues(new Uint8Array(32)));

/** @param {string} text @returns {Bytes} */
function readKey(text) {
  const clean = text.replace(/\s+/g, '');
  /** @type {Bytes | undefined} */
  let key;
  if (/^[0-9a-f]{64}$/i.test(clean)) key = Uint8Array.from(clean.match(/../g) || [], pair => parseInt(pair, 16));
  else try { key = fromBase(clean); } catch { /* It is said below. */ }
  if (key?.length !== 32) throw new TextProblem(t('A key has 32 bytes: 64 letters and digits as Hex, or 44 signs as Base64. Veil can make one for you.'));
  return key;
}

/** @param {Secret} secret @param {Bytes} salt @param {number} turns @returns {Promise<Bytes>} */
async function keyOf({ kind, value }, salt, turns) {
  if (kind === 'key') return readKey(value);
  if (!value) throw new TextProblem(t('Enter a password.'));
  // The same letters can be written in two ways, depending on the keyboard.
  const base = await crypto.subtle.importKey('raw', bytesOf(value.normalize('NFC')), 'PBKDF2', false, ['deriveBits']);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: turns }, base, 256));
}

const ready = () => { if (!crypto.subtle) throw new TextProblem(t('This browser only encrypts on a secure page. Open Veil with its https address.')); };

/** @param {Bytes} key @param {Bytes} nonce @param {Bytes} head */
const aes = async (key, nonce, head) => /** @type {const} */ ([{ name: 'AES-GCM', iv: nonce, additionalData: head }, await crypto.subtle.importKey('raw', key, 'AES-GCM', false, ['encrypt', 'decrypt'])]);

// --- Texts ---

/** @param {string} text @param {{ cipher: Cipher, secret: Secret }} options */
export async function encrypt(text, { cipher, secret }) {
  ready();
  if (!text) throw new TextProblem(t('There is no text yet.'));
  const own = secret.kind === 'key';
  const head = new Uint8Array(HEAD);
  crypto.getRandomValues(head.subarray(9));
  if (own) head.fill(0, 9, 25);
  head.set([0x56, 0x54, 1, CIPHERS.indexOf(cipher), own ? 0 : 1]);
  new DataView(head.buffer).setUint32(5, own ? 0 : TURNS);
  const [salt, nonce] = [head.slice(9, 25), head.slice(25)];
  const key = await keyOf(secret, salt, TURNS);
  const bytes = bytesOf(text);
  const sealed = cipher === 'chacha' ? chachaSeal(key, nonce, head, bytes) : new Uint8Array(await crypto.subtle.encrypt(...await aes(key, nonce, head), bytes));
  key.fill(0);
  return `${BEGIN}\n${(toBase(joined(head, sealed)).match(/.{1,64}/g) || []).join('\n')}\n${END}`;
}

/** Where the encrypted text is. Mails put signs before its lines, and somebody may have copied only the middle. @param {string} text */
function readArmor(text) {
  const from = text.indexOf(BEGIN);
  const to = from < 0 ? -1 : text.indexOf(END, from);
  if (from >= 0 && to < 0) throw new TextProblem(t('The end of the encrypted text is missing. Copy it with all its lines.'));
  /** @type {Bytes | undefined} */
  let all;
  try { all = fromBase((from < 0 ? text : text.slice(from + BEGIN.length, to)).replace(/[\s>]+/g, '')); } catch { /* It is said below. */ }
  if (!all || all.length < HEAD + PROOF || all[0] !== 0x56 || all[1] !== 0x54) throw new TextProblem(t('This text was not encrypted with Veil, or a part of it is missing.'));
  const turns = new DataView(all.buffer).getUint32(5);
  if (all[2] !== 1 || !CIPHERS[all[3]] || all[4] > 1 || (all[4] === 1 && (turns < LEAST_TURNS || turns > MOST_TURNS))) throw new TextProblem(t('This text needs a newer Veil, or it was changed.'));
  return { all, cipher: CIPHERS[all[3]], own: all[4] === 0, turns };
}

/** @param {string} text @param {Secret} secret */
export async function decrypt(text, secret) {
  ready();
  const { all, cipher, own, turns } = readArmor(text);
  if (own !== (secret.kind === 'key')) throw new TextProblem(own ? t('This text was encrypted with a key, not with a password.') : t('This text was encrypted with a password, not with a key.'));
  const [head, sealed] = [all.slice(0, HEAD), all.slice(HEAD)];
  const [salt, nonce] = [head.slice(9, 25), head.slice(25)];
  const key = await keyOf(secret, salt, turns);
  /** @type {Bytes | null} */
  let bytes = null;
  if (cipher === 'chacha') bytes = chachaOpen(key, nonce, head, sealed);
  else try { bytes = new Uint8Array(await crypto.subtle.decrypt(...await aes(key, nonce, head), sealed)); } catch { /* The proof is wrong. */ }
  key.fill(0);
  if (!bytes) throw new TextProblem(WRONG);
  return textOf(bytes);
}
