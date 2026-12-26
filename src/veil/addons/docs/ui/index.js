/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Docs. The editors are only made when somebody opens something.

import { many, t } from '../../kit/i18n.js';
import { createHome } from './home.js';
import { createMaking } from './making.js';

const ENDINGS = ['.txt', '.md', '.log', '.pdf'];

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button } = host;
  const making = createMaking(host);
  /** @type {ReturnType<typeof import('./document.js').createDocument> | null} */
  let writer = null;
  /** @type {ReturnType<typeof import('./paper.js').createPaper> | null} */
  let painter = null;
  let turn = 0;
  const leave = () => host.go('');

  /** Open files of this device or of other tools. @param {string[]} kinds */
  const choose = async kinds => {
    const pdf = kinds.length === 1;
    const go = button({ label: t('Open'), kind: 'primary', disabled: true, onClick: () => { files = field.files(); dialog.close(); } });
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let files = [];
    const field = host.fileField({ kinds, endings: ENDINGS, changed: chosen => { go.disabled = !chosen.length || field.busy(); } });
    const blank = pdf && button({ label: t('Begin with an empty page'), icon: 'file-plus', onClick: () => { dialog.close(); void host.attempt(async () => { host.go(`paper/${(await host.api('paper/new', {})).id}`); }); } });
    const dialog = host.openDialog({ title: pdf ? t('Edit a PDF') : t('Open a file'), content: [h('p', { class: 'soft' }, pdf ? t('Several PDFs become one. The files themselves are never changed.') : t('Veil makes a document of it. The file itself is never changed.')), field.element, h('div', { class: 'dialog-actions' }, blank, go)] });
    dialog.body.classList.add('fill');
    void field.load();
    await dialog.closed;
    if (files.length) await bring(files);
  };
  /** @param {import('../../../web/static/components/send-to.js').InputFile[]} files */
  const bring = files => host.attempt(async () => {
    /** @type {{ documents: number[], papers: number[] } | null} */
    let found = null;
    const { job } = await host.api('open', { files: files.map(({ ref }) => ref) });
    await making.follow(job, files.length === 1 ? files[0].name : many(files.length, '{n} file', '{n} files'), (now, close) => { found = now.result; queueMicrotask(close); return []; });
    const { documents = [], papers = [] } = /** @type {{ documents?: number[], papers?: number[] }} */ (found || {});
    if (documents.length + papers.length === 1) host.go(papers.length ? `paper/${papers[0]}` : `document/${documents[0]}`);
    else if (found) { host.go(''); await home.reload(); }
  });
  const home = createHome(host, { open: kinds => { void choose(kinds); } });
  const place = h('div', { class: 'stack fill', hidden: true });
  fill(host.root, h('div', { class: 'tool docs' }, home.element, place));

  /** @param {string} path */
  const show = async path => {
    turn += 1;
    const now = turn;
    const [, kind, id] = /^(document|paper)\/(\d{1,15}|new|open)$/.exec(path) || [];
    const same = (kind === 'document' && writer?.active()) || (kind === 'paper' && painter?.active());
    if (!same || kind !== 'document') await writer?.leave();
    if (!same || kind !== 'paper') await painter?.leave();
    if (now !== turn) return;
    const single = kind && id !== 'open';
    home.element.hidden = !!single;
    place.hidden = !single;
    if (!single) { await home.reload(); if (id === 'open') { history.replaceState(null, '', '#/docs'); void choose(['book']); } return; }
    try {
      if (kind === 'document') {
        if (!writer) {
          const [{ createDocument }, text] = await Promise.all([import('./document.js'), host.richText()]);
          writer ||= createDocument(host, text, { leave, folders: home.folders });
        }
        if (same) await writer.leave();
        if (now !== turn) return;
        fill(place, writer.element);
        await writer.open(id === 'new' ? 0 : Number(id));
        if (!home.folders().length) void home.reload();
      } else {
        if (!painter) { const { createPaper } = await import('./paper.js'); painter ||= createPaper(host, { leave, folders: home.folders }); }
        if (same) await painter.leave();
        if (now !== turn) return;
        fill(place, painter.element);
        await painter.open(Number(id));
      }
    } catch (error) { host.toast(host.explain(error), { problem: true }); leave(); }
  };
  return {
    show,
    canClose: () => !writer?.active() && !painter?.active(),
    hide: () => { void writer?.leave(); void painter?.leave(); },
    receive: files => { void bring(files); },
  };
}
