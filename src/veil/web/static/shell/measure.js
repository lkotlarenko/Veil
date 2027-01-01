/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the computer says about itself, and how to read it.

import { LOCALE } from '../kit/i18n.js';

/** @typedef {{ at: number, processor: [number, number] | null, veil: number, cores: number, memory: { veil: number | null, free: number | null, total: number | null }, disk: { free: number, total: number, floor: number },
 *   jobs: { running: number, waiting: number }, tasks: { id: string, title: string, addon: string, part: number | null }[], sessions: number, room: { busy: boolean, why: string, holds: boolean }, uptime: number }} Now */

/** @param {number} value */
export const percentText = value => `${value.toLocaleString(LOCALE, { maximumFractionDigits: value < 10 ? 1 : 0 })} %`;

/** How busy all processors were between two measurements, in percent. @param {Now} before @param {Now} now */
export function processorShare(before, now) {
  const all = before.processor && now.processor ? now.processor[1] - before.processor[1] : 0;
  return before.processor && now.processor && all > 0 ? (100 * (now.processor[0] - before.processor[0])) / all : null;
}
