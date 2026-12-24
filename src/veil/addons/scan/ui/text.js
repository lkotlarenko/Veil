/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The text of a document: choose the languages, let the computer read the pages, and use what it found.

/**
 * @typedef {import('./document.js').State} State
 * @typedef {{ id: number, number: number, old: boolean, text: string }} PageText
 * @typedef {{ languages: { id: string, name: string, suits: string[] }[], chosen: string[], most: number, keepers: { id: string, name: string }[] }} Known
 */

const REASON = 'Reading text needs a free program and the languages of your papers. Everything is read on this computer.';

/** @param {number} count */
const pagesText = count => `${count} ${count === 1 ? 'page' : 'pages'}`;

/** @param {import('../../../web/static/shell/host.js').Host} host @param {{ state: () => State | null, searchable: () => Promise<void>, fileName: (ending: string) => string }} desk */
export function createText(host, { state, searchable, fileName }) {
  const { h, fill, button } = host;
  /** @type {PageText[]} */
  let texts = [];
  let shown = '';
  let following = '';
  let stop = () => {};

  const heading = h('h2', { tabIndex: -1 }, 'Text');
  const status = h('p', { class: 'soft', role: 'status' });
  const progress = h('div', { class: 'stack fill' });
  const pages = h('div', { class: 'scan-text stack fill', tabIndex: 0, role: 'region', 'aria-label': 'Text of the pages', hidden: true });
  const all = () => texts.map(({ text }) => text).filter(Boolean).join('\n\n');
  const start = button({ label: 'Recognise text', icon: 'scan-text', onClick: () => host.attempt(openStart) });
  const copy = button({ label: 'Copy', icon: 'copy', onClick: () => host.copyText(all(), 'The text was copied.') });
  const save = button({ label: 'Download .txt', icon: 'download', onClick: () => host.saveFile(fileName('txt'), new Blob([all(), '\n'], { type: 'text/plain' })) });
  const pdf = button({ label: 'Searchable PDF', icon: 'search', onClick: async () => { pdf.disabled = true; await searchable(); pdf.disabled = false; } });
  const use = button({ label: 'Use the text', icon: 'send', onClick: () => host.shareFile({ name: fileName('txt'), kind: 'text', content: new Blob([all(), '\n'], { type: 'text/plain' }) }) });
  const cards = button({ label: 'Make cards', icon: 'layers', onClick: () => host.attempt(openCards) });
  const actions = h('div', { class: 'row', hidden: true }, copy, save, pdf, use, cards);
  const element = h('section', { class: 'card stack fill', hidden: true }, h('div', { class: 'row row-apart' }, heading, status), progress, pages, h('div', { class: 'row' }, start), actions);

  /** @param {State} now */
  const say = now => {
    const [ready, old] = ['ready', 'old'].map(what => now.pages.filter(page => page.text === what).length);
    fill(status, !ready && !old ? 'Turn the pages into text that you can search and copy.'
      : [ready === now.pages.length ? '' : `${ready} of ${pagesText(now.pages.length)} read.`, old ? `${pagesText(old)} changed since then. Recognise the text again.` : ''].filter(Boolean).join(' '));
  };

  /** Show what is there. Only loads the texts again if they changed. @param {State} now */
  const show = async now => {
    element.hidden = !now.pages.length;
    say(now);
    follow();
    const key = JSON.stringify([now.document.id, now.pages.map(page => [page.id, page.text, page.read])]);
    if (key === shown) return;
    shown = key;
    /** @type {PageText[]} */
    const found = [];
    if (now.pages.some(page => page.text)) {
      for (let from = 0; typeof from === 'number';) {
        const part = await host.api(`text?id=${now.document.id}&from=${from}`);
        found.push(...part.pages);
        from = part.next;
      }
    }
    if (state()?.document.id !== now.document.id) return;
    texts = found;
    const some = texts.some(({ text }) => text);
    pages.hidden = !texts.length;
    actions.hidden = !some;
    fill(pages, texts.map(({ id, number, old, text }) => h('section', { class: 'stack stack-tight fill', data: { item: `document/${now.document.id}/${id}` } },
      h('h3', {}, `Page ${number}`, old && h('span', { class: 'soft small' }, ' · before the last change')),
      h('p', { class: `private scan-words${text ? '' : ' soft'}`, dir: 'auto' }, text || 'No text was found on this page.'))));
  };

  /** Show the task that reads this document, also if another device started it. */
  const follow = () => {
    const job = host.runningJob('recognise');
    if (job && job.id !== following) watch(job);
  };
  /** @param {import('../../../web/static/kit/events.js').Job} job */
  const watch = job => {
    stop();
    following = job.id;
    const card = host.jobCard(job, now => { queueMicrotask(() => ended(now)); return []; });
    stop = card.stop;
    fill(progress, card.element);
    start.disabled = true;
  };
  /** @param {import('../../../web/static/kit/events.js').Job} job */
  const ended = job => {
    stop();
    stop = () => {};
    start.disabled = false;
    fill(progress, job.state === 'failed' && h('div', { class: 'stack fill' }, host.jobProblem(job, { label: 'Close', run: () => { fill(progress); start.focus(); } })));
    if (document.activeElement === document.body) heading.focus(); // The button to stop is gone.
    const { failed = 0, empty = 0, done = 0 } = /** @type {Record<string, number>} */ (job.result || {});
    if (job.state === 'cancelled') host.toast('Stopped. The text of the pages before stays.');
    else if (failed) host.toast(`${pagesText(failed)} could not be read. The others are done.`);
    else if (done && empty === done) host.toast('No text was found. Check that the page is upright and that the languages fit.');
  };

  /** Choose languages and pages. */
  const openStart = async () => {
    const now = state();
    if (!now) return;
    const setup = await host.setupCard(REASON, () => { dialog.close(); void host.attempt(openStart); }, ['tesseract']);
    const dialog = host.openDialog({ title: 'Recognise text', content: [setup || h('p', { class: 'soft' }, 'Loading …')] });
    dialog.body.classList.add('fill');
    if (setup) return;
    /** @type {Known} */
    let known;
    try { known = await host.api('languages'); } catch (error) { dialog.close(); throw error; }
    const wishes = navigator.languages.map(name => name.toLowerCase());
    const suit = known.languages.filter(({ suits }) => suits.some(name => wishes.some(wish => wish === name || wish.startsWith(`${name}-`))));
    let languages = (known.chosen.length ? known.chosen : (suit.length ? suit : known.languages).slice(0, 1).map(({ id }) => id)).slice(0, known.most);
    const missing = now.pages.filter(page => page.text !== 'ready');
    let which = missing.length && missing.length < now.pages.length ? 'missing' : 'all';
    /** @type {string[]} */
    let picked = [];
    const hint = h('p', { class: 'soft small', role: 'status' });
    const go = button({ label: 'Start', icon: 'scan-text', kind: 'primary', onClick: async () => {
      go.disabled = true;
      const wanted = which === 'all' ? null : which === 'missing' ? missing.map(page => page.id) : picked.map(Number);
      const worked = await host.attempt(async () => { const { job } = await host.api('recognise', { id: now.document.id, languages, pages: wanted }); dialog.close(); watch(job); });
      if (worked) heading.focus(); else go.disabled = false;
    } });
    const draw = () => {
      go.disabled = !languages.length || languages.length > known.most || (which === 'some' && !picked.length);
      fill(hint, languages.length > known.most ? `Choose up to ${known.most} languages at once.` : !languages.length ? 'Choose at least one language.' : go.disabled ? 'Choose at least one page.' : 'Only choose languages that are on the pages. More of them take longer.');
    };
    const numbers = h('div', { class: 'fill', hidden: true }, host.manyField({ label: 'Which ones', options: now.pages.map((page, at) => ({ value: String(page.id), label: `Page ${at + 1}` })), chosen: [], onChange: ids => { picked = ids; draw(); } }));
    /** @type {[string, string][]} */
    const ways = [['all', 'All'], ...(missing.length && missing.length < now.pages.length ? [/** @type {[string, string]} */ (['missing', 'New and changed'])] : []), ['some', 'Choose']];
    draw();
    fill(dialog.body,
      host.manyField({ label: 'Languages on the pages', first: true, options: known.languages.map(({ id, name }) => ({ value: id, label: name })), chosen: languages, onChange: ids => { languages = ids; draw(); } }),
      now.pages.length > 1 && [host.choiceField({ label: 'Pages', options: ways, value: which, onChange: value => { which = value; numbers.hidden = value !== 'some'; draw(); } }), numbers],
      hint, h('p', { class: 'small' }, h('a', { href: '#/settings/advanced', on: { click: () => dialog.close() } }, 'Set up more languages')), h('div', { class: 'dialog-actions' }, go));
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('[data-first]'))?.focus();
  };

  /** Turn the text into cards for learning. */
  const openCards = async () => {
    const now = state();
    const { keepers } = /** @type {Known} */ (await host.api('languages'));
    if (!now) return;
    if (!keepers.length) { host.toast('Switch on an addon for cards in the settings first.'); return; }
    const pairs = texts.some(({ text }) => /\S\s*(=|\t| [-–—] )\s*\S/.test(text));
    const chosen = await host.choose('Make cards', keepers.flatMap(keeper => [
      ...(pairs ? [{ value: { keeper, pairs: true }, icon: 'layers', label: `One card for each line, in ${keeper.name}`, note: 'For lists of words such as “casa = house”.' }] : []),
      { value: { keeper, pairs: false }, icon: 'file-text', label: `One card for each page, in ${keeper.name}`, note: 'The number of the page is on the front, its text on the back.' },
    ]));
    if (!chosen) return;
    const done = await host.api('cards', { id: now.document.id, to: chosen.keeper.id, pairs: chosen.pairs });
    const old = done.changed + done.same + done.own;
    host.toast(`${done.added} new ${done.added === 1 ? 'card' : 'cards'} in ${chosen.keeper.name}.${old ? ` ${old} ${old === 1 ? 'was' : 'were'} there already.` : ''}`);
  };

  return { element, show, leave: () => { stop(); stop = () => {}; following = ''; shown = ''; texts = []; fill(progress); fill(pages); pages.hidden = actions.hidden = true; start.disabled = false; } };
}
