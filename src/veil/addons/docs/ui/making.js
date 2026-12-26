/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Making a file from a document or a PDF: the choice of a format, how far it is, and what to do with the file.

import { many, t } from '../../kit/i18n.js';

const FORMATS = [
  { value: 'pdf', label: 'PDF', note: t('For printing and sending. It looks the same everywhere.') }, { value: 'docx', label: t('Word document'), note: t('For Word, Google Docs and most other programs') },
  { value: 'odt', label: t('OpenDocument text'), note: t('For LibreOffice and others') }, { value: 'html', label: t('Web page'), note: t('For every browser. Pictures are inside.') },
  { value: 'md', label: 'Markdown', note: t('Text with signs, for programs for notes') }, { value: 'txt', label: t('Plain text'), note: t('Only the words') },
];

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createMaking(host) {
  const { h, button, fill } = host;
  /**
   * Follow a task in a dialog. ``done`` returns what to show after a success.
   * @param {any} job @param {string} title @param {(job: any, close: () => void) => (Node | false | undefined)[]} done
   */
  const follow = async (job, title, done) => {
    const place = h('div', { class: 'stack fill' });
    const dialog = host.openDialog({ title, content: [place] });
    dialog.body.classList.add('fill');
    const card = host.jobCard(job, (/** @type {any} */ now) => (now.state === 'succeeded' ? done(now, () => dialog.close()) : host.jobProblem(now, { label: t('Close'), run: () => dialog.close() })));
    fill(place, card.element);
    await dialog.closed;
    card.stop();
  };
  let keeps = false; // Whether another tool takes the new file.
  /** @param {any} job */
  const finished = job => [
    h('p', { class: 'row' }, host.icon('circle-check'), h('strong', { class: 'any-name' }, job.file), h('span', { class: 'soft' }, host.sizeText(job.result.size))),
    job.result.missing > 0 && h('p', { class: 'soft' }, many(job.result.missing, 'This computer has no font for one of the signs. There is a question mark in its place.', 'This computer has no font for {n} of the signs. There are question marks in their place.')),
    h('div', { class: 'row' }, button({ label: t('Download'), icon: 'download', kind: 'primary', first: true, onClick: () => host.downloadJob(job) }),
      keeps && button({ label: t('Save in Veil'), icon: 'inbox', onClick: () => { void host.keepJob(job); } }),
      host.canSend([{ kind: host.kindOf(job.file), name: job.file }]) && button({ label: t('Use in another tool'), icon: 'wrench', onClick: () => { void host.sendJob(job); } })),
  ];
  return {
    follow,
    /** @param {Record<string, unknown>} what */
    make: async what => {
      const format = 'paper' in what ? 'pdf' : await host.choose(t('Save as a file'), FORMATS);
      if (!format) return;
      keeps = (await host.keepers(host.kindOf(`file.${format}`)).catch(() => [])).length > 0;
      await host.attempt(async () => { await follow((await host.api('write', { ...what, format })).job, t('Save as a file'), finished); });
    },
  };
}

/** @param {import('../../../web/static/shell/host.js').Host} host @param {string[]} known @param {string} now @returns {Promise<string | undefined>} the folder that somebody chose */
export async function askFolder(host, known, now) {
  const chosen = await host.choose(t('Folder'), [{ value: '', label: t('No folder') }, ...known.map(value => ({ value, label: value })), { value: '\n', label: t('New folder…'), icon: 'folder-plus' }], now);
  if (chosen !== '\n') return chosen;
  let name;
  await host.askText({ title: t('New folder'), label: t('Name'), confirm: t('Save'), maxLength: 60 }, async words => { name = words.trim(); });
  return name;
}
