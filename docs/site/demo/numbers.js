/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Numbers like in the program.

/**
 * Round like Python: what lies exactly in the middle goes to the even neighbour, so 7.25 becomes 7.2.
 * @param {number} value @param {number} [digits]
 */
export function rounded(value, digits = 0) {
  const large = value * 10 ** digits;
  const below = Math.floor(large);
  // Only such numbers can be exactly in the middle. 2.15 looks like it, but is a little less.
  if (large - below === 0.5 && Number.isInteger(value * 2 ** (digits + 1))) return (below % 2 ? below + 1 : below) / 10 ** digits;
  return Number(value.toFixed(digits));
}
