/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage, its summaries, and the shape of everything.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { createChanger, LAYOUTS } from './home-choices.js';
import { arrangeTools } from './home-tools.js';
import { barSection } from './settings-bar.js';
import { section } from './settings-parts.js';

/** @typedef {import('./home-choices.js').HomeChoices} HomeChoices */

/** How roomy and round everything is, on all devices. @param {import('./home-choices.js').Shell} shell */
export function shapeCard(shell) {
  const change = createChanger(shell, () => {});
  const { home } = shell.list();
  return section(t('Shape of everything'), 'shapes',
    choiceField({ label: t('Space between things'), options: [['theme', t('Like the theme')], ['cozy', t('Cozy')], ['balanced', t('Balanced')], ['compact', t('Compact')]], value: home.density, onChange: density => { void change({ density }); } }),
    choiceField({ label: t('Corners'), options: [['theme', t('Like the theme')], ['sharp', t('Sharp')], ['rounded', t('Rounded')], ['pill', t('Very round')]], value: home.corners, onChange: corners => { void change({ corners }); } }),
    h('p', { class: 'soft small' }, t('This is the same on all your devices.')));
}

/** The homepage and the bar. @param {import('./home-choices.js').Shell} shell @returns {import('./settings.js').Part} */
export function navigationPart(shell) {
  const { list } = shell;
  const small = (/** @type {string} */ text) => h('p', { class: 'soft small' }, text);
  const change = createChanger(shell, () => {});
  const tools = arrangeTools(shell);
  const place = h('div', { class: 'settings-part' });
  const widgets = h('div', { class: 'stack fill' });
  const bar = barSection(list, shell.use);

  const own = () => {
    const { home } = list();
    const title = textField({ label: t('Your greeting'), value: home.title, maxLength: 60, help: t('Leave it empty for the usual question.') });
    const subtitle = textField({ label: t('Text below it'), value: home.subtitle, maxLength: 140 });
    return h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => {
      event.preventDefault();
      void change({ title: title.input.value.trim(), subtitle: subtitle.input.value.trim() }).then(() => toast(t('Saved.')));
    } } }, title.element, subtitle.element, h('div', {}, button({ label: t('Save'), type: 'submit' })));
  };
  const page = () => {
    const { home } = list();
    const words = h('div', { class: 'fill', hidden: home.greeting !== 'own' }, own());
    const start = h('select', { class: 'input', id: 'home-start', on: { change: () => { void change({ start: start.value }); } } },
      h('option', { value: '' }, t('Homepage')), list().addons.filter(addon => addon.has_page).map(addon => h('option', { value: addon.id }, addon.name)));
    start.value = home.start;
    return section(t('Homepage'), 'house', h('p', { class: 'soft' }, t('This is the same on all your devices.')),
      choiceField({ label: t('Greeting'), options: [['question', t('A question')], ['name', t('With my name')], ['time', t('Time of day')], ['own', t('My own')], ['none', t('None')]], value: home.greeting, onChange: greeting => { words.hidden = greeting !== 'own'; void change({ greeting }); } }), words,
      choiceField({ label: t('Tools'), options: LAYOUTS, value: home.layout, onChange: layout => { void change({ layout }); } }),
      switchField({ label: t('In groups'), help: t('Otherwise all tools are in one list, in your own order.'), checked: home.grouped, onChange: grouped => { void change({ grouped }); } }).element,
      choiceField({ label: t('Background'), options: [['none', t('Plain')], ['tint', t('A little colour')], ['dots', t('Dots')], ['lines', t('Lines')], ['squares', t('Squares')]], value: home.pattern, onChange: pattern => { void change({ pattern }); } }),
      small(t('Veil only uses as much colour as leaves everything easy to read.')),
      h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: 'home-start' }, t('When Veil opens, begin with')), start),
      favourites(),
      h('details', {}, h('summary', {}, t('Order of the tools')), small(t('Move the tools with the arrows, or drag them with a mouse. Tools with a pin come first.')), tools.element));
  };
  /** The most used tools can wait for somebody, instead of the other way round. */
  const favourites = () => {
    const { element, input } = switchField({ label: t('Get my favourite tools ready'), help: t('The three tools that you open most load as soon as you open Veil. This needs a little more memory. It does not happen while the computer is busy.'), checked: !!list().preload,
      onChange: enabled => { void attempt(async () => {
        try {
          const { favourites: names } = await api('/api/addons/preload', { enabled });
          shell.use({ ...list(), preload: enabled });
          if (enabled) toast(names.length ? t`Next time, these are ready: ${names.join(', ')}.` : t('Veil first has to learn which tools you open most.'));
        } catch (error) { input.checked = !enabled; throw error; }
      }); } });
    return element;
  };
  const side = h('div', { class: 'stack fill' });
  const drawSide = () => {
    const { home } = list();
    fill(side, choiceField({ label: t('Navigation at the side'), options: [['device', t('Each device for itself')], ['names', t('Icons with names')], ['wide', t('Wide')], ['icons', t('Only icons')], ['auto', t('Depending on the size of the window')]], value: home.sidebar, onChange: sidebar => { void change({ sidebar }); } }),
      small(t('Small windows and phones always have the navigation at the bottom.')));
  };
  const drawWidgets = async () => {
    try {
      const { all } = /** @type {{ all: import('./home.js').WidgetInfo[] }} */ (await api('/api/home/glances'));
      fill(widgets, all.map(({ id, name, icon: sign, from }) => {
        const field = switchField({ label: name, help: from === 'Veil' ? '' : t`From ${from}`, checked: list().home.widgets.includes(id), onChange: on => { const now = list().home.widgets.filter(item => item !== id); void change({ widgets: on ? [...now, id] : now }); } });
        return h('div', { class: 'row fill' }, icon(sign), h('div', { class: 'grow' }, field.element));
      }));
    } catch (error) { fill(widgets, h('p', { class: 'problem' }, explain(error))); }
  };
  const draw = () => {
    fill(place, page(), section(t('At a glance'), 'gauge', h('p', { class: 'soft' }, t('Small summaries on the homepage, in the order in which you switch them on. Veil only looks when the homepage opens or something changes.')), widgets), bar.element,
      section(t('Start over'), 'rotate-ccw', h('div', { class: 'row' }, button({ label: t('Reset the homepage'), icon: 'rotate-ccw', onClick: async () => {
        if (!await ask({ title: t('Reset the homepage?'), text: t('Its look, order, pins, summaries and the shape of everything go back to normal. Your themes and data stay.'), confirm: t('Reset') })) return;
        await change({}, '/reset');
        draw();
        toast(t('The homepage is back to normal.'));
      } }))));
    drawSide();
    void drawWidgets();
  };
  bar.element.append(side);
  draw();
  return { element: place, show: () => { tools.draw(); bar.draw(); } };
}
