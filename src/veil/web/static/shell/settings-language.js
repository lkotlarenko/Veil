/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The language, the clock and the week. They belong to the person, on all devices.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { h } from '../kit/dom.js';
import { choiceField } from '../kit/form.js';
import { speak, t } from '../kit/i18n.js';
import { createChanger } from './home-choices.js';
import { section } from './settings-parts.js';

/** @param {import('./home-choices.js').Shell} shell */
export function languageCard(shell) {
  const { home, language, languages } = shell.list();
  // Pages work out the way to write times once, when they open.
  const change = createChanger(shell, () => location.reload());
  return section(t('Language and region'), 'languages',
    choiceField({ label: t('Language of Veil'), options: [['auto', t('Match this browser')], .../** @type {[string, string][]} */ (Object.entries(languages))], value: language, onChange: chosen => attempt(async () => {
      await api('/api/language', { language: chosen });
      speak(chosen);
    }) }),
    choiceField({ label: t('Time format'), options: [['language', t('Match the language')], ['h12', t('12-hour')], ['h23', t('24-hour')]], value: home.clock, onChange: clock => change({ clock }) }),
    choiceField({ label: t('First day of the week'), options: [['language', t('Match the language')], ['monday', t('Monday')], ['sunday', t('Sunday')]], value: home.week, onChange: week => change({ week }) }),
    h('p', { class: 'soft small' }, t('Applies to you on all your devices. Everyone else chooses their own.')));
}
