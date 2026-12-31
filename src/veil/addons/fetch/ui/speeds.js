/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Asks for a highest speed, and puts it into words. All of them are KB per second, and 0 is no limit.

import { t } from '../../kit/i18n.js';

const PRESETS = [0, 1000, 5000, 10000];

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function speeds({ choose, askText, sizeText }) {
  const speedText = (/** @type {number} */ speed) => (speed ? t`${sizeText(speed * 1000)} per second` : t('No limit'));
  /** @param {string} title @param {number} current in KB per second @returns {Promise<number | undefined>} */
  async function askSpeed(title, current) {
    const next = await choose(title, [...PRESETS.map(speed => ({ value: speed, label: speedText(speed) })), { value: -1, label: t('Custom speed…') }], PRESETS.includes(current) ? current : -1);
    if (next !== -1) return next;
    /** @type {number | undefined} */
    let own;
    await askText({ title, label: t('MB per second'), value: current ? String(current / 1000) : '', confirm: t('Use it'), maxLength: 8, help: t('For example 2.5. The least is 0.01.') }, async text => {
      const speed = Math.round(Number(text.trim().replace(',', '.')) * 1000);
      if (!(speed >= 10 && speed <= 1_000_000)) throw new Error(t('Enter a number from 0.01 to 1,000.'));
      own = speed;
    });
    return own;
  }
  return { speedText, askSpeed };
}
