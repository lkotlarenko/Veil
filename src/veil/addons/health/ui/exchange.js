/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Health data from a phone or another program, and all of it as a file.

import { many, number, t } from '../../kit/i18n.js';
import { METRICS, nameOf } from './parts.js';

/** @typedef {{ source: string, whole: boolean, more: boolean, skipped: number, known: number, new: Record<string, number>, first: string, last: string, batch: number, trackers: (number | string)[], habits: (number | string)[] }} Outcome */
/** @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile */

const FORMATS = /** @type {[string, string, string][]} */ ([['csv', t('A table (CSV)'), t('For every program with tables')], ['xlsx', t('For Excel (XLSX)'), t('With a second table for your habits')], ['json', t('Everything (JSON)'), t('Also habits and cravings. Veil can read it again')]]);

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createExchange(host) {
  const { h, fill, icon, button } = host;
  const place = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, place);
  let turn = 0;
  let stop = () => {};

  /** Follow a task until it has a result. @param {string} path @param {Record<string, unknown>} data @returns {Promise<import('../../../web/static/kit/events.js').Job>} */
  const run = (path, data) => new Promise((resolve, reject) => {
    const mine = turn;
    host.api(path, data).then(({ job }) => {
      if (mine !== turn) return;
      const card = host.jobCard(job, done => {
        if (mine !== turn) return [];
        if (done.state === 'succeeded') { resolve(done); return []; }
        return host.jobProblem(done, { label: t('Start again'), run: begin });
      });
      stop = card.stop;
      fill(place, card.element);
    }, reject);
  });
  /** @param {() => Promise<void>} what */
  const guarded = async what => { const mine = turn; try { await what(); } catch (error) { if (mine === turn) { host.toast(host.explain(error), { problem: true }); begin(); } } };

  function begin() {
    turn += 1;
    stop();
    /** @type {InputFile[]} */
    let files = [];
    const next = button({ label: t('Continue'), kind: 'primary', disabled: true, onClick: () => guarded(() => look(files[0])) });
    const field = host.fileField({ kinds: ['export', 'table', 'text'], endings: ['.zip', '.xml', '.csv', '.xlsx', '.json'], most: 1, changed: chosen => { files = chosen; next.disabled = !files.length; } });
    fill(place, h('section', { class: 'card stack fill' }, h('h2', {}, t('Import data')), h('p', { class: 'soft' }, t('Veil shows you what is in the file before anything is written. The file stays on your computer.')), field.element, h('div', { class: 'row' }, next),
      h('details', { class: 'hl-more' }, h('summary', {}, t('From an iPhone')), h('ol', { class: 'stack stack-tight' }, [t('Open the Health app and tap your picture at the top.'), t('Tap “Export All Health Data”. This can take some minutes.'), t('Save the file, or send it to this computer with Drop. Then choose the .zip file here.')].map(text => h('li', {}, text)))),
      h('details', { class: 'hl-more' }, h('summary', {}, t('From Android')), h('ol', { class: 'stack stack-tight' }, [t('Open the settings of the phone and look for “Health Connect”.'), t('Under “Backup and restore” or “Manage data”, export the data.'), t('Bring the .zip file to this computer, for example with Drop, and choose it here.')].map(text => h('li', {}, text)))),
      h('details', { class: 'hl-more' }, h('summary', {}, t('From a table')), h('p', {}, t('The table needs a column with the day. Name the others after what they hold, such as “Weight (kg)”, “Water (ml)”, “Sleep” or “Mood”.')))),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Export your data')), h('p', { class: 'soft' }, t('It belongs to you. Take it to another program or to your doctor whenever you like.')), h('ul', { class: 'list' }, FORMATS.map(([format, name, about]) => h('li', {}, h('span', { class: 'grow hl-two' }, h('strong', {}, name), h('span', { class: 'soft small' }, about)), button({ label: t`Save: ${name}`, icon: 'download', iconOnly: true, onClick: () => guarded(() => save(format)) }))))));
    void host.attempt(field.load);
  }

  /** @param {string} format */
  const save = async format => {
    turn += 1;
    const job = await run('export', { format });
    const keepers = await host.keepers('text').catch(() => []);
    host.downloadJob(job);
    fill(place, h('section', { class: 'card stack fill' }, h('h2', { class: 'row', tabIndex: -1 }, icon('circle-check'), t('Your file is ready')), h('div', { class: 'row' }, button({ label: t('Save it again'), icon: 'download', onClick: () => host.downloadJob(job) }), keepers.length > 0 && button({ label: t('Keep it in Veil'), icon: 'folder-input', onClick: () => host.keepJob(job) }), button({ label: t('Back'), icon: 'arrow-left', onClick: begin }))));
    host.focusElement(/** @type {HTMLElement} */ (place.querySelector('h2')));
  };

  /** @param {Outcome} outcome */
  const contents = outcome => {
    const basics = /** @type {import('./parts.js').Basics} */ (/** @type {unknown} */ ({ trackers: [] }));
    const name = (/** @type {string} */ what) => (what === 'own' ? t('Custom trackers') : what === 'note' ? t('Notes') : nameOf(basics, what).label);
    const order = ['water', 'sleep', 'mood', 'energy', ...Object.keys(METRICS), 'own', 'note'];
    return h('ul', { class: 'list' }, order.filter(what => outcome.new[what]).map(what => h('li', {}, h('span', { class: 'grow' }, name(what)), h('strong', {}, number(outcome.new[what])))),
      outcome.habits.length > 0 && h('li', {}, h('span', { class: 'grow' }, t('Habits')), h('strong', {}, number(outcome.habits.length))));
  };

  /** @param {InputFile} file */
  const look = async file => {
    turn += 1;
    const outcome = /** @type {Outcome} */ ((await run('import', { file: file.ref, write: false })).result);
    const count = Object.values(outcome.new).reduce((all, one) => all + one, 0) + outcome.habits.length;
    const day = (/** @type {string} */ text) => host.days.dayText(text, { day: 'numeric', month: 'long', year: 'numeric' });
    const go = button({ label: t('Import everything'), icon: 'download', kind: 'primary', disabled: !count, onClick: () => guarded(() => write(file)) });
    fill(place, h('section', { class: 'card stack fill' }, h('h2', { tabIndex: -1, class: 'any-name' }, count ? t`New in “${file.name}”` : t`Nothing new in “${file.name}”`), outcome.first && h('p', {}, t`From ${day(outcome.first)} to ${day(outcome.last)}`), count > 0 && contents(outcome),
      outcome.known > 0 && h('p', { class: 'soft' }, many(outcome.known, 'One entry is there already.', '{n} entries are there already.')), outcome.skipped > 0 && h('p', { class: 'soft' }, many(outcome.skipped, 'Veil does not understand one entry and leaves it out.', 'Veil does not understand {n} entries and leaves them out.')),
      !outcome.whole && h('p', { class: 'problem' }, t('The file is damaged and breaks off. Veil found what comes before that.')), outcome.more && h('p', { class: 'problem' }, t('There is more in the file than Veil can keep. The rest is left out.')),
      h('div', { class: 'row' }, go, button({ label: t('Another file'), icon: 'arrow-left', onClick: begin }))));
    host.focusElement(count ? go : /** @type {HTMLElement} */ (place.querySelector('h2')));
  };

  /** @param {InputFile} file */
  const write = async file => {
    turn += 1;
    const outcome = /** @type {Outcome} */ ((await run('import', { file: file.ref, write: true })).result);
    const undo = button({ label: t('Take it back'), icon: 'undo-2', onClick: async () => {
      if (!await host.ask({ title: t('Undo this import?'), text: t('Everything that came from the file is deleted again, also habits and trackers that it made.'), confirm: t('Take back') })) return;
      if (await host.attempt(() => host.api('import/undo', { batch: outcome.batch, trackers: outcome.trackers, habits: outcome.habits }))) { host.toast(t('It is gone again.')); begin(); }
    } });
    fill(place, h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('circle-check'), t('Your data is here')), contents(outcome), h('div', { class: 'row' }, h('a', { class: 'button primary', href: '#/health/trends', data: { first: '' } }, t('Look at the trends')), undo, button({ label: t('Another file'), onClick: begin }))));
    host.focusElement(/** @type {HTMLElement} */ (place.querySelector('[data-first]')));
  };
  return { element, show: begin };
}
