/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The voice that reads to this person, in every tool that reads something aloud.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { button, fill, h } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { section } from './settings-parts.js';

/** @param {() => boolean} isOwner */
export function voiceCard(isOwner) {
  const now = h('p', { role: 'status' });
  const show = async () => {
    const [{ readingOptions }, { voiceName, speedText }] = await Promise.all([import('../components/reading.js'), import('../components/voice-picker.js')]);
    const { voice, speed } = await readingOptions();
    fill(now, `${voice ? await voiceName(voice) : t('The best one for the language')} · ${speedText(speed)}`);
  };
  void attempt(show);
  return section(t('Voice for reading aloud'), 'mic-vocal', h('p', { class: 'soft' }, t('Veil can read texts to you, such as the answers in a chat.')), now,
    h('div', { class: 'row' }, button({ label: t('Choose a voice'), onClick: () => attempt(async () => {
      const [{ readingOptions }, { chooseVoice }] = await Promise.all([import('../components/reading.js'), import('../components/voice-picker.js')]);
      const chosen = await chooseVoice({ ...await readingOptions(), owner: isOwner() });
      if (chosen) { await api('/api/speech/choice', chosen); await show(); }
    }) })));
}
