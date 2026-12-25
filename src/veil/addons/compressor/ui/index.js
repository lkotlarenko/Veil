/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The options of the Compressor. Everything else is the shared page for tools.

import { t, woven } from '../../kit/i18n.js';

const PRESETS = [
  { id: 'small', name: t('Smaller for sharing'), help: t('For messages and e-mail. Videos in 720p.'), icon: 'cloud-download' },
  { id: 'balanced', name: t('Balanced'), help: t('Looks good on every screen. Videos up to 1080p.'), icon: 'gauge' },
  { id: 'high', name: t('High quality'), help: t('Differences are hard to see. The size of the picture stays.'), icon: 'star' },
  { id: 'target', name: t('A certain size'), help: t('Each file becomes at most as large as you say.'), icon: 'shrink' },
];
/** @type {[string, string][]} */
const SIZES = [['8', '8 MB'], ['25', '25 MB'], ['50', '50 MB'], ['100', '100 MB'], ['', t('Other')]];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, textField, choiceField, sizeText, presetCards } = host;
  return host.fileTool({
    kinds: ['image', 'video', 'audio'],
    inside: t('Compressed'),
    action: t('Make smaller'),
    reason: t('Videos and sound need FFmpeg, a free program. Pictures work without it.'),
    options: changed => {
      let preset = 'balanced';
      let size = '25';
      const other = textField({ label: t('Size in MB'), type: 'number', steps: true, inputMode: 'numeric', min: 1, max: 4000, value: '10', on: { input: () => changed() } });
      other.element.hidden = true;
      const sizes = h('div', { class: 'stack fill', hidden: true }, choiceField({ label: t('Largest size of each file'), options: SIZES, value: size, onChange: value => { size = value; other.element.hidden = !!value; changed(); } }), other.element);
      return {
        element: h('div', { class: 'stack fill' }, presetCards({ label: t('How small?'), presets: PRESETS, value: preset, onChange: id => { preset = id; sizes.hidden = id !== 'target'; changed(); } }), sizes, h('p', { class: 'soft small' }, t('Pictures that move still move afterwards.'))),
        read: () => {
          if (preset !== 'target') return { preset };
          const target = Number(size || other.input.value);
          return Number.isInteger(target) && target >= 1 && target <= 4000 ? { preset, target } : t('Enter a whole number between 1 and 4000.');
        },
      };
    },
    estimate: async (files, options) => {
      const { before, after, problems } = await host.api('estimate', { files: files.map(file => file.ref), ...options });
      if (problems.length) return h('span', { class: 'problem' }, problems.join(' '));
      const rough = Number(after.toPrecision(2));
      return h('span', {}, woven(t('Roughly {0} instead of {1}.'), h('strong', {}, sizeText(rough)), sizeText(before)));
    },
  });
}
