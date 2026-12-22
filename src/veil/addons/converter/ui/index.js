/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The options of the Converter. Everything else is the shared page for tools.

/** @type {Record<string, string>} */
const TITLES = { image: 'Pictures become', video: 'Videos become', audio: 'Sound becomes' };

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, presetCards } = host;
  /** @type {Record<string, import('../../../web/static/components/preset-cards.js').Preset[]>} */
  let formats = {};
  /** @type {Record<string, string>} */
  const chosen = { image: 'jpg', video: 'mp4', audio: 'mp3' };
  const area = h('div', { class: 'stack fill' });
  let shown = '-';
  /** One choice for each kind of file. @param {string[]} kinds */
  const draw = kinds => {
    if (!formats.image || shown === kinds.join()) return; // Drawn as soon as the formats are known.
    shown = kinds.join();
    fill(area, kinds.length ? kinds.map(kind => presetCards({ label: TITLES[kind], presets: formats[kind], value: chosen[kind], onChange: id => { chosen[kind] = id; } }))
      : h('p', { class: 'soft' }, 'Choose files, and the fitting formats appear here.'));
  };
  const page = host.fileTool({
    kinds: ['image', 'video', 'audio'],
    inside: 'Converted',
    action: 'Convert',
    reason: 'Videos and sound need FFmpeg, a free program. Pictures work without it.',
    options: () => ({
      element: area,
      update: files => draw(['image', 'video', 'audio'].filter(kind => files.some(file => file.kind === kind))),
      read: () => ({ formats: chosen }),
    }),
  });
  return { ...page, show: async path => { if (!formats.image) ({ formats } = await host.api('formats')); await page.show(path); } };
}
