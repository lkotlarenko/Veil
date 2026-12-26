/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Entries from other programs and for them.

import { many, number, t } from '../../kit/i18n.js';
import { accountField, KINDS, learnDigits, money, pickField } from './parts.js';

/**
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {{ name: string, rows: number, wide: number, head: number, titles: string[], sample: string[][], columns: Record<string, number>, order: string, sign: string }} Sheet
 * @typedef {{ ready: number, known: number, wrong: number, mistakes: { row: number, why: string, text: string }[], accounts: string[], categories: string[], sample: { day: string, kind: string, amount: number, payee: string, currency: string, category: string }[], created: number }} Outcome
 */

/** What a column can mean. @type {[string, string][]} */
const MEANINGS = [['', t('Leave it out')], ['day', t('Day')], ['amount', t('Amount')], ['out', t('What went out')], ['in', t('What came in')], ['payee', t('Who or what')], ['note', t('Note')], ['category', t('Category')], ['tags', t('Tags')], ['account', t('Account')], ['target', t('Target account')], ['currency', t('Currency')]];

/** @param {import('./parts.js').Host} host @param {Record<string, unknown>} choice */
export async function exportDialog(host, choice) {
  const { h, button, fill, icon } = host;
  let format = 'xlsx';
  const problem = h('p', { class: 'problem', role: 'alert' });
  let stop = () => {};
  const go = button({ label: t('Export'), icon: 'upload', kind: 'primary', first: true, onClick: async () => {
    go.disabled = true;
    fill(problem);
    try {
      const card = host.jobCard((await host.api('export', { ...choice, format })).job, job => {
        if (job.state !== 'succeeded') return host.jobProblem(job, { label: t('Close'), run: () => dialog.close() });
        return [h('h2', { class: 'row' }, icon('circle-check'), t('The file is ready')), h('div', { class: 'dialog-actions' }, keep && button({ label: t('Keep it in Veil'), icon: 'folder-input', onClick: () => host.keepJob(job) }), button({ label: t('Download'), icon: 'download', kind: 'primary', onClick: () => host.downloadJob(job) }))];
      });
      card.element.classList.remove('card');
      fill(dialog.body, card.element);
      stop = card.stop;
    } catch (error) { fill(problem, host.explain(error)); go.disabled = false; }
  } });
  const keep = (await host.keepers('table').catch(() => [])).length > 0;
  const dialog = host.openDialog({ title: t('Export entries'), content: [host.choiceField({ label: t('Format'), value: format, options: [['xlsx', t('For Excel (.xlsx)')], ['csv', t('Simple table (.csv)')]], onChange: next => { format = next; } }),
    h('p', { class: 'soft' }, t('The file for Excel also has your accounts, budgets and months. Texts in it can never run as formulas.')), problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  stop();
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View & { take: (file: InputFile) => void }} */
export function createImport(host) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  /** @type {InputFile | null} */
  let given = null;
  let stop = () => {};
  let turn = 0;

  /** Follow a task, and return its result. @param {string} path @param {Record<string, unknown>} data @param {HTMLElement} place @returns {Promise<any>} */
  const run = (path, data, place) => new Promise((resolve, reject) => {
    const mine = turn;
    host.api(path, data).then(({ job }) => {
      const card = host.jobCard(job, done => {
        if (mine !== turn) return [];
        if (done.state === 'succeeded') { queueMicrotask(() => { fill(place); resolve(done.result); }); return []; }
        return host.jobProblem(done, { label: t('Start again'), run: begin });
      });
      stop = card.stop;
      fill(place, card.element);
    }, reject);
  });
  const failed = (/** @type {unknown} */ error) => { host.toast(host.explain(error), { problem: true }); begin(); };

  // --- First, the file ---
  function begin() {
    turn += 1;
    stop();
    const place = h('div');
    /** @type {InputFile[]} */
    let files = [];
    const next = button({ label: t('Go on'), kind: 'primary', disabled: true, onClick: () => { void open(files[0]); } });
    const field = host.fileField({ kinds: ['table', 'text'], endings: ['.xlsx', '.csv', '.tsv', '.txt'], most: 1, changed: chosen => { files = chosen; next.disabled = !files.length; } });
    fill(element, h('section', { class: 'card stack fill' }, h('h2', {}, t('Choose a file')), h('p', { class: 'soft' }, t('Banks and other programs can save your entries as CSV or for Excel. Veil shows you everything before anything is written.')), field.element, h('div', { class: 'row' }, next)), place);
    void host.attempt(field.load);
  }

  /** @param {InputFile} file */
  const open = async file => {
    given = null;
    turn += 1;
    const mine = turn;
    const place = h('div');
    fill(element, place);
    try {
      const [basics, { sheets }] = await Promise.all([host.api('basics'), run('import/look', { file: file.ref }, place), host.charts()]);
      if (mine !== turn) return;
      learnDigits(basics);
      if (!basics.accounts.length) { host.toast(t('Add an account first.')); host.go('overview'); return; }
      map(file, sheets, 0, basics);
    } catch (error) { if (mine === turn) failed(error); }
  };

  // --- Then, what each column means ---
  /** @param {InputFile} file @param {Sheet[]} sheets @param {number} at @param {import('./parts.js').Basics} basics */
  const map = (file, sheets, at, basics) => {
    const sheet = sheets[at];
    /** @type {string[]} */
    const meaning = Array.from({ length: Math.min(sheet.wide, 100) }, (_, index) => Object.keys(sheet.columns).find(name => sheet.columns[name] === index) || '');
    let { order, sign } = sheet;
    let kindOfAmount = 'signed';
    const problem = h('p', { class: 'problem', role: 'alert' });
    const account = accountField(host, basics, { label: t('Which account is it?'), value: basics.accounts.find(one => !one.archived)?.id || basics.accounts[0].id });
    const orders = host.choiceField({ label: t('How days are written'), value: order, options: [['dmy', t('Day, month, year')], ['mdy', t('Month, day, year')], ['ymd', t('Year, month, day')]], onChange: next => { order = next; } });
    const signs = host.choiceField({ label: t('Sign before the cents'), value: sign, options: [[',', '1.234,50'], ['.', '1,234.50']], onChange: next => { sign = next; } });
    const turned = host.choiceField({ label: t('Expenses'), value: kindOfAmount, options: [['signed', t('Have a minus')], ['turned', t('Have no minus, as on a credit card')]], onChange: next => { kindOfAmount = next; } });
    const columns = h('ul', { class: 'fn-columns' });
    const drawColumns = () => {
      fill(columns, meaning.map((now, index) => {
        const title = sheet.titles[index] || t`Column ${index + 1}`;
        const examples = sheet.sample.map(row => row[index]).filter(Boolean).slice(0, 3);
        const field = pickField(host, { label: title, value: now, options: () => MEANINGS.map(([value, label]) => ({ value, label })), onChange: next => {
          if (next) meaning.forEach((other, where) => { if (other === next) meaning[where] = ''; }); // Each meaning only once.
          meaning[index] = next;
          drawColumns();
          /** @type {HTMLElement | null} */ (columns.children[index]?.querySelector('button'))?.focus();
        } });
        return h('li', { class: now ? 'used' : '' }, field.element, h('p', { class: 'soft small any-name' }, examples.join(' · ') || t('Empty')));
      }));
      turned.hidden = !meaning.includes('amount');
    };
    drawColumns();
    const look = async () => {
      fill(problem);
      const chosen = Object.fromEntries(meaning.flatMap((name, index) => (name ? [[name, index]] : [])));
      if (!('day' in chosen)) { fill(problem, t('Say which column has the day.')); return; }
      if (!('amount' in chosen || 'in' in chosen || 'out' in chosen)) { fill(problem, t('Say which column has the amount.')); return; }
      const plan = { file: file.ref, sheet: at, head: sheet.head, columns: chosen, order, sign, account: account.read(), turned: kindOfAmount === 'turned' };
      const place = h('div');
      const mine = turn;
      fill(element, place);
      try { const outcome = await run('import/run', { ...plan, write: false }, place); if (mine === turn) check(plan, outcome, () => { fill(element, form); }); } catch (error) { fill(element, form); fill(problem, host.explain(error)); }
    };
    const form = h('div', { class: 'stack fill' }, sheets.length > 1 && h('section', { class: 'card stack fill' }, pickField(host, { label: t('Which table?'), value: at, options: () => sheets.map((one, index) => ({ value: index, label: one.name, note: many(one.rows, '{n} row', '{n} rows') })), onChange: next => map(file, sheets, next, basics) }).element),
      h('section', { class: 'card stack fill' }, h('h2', { class: 'any-name' }, file.name), h('p', { class: 'soft' }, `${many(sheet.rows, '{n} row.', '{n} rows.')} ${t('Look whether Veil understood the columns.')}`), columns), h('section', { class: 'card stack fill' }, account.element, turned, orders, signs), problem,
      h('div', { class: 'row' }, button({ label: t('Show what happens'), kind: 'primary', onClick: look }), button({ label: t('Another file'), onClick: begin })));
    fill(element, form);
    host.focusElement(/** @type {HTMLElement} */ (form.querySelector('button')));
  };

  // --- Then, what would happen ---
  /** @param {Record<string, unknown>} plan @param {Outcome} outcome @param {() => void} back */
  const check = (plan, outcome, back) => {
    const again = host.switchField({ label: t('Bring them again'), help: t('Otherwise entries with the same day, amount and name are left out.'), checked: false });
    const go = button({ label: outcome.ready ? many(outcome.ready, 'Bring {n} entry', 'Bring {n} entries') : t('Bring them'), icon: 'download', kind: 'primary', disabled: !outcome.ready, onClick: async () => {
      const place = h('div');
      fill(element, place);
      const mine = turn;
      try { const done = /** @type {Outcome} */ (await run('import/run', { ...plan, again: again.input.checked, write: true }, place)); if (mine === turn) finished(done); } catch (error) { failed(error); }
    } });
    again.input.addEventListener('change', () => { const count = outcome.ready + (again.input.checked ? outcome.known : 0); go.disabled = !count; /** @type {HTMLElement} */ (go.querySelector('span:last-child') || go).textContent = many(count, 'Bring {n} entry', 'Bring {n} entries'); });
    const { dayText } = host.days;
    fill(element, h('section', { class: 'card stack fill' }, h('h2', { tabIndex: -1 }, t('What will happen')),
      h('p', {}, many(outcome.ready, '{n} new entry.', '{n} new entries.'), outcome.known > 0 && ` ${many(outcome.known, '{n} is there already.', '{n} are there already.')}`, outcome.wrong > 0 && ` ${many(outcome.wrong, '{n} row cannot be read.', '{n} rows cannot be read.')}`),
      outcome.sample.length > 0 && h('div', { class: 'chart-scroll fn-sample' }, h('table', {}, h('thead', {}, h('tr', {}, [t('Day'), t('Who or what'), t('Amount')].map(head => h('th', { scope: 'col' }, head)))), h('tbody', {}, outcome.sample.map(one => h('tr', {}, h('td', {}, dayText(one.day, { day: 'numeric', month: 'short', year: 'numeric' })), h('td', { class: 'any-name' }, one.payee || one.category || KINDS[one.kind]), h('td', { class: 'fn-amount' }, `${one.kind === 'in' ? '+' : '−'}${money(one.amount, one.currency)}`)))))),
      outcome.accounts.length > 0 && h('p', { class: 'any-name' }, t`New accounts: ${outcome.accounts.join(', ')}`), outcome.categories.length > 0 && h('p', { class: 'any-name' }, t`New categories: ${outcome.categories.join(', ')}`),
      outcome.mistakes.length > 0 && h('details', { open: !outcome.ready }, h('summary', {}, t`Rows that cannot be read (${number(outcome.wrong)})`), h('ul', { class: 'stack stack-tight' }, outcome.mistakes.map(one => h('li', { class: 'any-name' }, h('strong', {}, t`Row ${one.row}`), ` – ${one.why} `, h('span', { class: 'soft small' }, one.text))))),
      outcome.known > 0 && again.element), h('div', { class: 'row' }, go, button({ label: t('Back to the columns'), icon: 'arrow-left', onClick: back })));
    host.focusElement(outcome.ready ? go : /** @type {HTMLElement} */ (element.querySelector('h2')));
  };

  /** @param {Outcome} outcome */
  const finished = outcome => {
    const undo = button({ label: t('Take it back'), icon: 'undo-2', onClick: async () => {
      if (!await host.ask({ title: t('Take these entries back?'), text: t('They are deleted again. Entries with a receipt stay.'), confirm: t('Take back') })) return;
      if (await host.attempt(async () => { const { count } = await host.api('import/undo', { created: outcome.created }); host.toast(many(count, '{n} entry was deleted.', '{n} entries were deleted.')); })) begin();
    } });
    fill(element, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('circle-check'), many(outcome.ready, '{n} entry added', '{n} entries added')), h('div', { class: 'row' }, h('a', { class: 'button primary', href: '#/finances/entries', data: { first: '' } }, t('Look at them')), button({ label: t('Another file'), icon: 'download', onClick: begin }), undo)));
    host.focusElement(/** @type {HTMLElement} */ (element.querySelector('[data-first]')));
  };

  return { element, show: () => { if (given) void open(given); else begin(); }, take: file => { given = file; if (element.isConnected) void open(file); } };
}
