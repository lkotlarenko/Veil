/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How well a schedule was kept, every single day, and all of it to take along.

import { many, t } from '../../kit/i18n.js';
import { STATES, counted, describe, moment, number, pieces, sign } from './parts.js';

/** @typedef {{ month: string } & import('./parts.js').Counts} Month */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createHistory(host) {
  const { h, fill, icon, button, days } = host;
  let medicine = 0;
  let before = '';
  let today = '';
  let pages = 1;

  const name = h('span', { class: 'any-name' });
  const pill = h('button', { type: 'button', class: 'pill', data: { first: '' }, on: { click: async () => {
    const { medicines } = await host.api('medicines');
    const chosen = await host.choose(t('Medicine'), [{ value: 0, label: t('All medicines') }, ...medicines.map((/** @type {import('./parts.js').Medicine} */ item) => ({ value: item.id, label: `${item.name} ${item.dose}`.trim(), sign: sign(host, item) }))], medicine);
    if (chosen !== undefined) host.go(chosen ? `history/${chosen}` : 'history');
  } } }, icon('pill'), name);
  const take = button({ label: t('Save or print'), icon: 'download', onClick: async () => {
    const what = await host.choose(t('Save or print'), [
      { value: 'print', label: t('Summary to print'), icon: 'printer', note: t('What you take, and how the last weeks went. For a visit at the doctor.') },
      { value: 'csv', label: t('Table'), icon: 'table', note: t('Every dose of the last year, for a program such as LibreOffice Calc') },
      { value: 'json', label: t('Everything as JSON'), icon: 'code', note: t('Every dose of the last five years, for other programs') }]);
    if (what === 'print') { host.go('summary'); return; }
    if (!what) return;
    await host.attempt(async () => {
      const file = await host.api(`export?${new URLSearchParams({ form: what, medicine: String(medicine), first: days.addMonths(today, what === 'csv' ? -12 : -59) })}`);
      await host.shareFile({ name: file.name, kind: 'text', content: new Blob([file.text], { type: what === 'csv' ? 'text/csv' : 'application/json' }) });
    });
  } });
  const numbers = h('div', { class: 'stack fill' });
  const list = h('div', { class: 'stack fill' });
  const more = button({ label: t('Show earlier days'), onClick: async () => { pages += 1; await host.attempt(async () => { list.append(...await part()); }); } });
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, pill, take), numbers, h('h2', {}, t('Every day')), list, h('div', {}, more));

  /** @param {string} label @param {string} value @param {string} note */
  const tile = (label, value, note) => h('div', { class: 'card md-tile' }, h('p', { class: 'small soft' }, label), h('p', { class: 'md-number' }, value), h('p', { class: 'small soft' }, note));
  /** @param {Month} month */
  const bar = month => {
    const track = h('span', { class: 'md-track', 'aria-hidden': 'true' }, h('span', { class: 'md-share' }));
    track.style.setProperty('--part', String((month.rate ?? 0) / 100));
    return h('li', { class: 'md-month' }, h('span', {}, days.dayText(`${month.month}-01`, { month: 'long', year: 'numeric' })), h('strong', {}, month.rate === null ? '–' : `${month.rate} %`), track, h('span', { class: 'small soft' }, counted(month)));
  };
  /** @param {import('./parts.js').Dose} dose @param {string} day */
  const row = (dose, day) => {
    const [word, mark, tone] = STATES[dose.state];
    const happened = dose.id && dose.state !== 'skipped' ? t`${word} at ${moment(host, dose.at, day)}` : word;
    return h('li', { class: 'md-dose' }, sign(host, dose), h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, `${dose.name} ${dose.dose}`.trim()),
      h('span', { class: 'soft small' }, `${pieces(dose.amount, dose.form)}${dose.slot ? t`, planned at ${days.timeText(dose.slot.slice(11))}` : ''}`),
      h('span', { class: `md-state small ${tone}` }, icon(mark), h('span', {}, happened)), dose.note && h('span', { class: 'soft small any-name' }, `“${dose.note}”`)));
  };
  /** The next days further back. */
  const part = async () => {
    /** @type {{ days: { day: string, doses: import('./parts.js').Dose[] }[], before: string }} */
    const found = await host.api(`history?${new URLSearchParams({ medicine: String(medicine), before })}`);
    before = found.before;
    more.hidden = !before;
    return found.days.map(({ day, doses }) => h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h3', {}, days.dayText(day)), day !== today && h('a', { class: 'button', href: `#/meds/day/${day}`, 'aria-label': t`Change ${days.dayText(day)}` }, t('Change'))), h('ul', { class: 'list' }, doses.map(dose => row(dose, day)))));
  };

  let run = 0;
  const load = async () => {
    const mine = run += 1;
    const [{ medicines }, found] = await Promise.all([host.api('medicines'), host.api(`numbers?medicine=${medicine}`)]);
    if (mine !== run) return;
    today = found.today;
    before = '';
    const chosen = medicines.find((/** @type {import('./parts.js').Medicine} */ item) => item.id === medicine);
    fill(name, chosen ? `${chosen.name} ${chosen.dose}`.trim() : t('All medicines'));
    const { recent } = found;
    const months = found.months.filter((/** @type {Month} */ month) => month.rate !== null || month.skipped).reverse();
    fill(numbers, h('div', { class: 'md-tiles' }, tile(t('Days in a row'), number(found.streak), t`without missing one. Longest: ${number(found.longest)}`), tile(t('Last 30 days'), recent.rate === null ? '–' : `${recent.rate} %`, counted(recent)),
      found.needed > 0 && tile(t('When needed'), number(found.needed), many(found.needed, 'time in the last year', 'times in the last year'))),
    months.length > 0 && h('section', { class: 'card stack fill' }, h('h2', {}, t('Month by month')), h('ul', { class: 'stack stack-tight fill' }, months.map(bar)), h('p', { class: 'small soft' }, t('What you left out on purpose counts neither as taken nor as missed.'))));
    const parts = [];
    for (let count = 0; count < pages && (count === 0 || before); count += 1) parts.push(...await part());
    if (mine === run) fill(list, parts.length ? parts : h('p', { class: 'soft' }, t('Nothing here yet.')));
  };
  return { element, show: rest => { const next = Number(rest) || 0; if (next !== medicine) pages = 1; medicine = next; return host.attempt(load); }, changed: () => { if (!list.contains(document.activeElement)) load().catch(() => {}); } };
}

