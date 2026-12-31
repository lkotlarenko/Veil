/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All medicines, and the page of each one.

import { many, t } from '../../kit/i18n.js';
import { coming, counted, describe, face, look, moment, number, pieces, refill, sign } from './parts.js';

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createMedicines(host) {
  const { h, fill, icon, button } = host;
  const list = h('div', { class: 'stack fill' });
  let today = '';
  const element = h('div', { class: 'stack fill' }, h('div', {}, button({ label: t('Add a medicine'), icon: 'plus', kind: 'primary', onClick: () => host.go('edit/new') })), list);

  /** @param {import('./parts.js').Medicine} medicine */
  const row = medicine => h('li', { class: medicine.photo ? 'md-with-face' : '' }, medicine.photo && face(host, medicine), h('a', { class: 'md-link', href: `#/meds/medicine/${medicine.id}`, data: { medicine: medicine.id } }, !medicine.photo && sign(host, medicine),
    h('span', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, `${medicine.name} ${medicine.dose}`.trim()), h('span', { class: 'soft small' }, describe(host, medicine.plan, medicine.form)), medicine.next && h('span', { class: 'small' }, t`Next: ${coming(host, medicine.next, today)}`),
      !medicine.archived && medicine.stock !== null && h('span', { class: `small ${medicine.stock <= medicine.low ? 'md-state md-due' : 'soft'}` }, medicine.stock <= medicine.low && icon('package'), h('span', {}, t`${pieces(medicine.stock, medicine.form)} left`))),
    icon('chevron-right')));

  const live = host.live(async () => /** @type {{ medicines: import('./parts.js').Medicine[], today: string }} */ (await host.api('medicines')), ({ medicines, today: now }) => {
    today = now;
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.medicine : undefined;
    const used = medicines.filter(medicine => !medicine.archived);
    const old = medicines.filter(medicine => medicine.archived);
    fill(list, used.length > 0 && h('ul', { class: 'list card md-list' }, used.map(row)), !medicines.length && h('p', { class: 'soft' }, t('Nothing here yet.')),
      old.length > 0 && h('details', { open: !used.length }, h('summary', {}, t`No longer taken (${number(old.length)})`), h('ul', { class: 'list card md-list' }, old.map(row))));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-medicine="${focused}"]`))?.focus();
  });
  return { element, show: () => live.reload() };
}

/** @param {import('./parts.js').Host} host @returns {import('./parts.js').View} */
export function createMedicine(host) {
  const { h, fill, icon, button, days, attempt } = host;
  const element = h('div', { class: 'stack fill' });
  let id = 0;

  /** @param {import('./parts.js').Medicine} medicine */
  const photo = async medicine => {
    if (medicine.photo) {
      const what = await host.choose(t('Photo'), [{ value: 'new', label: t('Choose another photo'), icon: 'image' }, { value: 'remove', label: t('Remove the photo'), icon: 'x', danger: true }]);
      if (!what) return;
      if (what === 'remove') { await attempt(async () => { await host.api('photo', { id }); await live.reload(); }); return; }
    }
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let files = [];
    const use = button({ label: t('Use this photo'), kind: 'primary', disabled: true, onClick: () => attempt(async () => { await host.api('photo', { id, file: files[0].ref }); dialog.close(); await live.reload(); }) });
    const field = host.fileField({ kinds: ['image'], most: 1, changed: next => { files = next; use.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t('Photo of the medicine'), content: [h('p', { class: 'soft' }, t('Such as the box or the tablet, so that you recognise it. Veil keeps a small copy.')), field.element, h('div', { class: 'dialog-actions' }, use)] });
    dialog.body.classList.add('fill');
    field.pasteIn(dialog.body);
    void attempt(field.load);
  };
  /** @param {import('./parts.js').Medicine} medicine @param {boolean} archived */
  const archive = (medicine, archived) => attempt(async () => {
    await host.api('archive', { id: medicine.id, archived });
    host.toast(archived ? t`${medicine.name} is put away. Its history stays.` : t`${medicine.name} is planned again.`);
    await live.reload();
  });
  /** @param {import('./parts.js').Medicine} medicine */
  const remove = async medicine => {
    if (!await host.ask({ title: t`Delete ${medicine.name}?`, text: t('Its whole history is deleted too, and this cannot be undone. If you only stopped taking it, put it away instead.'), confirm: t('Delete') })) return;
    if (await attempt(() => host.api('delete', { id: medicine.id }))) host.go('medicines');
  };

  const live = host.live(async () => {
    /** @type {import('./parts.js').Medicine[]} */
    const medicines = (await host.api('medicines')).medicines;
    const medicine = medicines.find(item => item.id === id); // Another device may have deleted it.
    const [numbers, refills] = medicine ? await Promise.all([host.api(`numbers?medicine=${id}`), host.api(`refills/${id}`)]) : [];
    return { medicine, numbers, refills: /** @type {{ id: number, at: string, count: number, stock: number }[]} */ (refills?.refills || []) };
  }, ({ medicine, numbers, refills }) => {
    if (!medicine) { host.go('medicines'); return; }
    const focused = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.textContent : null;
    const { recent } = numbers;
    fill(element,
      h('div', { class: 'card md-about' }, medicine.photo ? h('button', { type: 'button', class: 'md-zoom', 'aria-label': t`Show the photo of ${medicine.name}`, on: { click: () => { void look(host, medicine); } } }, h('img', { class: 'md-photo private', src: host.url(`photo/${medicine.photo}`), alt: t`Photo of ${medicine.name}` })) : h('span', { class: `md-sign large tag-${medicine.colour}` }, sign(host, medicine).firstChild),
        h('div', { class: 'stack stack-tight grow' }, h('h2', { class: 'any-name' }, `${medicine.name} ${medicine.dose}`.trim()), h('p', {}, medicine.archived ? t('You no longer take this.') : describe(host, medicine.plan, medicine.form)),
          medicine.note && h('p', { class: 'soft any-name md-lines' }, medicine.note),
          medicine.next && h('p', {}, t`Next: ${coming(host, medicine.next, numbers.today)}`), !medicine.archived && !medicine.remind && medicine.plan.kind !== 'needed' && h('p', { class: 'soft small' }, t('There are no reminders for it.')))),
      h('div', { class: 'row' }, button({ label: t('Change'), icon: 'pencil', kind: 'primary', first: true, onClick: () => host.go(`edit/${id}`) }), button({ label: medicine.photo ? t('Photo') : t('Add a photo'), icon: 'image', onClick: () => { void photo(medicine); } }),
        host.canShare && button({ label: t('Share with someone'), icon: 'share-2', onClick: () => host.share('medicine', id, medicine.name) }),
        button(medicine.archived ? { label: t('Take it again'), icon: 'rotate-ccw', onClick: () => archive(medicine, false) } : { label: t('Archive'), icon: 'archive', onClick: () => archive(medicine, true) }), button({ label: t('Delete'), icon: 'x', kind: 'danger', onClick: () => { void remove(medicine); } })),
      !medicine.archived && h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h3', { class: 'row' }, icon('package'), t('Supply')), button({ label: t('Refill'), icon: 'plus', onClick: async () => { if (await refill(host, medicine)) await live.reload(); } })),
        medicine.stock === null ? h('p', { class: 'soft' }, t('Not counted. After a refill, Veil counts down with every confirmed dose.'))
          : h('p', {}, h('strong', {}, t`${pieces(medicine.stock, medicine.form)} left.`), ' ', medicine.stock <= medicine.low ? t('It is time to get more.') : medicine.empty ? t`They reach ${number(medicine.low)} on ${days.dayText(medicine.empty)}.` : ''),
        refills.length > 0 && h('details', {}, h('summary', {}, t`Refills (${number(refills.length)})`), h('ul', { class: 'list' }, refills.map((one, index) => h('li', {}, h('span', { class: 'grow stack stack-none' }, h('strong', {}, `+${pieces(one.count, medicine.form)}`), h('span', { class: 'soft small' }, `${days.dayText(one.at.slice(0, 10), { day: 'numeric', month: 'long', year: 'numeric' })}, ${t`${pieces(one.stock, medicine.form)} afterwards`}`)),
          index === 0 && button({ label: t('Take back'), icon: 'undo-2', kind: 'quiet', about: t`the refill of ${moment(host, one.at, '')}`, onClick: () => attempt(async () => { await host.api('refill/undo', { id: one.id }); await live.reload(); }) })))))),
      h('section', { class: 'card stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h3', { class: 'row' }, icon('chart-column'), t('The last 30 days')), h('a', { class: 'button', href: `#/meds/history/${id}` }, t('History'))),
        medicine.plan.kind === 'needed' ? h('p', {}, t`Taken ${many(numbers.needed, '{n} time', '{n} times')} in the last year.`) : h('p', {}, recent.rate !== null && h('strong', {}, `${recent.rate} %. `), counted(recent), numbers.streak > 0 && t`. ${many(numbers.streak, '{n} day', '{n} days')} in a row without missing one.`)));
    if (focused) [...element.querySelectorAll('button')].find(item => item.textContent === focused)?.focus({ preventScroll: true });
  });
  return { element, show: rest => { id = Number(rest) || 0; return live.reload(); } };
}
