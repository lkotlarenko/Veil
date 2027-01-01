/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The options of the Compressor. Everything else is the shared page for tools.

import { t, woven } from '../../kit/i18n.js';
import { createCheck } from './check.js';
import { createFolder, FIXES } from './folder.js';
import { createSettings } from './settings.js';

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, sizeText } = host;
  /** @type {ReturnType<typeof createSettings>} */
  let settings;
  return host.fileTool({
    kinds: ['image', 'video', 'audio'],
    job: 'compress',
    fixes: FIXES,
    whole: tool => createFolder(host, tool),
    inside: t('Compressed'),
    action: t('Make smaller'),
    reason: t('Videos and sound need FFmpeg, a free program. Pictures work without it.'),
    options: changed => { settings = createSettings(host, changed); return settings; },
    more: ({ start: begin }) => {
      const check = createCheck(host, { settings, start: begin });
      return { ...check, show: async () => { check.show(); await host.attempt(settings.load); } };
    },
    estimate: async (files, options) => {
      const { before, after, problems } = await host.api('estimate', { files: files.map(file => file.ref), ...options });
      if (problems.length) return h('span', { class: 'problem' }, problems.join(' '));
      const rough = Number(after.toPrecision(2));
      return h('span', {}, woven(t('Roughly {0} instead of {1}.'), h('strong', {}, sizeText(rough)), sizeText(before)));
    },
  });
}
