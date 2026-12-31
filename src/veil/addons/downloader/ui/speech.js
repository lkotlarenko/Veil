/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Whether Veil also writes subtitles for what is saved, and how.

import { t } from '../../kit/i18n.js';

/** @typedef {import('../../../web/static/components/subtitle-dialog.js').SubtitleChoice} SubtitleChoice */

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createSpeechWish(host) {
  const { h, fill, button, attempt } = host;
  /** @type {SubtitleChoice | null} */
  let wish = null;
  const facts = h('p', { class: 'soft small', role: 'status' });
  const change = button({ label: t('Change options'), icon: 'languages', kind: 'quiet', onClick: () => { void ask(); } });
  const more = h('div', { class: 'stack stack-tight', hidden: true }, facts, h('div', {}, change));
  const ask = () => attempt(async () => {
    const options = await host.api('subtitles/options');
    const { choose } = await host.spoken();
    await choose({ title: t('Subtitles for your downloads'), confirm: t('Use this'), send: async choice => {
      wish = choice;
      const to = options.targets.find((/** @type {{ id: string }} */ one) => one.id === choice.to)?.name;
      fill(facts, to ? t`In the language that is spoken, and translated: ${to}. Saving takes longer.` : t('In the language that is spoken. Saving takes longer.'));
    } });
  });
  const wanted = host.switchField({ label: t('Write subtitles after the download'), help: t('Veil listens to the video on this computer. Subtitles of the website stay, too.'), checked: false, onChange: async on => {
    if (on) await ask(); else wish = null;
    if (on && !wish) wanted.input.checked = false;
    more.hidden = !wish;
  } });
  return { element: h('div', { class: 'stack stack-tight fill' }, wanted.element, more), value: () => wish };
}