/** One page to print. @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createSummary(host) {
  const { h, fill, button, days } = host;
  let long = '30';
  const sheet = h('article', { class: 'md-sheet stack fill' });
  const span = host.choiceField({ label: t('How far back'), options: [['30', '30 days'], ['90', '90 days'], ['365', t('A year')]], value: long, onChange: next => { long = next; void host.attempt(load); } });
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'stack fill no-print' }, span, h('div', { class: 'row' }, button({ label: t('Print'), icon: 'printer', kind: 'primary', first: true, onClick: () => { window.print(); } })), h('p', { class: 'soft small' }, t('Your browser can also save it as a PDF. Only what is on the sheet below is printed.'))), sheet);
  const load = async () => {
    /** @type {{ today: string, first: string, medicines: (import('./parts.js').Medicine & { counts: import('./parts.js').Counts & { needed: number } })[] }} */
    const found = await host.api(`sheet?days=${long}`);
    const range = `${days.dayText(found.first, { dateStyle: 'medium' })} – ${days.dayText(found.today, { dateStyle: 'medium' })}`;
    fill(sheet, h('h2', {}, t('My medicines')), h('p', { class: 'soft' }, range), found.medicines.map(medicine => h('section', { class: 'md-entry' }, h('h3', { class: 'any-name' }, `${medicine.name} ${medicine.dose}`.trim()), h('p', {}, describe(host, medicine.plan, medicine.form)),
      medicine.note && h('p', { class: 'any-name md-lines' }, medicine.note),
      h('p', { class: 'soft' }, medicine.plan.kind === 'needed' ? t`Taken ${many(medicine.counts.needed, '{n} time', '{n} times')}` : `${counted(medicine.counts)}${medicine.counts.rate === null ? '' : ` (${medicine.counts.rate} %)`}`))),
    !found.medicines.length && h('p', {}, t('Nothing is planned at the moment.')), h('p', { class: 'small soft' }, t('Written down by the person who takes them.')));
  };
  return { element, show: () => host.attempt(load) };
}
