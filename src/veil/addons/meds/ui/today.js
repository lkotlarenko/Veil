/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The checklist of a day. One press says that something was taken, and one more takes that back.

import { many, t } from '../../kit/i18n.js';
import { STATES, askWhen, coming, moment, pieces, refill, sign } from './parts.js';

/** @typedef {{ doses: import('./parts.js').Dose[], needed: (import('./parts.js').Medicine & { last: string, again: string, count: number })[], day: string, today: string, now: string, any: boolean, next?: { at: string, names: string[] }, low: import('./parts.js').Medicine[] }} Day */

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createToday(host) {
  const { h, fill, icon, button, days } = host;
  let chosen = ''; // Empty is always the present day.
  /** What had the focus before something changed. */
  let wanted = '';

  const title = h('h2', { class: 'md-date' });
  const before = button({ label: t('Day before'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', onClick: () => turn(-1) });
  const after = button({ label: t('Next day'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => turn(1) });
  const back = button({ label: t('Back to today'), onClick: () => host.go('today') });
  const body = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, h('div', { class: 'md-days' }, before, title, after), back, body);

  /** @param {number} count */
  const turn = count => { const day = live.value()?.day; if (day) host.go(`day/${days.addDays(day, count)}`); };

  /** @param {string} key @param {Record<string, unknown>} data */
  const write = (key, data) => host.attempt(async () => {
    wanted = key;
    const { dose } = await host.api('write', data);
    await live.reload();
    host.toast(`${dose.name}: ${STATES[dose.state][0].toLowerCase()}.`);
  });
  /** @param {string} key @param {import('./parts.js').Dose} dose */
  const undo = (key, dose) => host.attempt(async () => { wanted = key; await host.api('undo', { id: dose.id }); await live.reload(); });

  /** @param {string} key @param {import('./parts.js').Dose} dose @param {Day} day */
  const more = async (key, dose, day) => {
    const chosen = await host.choose(dose.name, [
      { value: 'late', label: t('Taken at another time'), icon: 'clock' }, ...(day.day < day.today ? [{ value: 'today', label: t('Only taken today'), icon: 'calendar-check', note: t('It counts as late, and the schedule stays as it is') }] : []), { value: 'skipped', label: t('Left out'), icon: 'skip-forward', note: t('On purpose, with a reason if you like') },
      { value: 'open', label: t('About this medicine'), icon: 'info' }]);
    if (chosen === 'open') { host.go(`medicine/${dose.medicine}`); return; }
    if (chosen === 'today') {
      const time = await askWhen(host, t('When did you take it?'), day.now);
      if (time) await write(key, { medicine: dose.medicine, slot: dose.slot, state: 'late', day: day.today, time });
    }
    if (chosen === 'late') {
      const time = await askWhen(host, t('When did you take it?'), day.now, day.day === day.today ? day.now : dose.slot);
      if (time) await write(key, { medicine: dose.medicine, slot: dose.slot, state: 'late', day: day.day, time });
    }
    if (chosen === 'skipped') await host.askText({ title: t`Leave out ${dose.name}`, label: t('Reason'), help: t('You can leave this empty.'), confirm: t('Leave out'), maxLength: 300 }, async note => {
      wanted = key;
      await host.api('write', { medicine: dose.medicine, slot: dose.slot, state: 'skipped', note });
      await live.reload();
    });
  };

  /** @param {import('./parts.js').Dose} dose @param {Day} day */
  const row = (dose, day) => {
    const key = dose.slot ? `${dose.medicine}-${dose.slot}` : `entry-${dose.id}`;
    const done = !!dose.id;
    const [word, mark, tone] = STATES[dose.state];
    const happened = done && dose.state !== 'skipped' ? t`${word} at ${moment(host, dose.at, day.day)}` : word;
    const buttons = done ? button({ label: t('Undo'), icon: 'undo-2', about: dose.name, onClick: () => { void undo(key, dose); } })
      : day.day > day.today ? null : h('span', { class: 'row md-act' }, button({ label: t('Taken'), icon: 'check', kind: 'primary', about: dose.name, onClick: () => { void write(key, { medicine: dose.medicine, slot: dose.slot, state: 'taken' }); } }),
        button({ label: t('Something else'), icon: 'ellipsis', iconOnly: true, about: dose.name, onClick: () => { void more(key, dose, day); } }));
    return h('li', { class: `md-dose ${done ? 'done' : ''}`, data: { dose: key } }, sign(host, dose),
      h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, `${dose.name} ${dose.dose}`.trim()), h('span', { class: 'soft small' }, pieces(dose.amount, dose.form)),
        (done || dose.state === 'missed') && h('span', { class: `md-state small ${tone}` }, icon(mark), h('span', {}, happened)), dose.note && h('span', { class: 'soft small any-name' }, `“${dose.note}”`)), buttons);
  };

  /** All doses of one time. @param {string} time @param {import('./parts.js').Dose[]} doses @param {Day} day */
  const group = (time, doses, day) => {
    const open = doses.filter(dose => !dose.id);
    const all = open.length > 1 && day.day <= day.today && button({ label: t('All taken'), icon: 'list-checks', about: days.timeText(time), onClick: () => host.attempt(async () => {
      wanted = `${open[0].medicine}-${open[0].slot}`;
      for (const dose of open) await host.api('write', { medicine: dose.medicine, slot: dose.slot, state: 'taken' });
      await live.reload();
    }) });
    const waiting = doses.some(dose => dose.state === 'due');
    const missed = doses.some(dose => dose.state === 'missed');
    const [word, mark, tone] = !open.length ? [t('Done'), 'circle-check', 'md-good'] : missed ? [t('Missed'), 'triangle-exclamation-point', 'md-missed'] : waiting ? [t('To take now'), 'clock', 'md-due'] : [t('Later'), 'circle', 'soft'];
    return h('section', { class: `card stack stack-tight fill md-group ${waiting ? 'now' : ''}` }, h('div', { class: 'row row-apart' }, h('div', { class: 'row' }, h('h3', { class: 'md-clock' }, days.timeText(time)), h('span', { class: `md-state small ${tone}` }, icon(mark), h('span', {}, word))), all), h('ul', { class: 'list' }, doses.map(dose => row(dose, day))));
  };

  /** @param {Day['needed'][number]} medicine @param {Day} day */
  const needed = (medicine, day) => {
    const { plan } = medicine;
    if (plan.kind !== 'needed') return null;
    const early = !!medicine.again && medicine.again > day.now;
    const enough = plan.most > 0 && medicine.count >= plan.most;
    const key = `needed-${medicine.id}`;
    /** Only repeats what somebody wrote down. @param {Record<string, unknown>} data */
    const take = async data => {
      const reason = enough ? t`You noted at most ${many(plan.most, '{n} time', '{n} times')} a day, and this would be number ${medicine.count + 1}.` : early ? t`You noted at least ${many(plan.gap, '{n} hour', '{n} hours')} between two times. That is at ${moment(host, medicine.again, day.today)}.` : '';
      if (reason && !await host.ask({ title: t('Already taken?'), text: reason, confirm: t('Write it down anyway') })) return;
      await write(key, { medicine: medicine.id, state: 'taken', amount: plan.amount, ...data });
    };
    return h('li', { class: 'md-dose', data: { dose: key } }, sign(host, medicine),
      h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, `${medicine.name} ${medicine.dose}`.trim()),
        h('span', { class: 'soft small' }, medicine.last ? medicine.last.slice(0, 10) === day.today ? t`Last taken today at ${moment(host, medicine.last, day.today)}` : t`Last taken on ${moment(host, medicine.last, day.today)}` : t('Not taken so far')),
        early && h('span', { class: 'md-state small md-due' }, icon('clock'), h('span', {}, t`Your pause ends at ${moment(host, medicine.again, day.today)}`)),
        enough && h('span', { class: 'md-state small md-due' }, icon('info'), h('span', {}, t`${many(medicine.count, '{n} time', '{n} times')} today, as many as you noted`))),
      h('span', { class: 'row md-act' }, button({ label: t('Taken now'), icon: 'check', about: medicine.name, onClick: () => { void take({}); } }),
        button({ label: t('Taken at another time'), icon: 'clock', iconOnly: true, about: medicine.name, onClick: async () => { const time = await askWhen(host, t('When did you take it?'), day.now); if (time) await take({ day: day.today, time }); } })));
  };

  const live = host.live(async () => /** @type {Day} */ (await host.api(`day?day=${chosen}`)), day => {
    // Another device may have changed something while somebody goes through the list.
    const focused = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.closest('[data-dose]') : null;
    if (focused instanceof HTMLElement) wanted ||= focused.dataset.dose || '';
    const now = day.day === day.today;
    fill(title, now ? t('Today') : days.dayText(day.day));
    title.classList.toggle('today', now);
    back.hidden = now;
    const planned = day.doses.filter(dose => dose.slot);
    const extra = day.doses.filter(dose => !dose.slot);
    const done = planned.filter(dose => dose.id).length;
    /** @type {Map<string, import('./parts.js').Dose[]>} */
    const times = new Map();
    for (const dose of planned) times.set(dose.slot.slice(11), [...times.get(dose.slot.slice(11)) || [], dose]);
    if (!day.any && !day.doses.length) {
      fill(body, host.emptyState({ icon: 'pill', title: t('No medicines yet'), text: t('Add what you take, and Veil shows every day what is planned and what you took.'), action: { label: t('Add a medicine'), icon: 'plus', run: () => host.go('edit/new') } }));
      return;
    }
    fill(body,
      now && day.low.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h3', { class: 'row' }, icon('package'), t('Running low')), h('ul', { class: 'list' }, day.low.map(medicine => h('li', { class: 'md-dose', data: { dose: `low-${medicine.id}` } }, sign(host, medicine), h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, `${medicine.name} ${medicine.dose}`.trim()), h('span', { class: 'soft small' }, t`${pieces(medicine.stock || 0, medicine.form)} left`)),
        button({ label: t('Refill'), icon: 'plus', about: medicine.name, onClick: async () => { if (await refill(host, medicine)) { wanted = `low-${medicine.id}`; await live.reload(); if (!body.contains(document.activeElement)) host.focusElement(before); } } }))))),
      planned.length > 0 && h('div', { class: 'stack stack-tight fill' }, h('p', { role: 'status' }, done === planned.length ? t('Everything is ticked.') : t`${done} of ${planned.length} ticked.`), h('progress', { max: planned.length, value: done, 'aria-label': t('Ticked') })),
      [...times].map(([time, doses]) => group(time, doses, day)),
      !planned.length && h('p', { class: 'soft' }, day.day > day.today ? t('Nothing is planned for this day.') : t('Nothing was planned for this day.')),
      now && day.next && done === planned.length && h('p', { class: 'row' }, icon('calendar-clock'), h('span', { class: 'grow any-name' }, t`Next: ${coming(host, day.next.at, day.today)}`, h('br'), h('span', { class: 'soft small' }, day.next.names.join(', ')))),
      extra.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h3', { class: 'row' }, icon('list'), t('Taken when needed')), h('ul', { class: 'list' }, extra.map(dose => row(dose, day)))),
      now && day.needed.length > 0 && h('section', { class: 'card stack stack-tight fill' }, h('h3', { class: 'row' }, icon('heart-pulse'), t('When needed')), h('ul', { class: 'list' }, day.needed.map(medicine => needed(medicine, day)))));
    if (wanted) {
      const place = body.querySelector(`[data-dose="${CSS.escape(wanted)}"] .button`);
      if (place instanceof HTMLElement && !document.querySelector('dialog[open]')) host.focusElement(place);
      wanted = '';
    }
  });

  return { element, show: rest => { chosen = days.isDay(rest) ? rest : ''; return live.reload(); } };
}
