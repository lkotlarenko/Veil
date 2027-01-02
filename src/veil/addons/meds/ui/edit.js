/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The form for a new medicine, or for one that changed.

import { t } from '../../kit/i18n.js';
import { FORMS, face, weekdays } from './parts.js';

/** @type {Record<string, string>} */
const UNITS = { mg: 'mg', mcg: 'mcg', g: 'g', mL: 'mL', IU: t('IU'), '%': '%', pill: t('pill'), drop: t('drop') };
const OTHER = 'other';
const MOST_TIMES = 24;

/** @param {import('./parts.js').Host} host @param {() => void} leave @param {() => import('../../../web/static/components/send-to.js').InputFile[]} given a photo that came from another addon @returns {import('./parts.js').View} */
export function createEdit(host, leave, given) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });

  /** @param {{ label: string, value: number, min?: number, max?: number, step?: number, help?: string, whole?: boolean }} options */
  const count = ({ label, value, min = 0, max = 1000, step = 1, help, whole }) => {
    const field = host.textField({ label, help, type: 'number', inputMode: whole ? 'numeric' : 'decimal', steps: true, min, max, step, value });
    return { element: field.element, read: () => Number(field.input.value) };
  };

  /** @param {import('./parts.js').Medicine | null} medicine @param {string} today */
  const draw = (medicine, today) => {
    const plan = medicine?.plan;
    const usual = plan && plan.kind !== 'needed' ? { from: plan.from, until: plan.until } : { from: today, until: '' };
    const name = host.textField({ label: t('Name'), value: medicine?.name || '', maxLength: 100, first: true, autocapitalize: 'words' });
    const strength = host.textField({ label: t('Strength per unit'), type: 'number', inputMode: 'decimal', min: 0, step: 'any', value: medicine?.strength ?? '', help: t('Such as 400, as it says on the box. You can leave it empty.') });
    let unit = medicine?.unit ? (medicine.unit in UNITS ? medicine.unit : OTHER) : 'mg';
    const ownUnit = host.textField({ label: t('Unit'), value: unit === OTHER ? medicine?.unit : '', maxLength: 20 });
    const units = host.choiceField({ label: t('Unit'), options: [...Object.entries(UNITS), [OTHER, t('Other')]], value: unit, onChange: next => { unit = next; ownUnit.element.hidden = next !== OTHER; } });
    ownUnit.element.hidden = unit !== OTHER;
    let form = medicine?.form || 'tablet';
    const forms = host.choiceField({ label: t('What it is'), options: Object.entries(FORMS).map(([key, [label]]) => /** @type {[string, string]} */ ([key, label])), value: form, onChange: next => { form = next; } });
    const colour = host.colourField({ label: t('Colour'), value: medicine?.colour || 'teal' });
    const note = host.textField({ label: t('Instructions'), value: medicine?.note || '', multiline: true, maxLength: 2000, autocapitalize: 'sentences', help: t('Such as “with food”.') });

    const save = button({ label: t('Save'), type: 'submit', kind: 'primary' });
    // --- Its photo. It is sent after the rest, because a new medicine has no number before. ---
    let photo = medicine?.photo || '';
    /** What is saved so far. If only the photo fails, the next try does not add the medicine again. */
    let kept = medicine && { id: medicine.id, version: medicine.version };
    const present = h('div', { class: 'row' });
    const drawPhoto = () => fill(present, medicine && photo && [face(host, { ...medicine, photo }), h('span', { class: 'grow' }, t('This is its photo. Choose another one to replace it.')),
      button({ label: t('Remove the photo'), icon: 'x', onClick: () => { photo = ''; drawPhoto(); pictures.element.querySelector('button')?.focus(); } })]);
    const pictures = host.fileField({ kinds: ['image'], most: 1, changed: files => { present.hidden = files.length > 0; } });
    drawPhoto();
    pictures.set(given());
    void host.attempt(pictures.load);
    /** @param {number} id */
    const sendPhoto = async id => {
      const [chosen] = pictures.files();
      if (chosen) await host.api('photo', { id, file: chosen.ref });
      else if (medicine?.photo && !photo) await host.api('photo', { id });
    };

    // --- When ---
    /** @type {{ at: string, amount: number }[]} */
    let times = plan?.kind === 'times' ? plan.times.map(item => ({ ...item })) : [{ at: '08:00', amount: 1 }];
    const rows = h('ul', { class: 'stack stack-tight fill' });
    const add = button({ label: t('Add a time'), icon: 'plus', onClick: async () => {
      const at = await host.askTime({ title: t('Another time'), value: times.length ? host.days.timeOf(Math.min(1435, host.days.minutesOf(times[times.length - 1].at) + 240)) : '08:00' });
      if (!at) return;
      if (times.some(item => item.at === at)) { host.toast(t('This time is there already.'), { problem: true }); return; }
      times = [...times, { at, amount: times.at(-1)?.amount || 1 }].sort((one, other) => one.at.localeCompare(other.at));
      drawTimes();
    } });
    const drawTimes = () => {
      fill(rows, times.map((item, index) => {
        const amount = count({ label: t('How many'), value: item.amount, min: 0.25, step: 0.25 });
        amount.element.addEventListener('input', () => { item.amount = amount.read(); });
        return h('li', { class: 'md-time' }, host.timeField({ label: t`Time ${index + 1}`, value: item.at, onChange: at => { item.at = at; } }).element, amount.element,
          times.length > 1 && button({ label: t('Remove'), icon: 'x', iconOnly: true, kind: 'quiet', about: host.days.timeText(item.at), onClick: () => { times = times.filter(other => other !== item); drawTimes(); host.focusElement(add); } }));
      }));
      add.hidden = times.length >= MOST_TIMES;
    };
    drawTimes();
    const old = plan?.kind === 'times' ? plan.days : { kind: /** @type {'all'} */ ('all') };
    /** @type {string} */
    let which = old.kind;
    /** @type {Set<number>} */
    const chosen = new Set(old.kind === 'week' ? old.on : [1, 2, 3, 4, 5]);
    const long = weekdays(host, 'long');
    const week = h('div', { class: 'choice', role: 'group', 'aria-label': t('Days of the week') }, weekdays(host, 'short').map((label, index) => h('button', { type: 'button', 'aria-pressed': chosen.has(index + 1), 'aria-label': long[index], on: { click: (/** @type {MouseEvent} */ event) => {
      if (chosen.has(index + 1)) chosen.delete(index + 1); else chosen.add(index + 1);
      /** @type {HTMLElement} */ (event.currentTarget).setAttribute('aria-pressed', String(chosen.has(index + 1)));
    } } }, label)));
    const cycleOn = count({ label: t('Days with it'), value: old.kind === 'cycle' ? old.on : 1, min: 1, max: 366, whole: true });
    const cycleOff = count({ label: t('Days without it'), value: old.kind === 'cycle' ? old.off : 1, min: 1, max: 366, whole: true });
    const cycle = h('div', { class: 'stack stack-tight fill' }, h('div', { class: 'md-pair' }, cycleOn.element, cycleOff.element), h('p', { class: 'soft small' }, t('One day with it and one without means every other day. It begins on the first day below.')));
    const gapDays = count({ label: t('Interval in days'), value: old.kind === 'every' ? old.days : 5, min: 2, max: 366, whole: true });
    const preview = h('p', { class: 'soft small', role: 'status' });
    /** Whoever chooses 10 days sees at once whether these are the right ones. */
    const drawPreview = () => {
      const step = gapDays.read();
      const first = from.read();
      fill(preview, step >= 2 && step <= 366 ? t`It begins on the first day below: ${[0, 1, 2].map(index => host.days.dayText(host.days.addDays(first, index * step), { day: 'numeric', month: 'short' })).join(', ')} and so on.` : '');
    };
    gapDays.element.addEventListener('input', drawPreview);
    const everyDays = h('div', { class: 'stack stack-tight fill' }, gapDays.element, preview);
    const showDays = () => { week.hidden = which !== 'week'; cycle.hidden = which !== 'cycle'; everyDays.hidden = which !== 'every'; };
    const daysField = host.choiceField({ label: t('On which days'), options: [['all', t('Every day')], ['week', t('Certain days')], ['every', t('Every few days')], ['cycle', t('Days on and off')]], value: which, onChange: next => { which = next; showDays(); } });
    showDays();
    const fixed = h('div', { class: 'stack fill' }, rows, h('div', {}, add), daysField, week, everyDays, cycle);

    const every = count({ label: t('Interval in hours'), value: plan?.kind === 'hours' ? plan.every : 8, min: 1, max: 72, whole: true });
    const start = host.timeField({ label: t('First time'), value: plan?.kind === 'hours' ? plan.at : '08:00' });
    const hoursAmount = count({ label: t('How many'), value: plan?.kind === 'hours' ? plan.amount : 1, min: 0.25, step: 0.25 });
    const hours = h('div', { class: 'md-pair' }, every.element, start.element, hoursAmount.element);

    const needAmount = count({ label: t('How many'), value: plan?.kind === 'needed' ? plan.amount : 1, min: 0.25, step: 0.25 });
    const gap = count({ label: t('Hours between doses'), value: plan?.kind === 'needed' ? plan.gap : 0, max: 72, whole: true, help: t('0 for no pause. Veil reminds you of it when you write one down.') });
    const most = count({ label: t('Maximum per day'), value: plan?.kind === 'needed' ? plan.most : 0, max: 100, whole: true, help: t('0 for no limit.') });
    const need = h('div', { class: 'md-pair' }, needAmount.element, gap.element, most.element);

    const from = host.dayField({ label: t('First day'), value: usual.from, today, onChange: () => drawPreview() });
    drawPreview();
    const until = host.dayField({ label: t('Last day'), value: usual.until, today, clear: t('No last day'), none: t('No last day') });
    const range = h('div', { class: 'md-pair' }, from.element, until.element);
    const remind = host.switchField({ label: t('Remind me'), help: t('Notifications have to be on in the settings of Veil.'), checked: medicine?.remind ?? true });
    /** @type {string} */
    let kind = plan?.kind || 'times';
    const show = () => { fixed.hidden = kind !== 'times'; hours.hidden = kind !== 'hours'; need.hidden = kind !== 'needed'; range.hidden = remind.element.hidden = kind === 'needed'; };
    const kinds = host.choiceField({ label: t('When you take it'), options: [['times', t('At fixed times')], ['hours', t('Every few hours')], ['needed', t('When needed')]], value: kind, onChange: next => { kind = next; show(); } });
    show();

    // --- The supply ---
    const stock = count({ label: t('How many you have'), value: medicine?.stock ?? 0, max: 1000000, step: 1 });
    const low = count({ label: t('Warn me when this many are left'), value: medicine?.low || 7, max: 1000000, step: 1 });
    const supply = h('div', { class: 'md-pair even' }, stock.element, low.element);
    const counts = host.switchField({ label: t('Track remaining supply'), help: t('Every confirmed dose is subtracted.'), checked: medicine ? medicine.stock !== null : false, onChange: on => { supply.hidden = !on; } });
    supply.hidden = !counts.input.checked;

    const read = () => ({
      ...kept, name: name.input.value, strength: strength.input.value ? Number(strength.input.value) : null, unit: unit === OTHER ? ownUnit.input.value : unit,
      form, colour: colour.read(), note: note.input.value, remind: remind.input.checked, stock: counts.input.checked ? stock.read() : null, low: counts.input.checked ? low.read() : medicine?.low || 0,
      plan: kind === 'needed' ? { kind, amount: needAmount.read(), gap: gap.read(), most: most.read() }
        : kind === 'hours' ? { kind, every: every.read(), at: start.read(), amount: hoursAmount.read(), from: from.read(), until: until.read() }
          : { kind, times, days: which === 'week' ? { kind: which, on: [...chosen] } : which === 'cycle' ? { kind: which, on: cycleOn.read(), off: cycleOff.read() } : which === 'every' ? { kind: which, days: gapDays.read() } : { kind: which }, from: from.read(), until: until.read() },
    });
    const problem = h('p', { class: 'problem', role: 'alert' });
    /** @param {string} title @param {...import('../../../web/static/kit/dom.js').Child} parts */
    const part = (title, ...parts) => h('section', { class: 'card stack fill' }, h('h2', {}, title), ...parts);
    const page = h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      fill(problem, pictures.busy() ? t('The photo is still on its way. Please wait a moment.') : '');
      if (pictures.busy()) return;
      save.disabled = true;
      const here = location.hash; // Whoever went somewhere else in the meantime stays there.
      try { const { medicine: made } = await host.api('save', read()); kept = { id: made.id, version: made.version }; await sendPhoto(made.id); host.toast(t('Saved.')); if (location.hash === here) leave(); } catch (error) { fill(problem, host.explain(error)); } finally { save.disabled = false; }
    } } },
    part(t('The medicine'), name.element, h('div', { class: 'md-pair' }, strength.element, ownUnit.element), units, forms, colour.element, note.element),
    part(t('Photo'), h('p', { class: 'soft' }, t('Such as the box or the tablet, so that you recognise it. You can also paste or drop a picture here. Veil keeps a small copy.')), present, pictures.element),
    part(t('When'), kinds, fixed, hours, need, range, remind.element),
    part(t('Supply'), counts.element, supply),
    problem, h('div', { class: 'row' }, save, button({ label: t('Cancel'), onClick: leave })));
    pictures.pasteIn(page);
    fill(element, page);
  };

  return { element, show: async rest => {
    host.showLoading(element);
    try {
      if (rest === 'new') { draw(null, (await host.api('day')).today); } else {
        const { medicine, today } = await host.api(`medicine/${Number(rest) || 0}`);
        draw(medicine, today);
      }
    } catch (error) { host.toast(host.explain(error), { problem: true }); leave(); }
  } };
}
