/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Makes IDs that are never the same twice.

const HEX = Array.from({ length: 256 }, (_, value) => value.toString(16).padStart(2, '0'));
export const MOST_IDS = 1000;

/** @param {Uint8Array} bytes @param {number} version */
function written(bytes, version) {
  bytes[6] = (bytes[6] & 0x0f) | (version << 4);
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const text = Array.from(bytes, byte => HEX[byte]).join('');
  return `${text.slice(0, 8)}-${text.slice(8, 12)}-${text.slice(12, 16)}-${text.slice(16, 20)}-${text.slice(20)}`;
}

/** Only chance. @param {number} count */
export const uuid4 = count => Array.from({ length: count }, () => written(crypto.getRandomValues(new Uint8Array(16)), 4));

/** Begin with the time, so that newer ones come later when they are sorted. @param {number} count @param {number} [now] in milliseconds */
export function uuid7(count, now = Date.now()) {
  // Within one millisecond a counter of 12 bits keeps the order. It starts low, so that it has room.
  let time = now;
  let step = crypto.getRandomValues(new Uint16Array(1))[0] & 0x3ff;
  return Array.from({ length: count }, () => {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    for (let at = 5, rest = time; at >= 0; at -= 1) { bytes[at] = rest % 256; rest = Math.floor(rest / 256); }
    bytes[6] = step >> 8;
    bytes[7] = step & 255;
    step += 1;
    if (step > 0xfff) { step = 0; time += 1; }
    return written(bytes, 7);
  });
}
