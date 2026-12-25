/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage, its summaries, and the shape of everything.

import { api } from '../kit/api.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { createChanger, LAYOUTS } from './home-choices.js';
import { arrangeTools } from './home-tools.js';
import { barSection } from './settings-bar.js';
import { section } from './settings-parts.js';

/** @typedef {import('./home-choices.js').HomeChoices} HomeChoices */

/** How roomy and round everything is, on all devices. @param {import('./home-choices.js').Shell} shell */
export function shapeCard(shell) {
  const change = createChanger(shell, () => {});
  const { home } = shell.list();
  return section('Shape of everything', 'shapes',
    choiceField({ label: 'Space between things', options: [['theme', 'Like the theme'], ['cozy', 'Cozy'], ['balanced', 'Balanced'], ['compact', 'Compact']], value: home.density, onChange: density => { void change({ density }); } }),
    choiceField({ label: 'Corners', options: [['theme', 'Like the theme'], ['sharp', 'Sharp'], ['rounded', 'Rounded'], ['pill', 'Very round']], value: home.corners, onChange: corners => { void change({ corners }); } }),
    h('p', { class: 'soft small' }, 'This is the same on all your devices.'));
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
    const title = textField({ label: 'Your greeting', value: home.title, maxLength: 60, help: 'Leave it empty for the usual question.' });
    const subtitle = textField({ label: 'Text below it', value: home.subtitle, maxLength: 140 });
    return h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => {
      event.preventDefault();
      void change({ title: title.input.value.trim(), subtitle: subtitle.input.value.trim() }).then(() => toast('Saved.'));
    } } }, title.element, subtitle.element, h('div', {}, button({ label: 'Save', type: 'submit' })));
  };
  const page = () => {
    const { home } = list();
    const words = h('div', { class: 'fill', hidden: home.greeting !== 'own' }, own());
    const start = h('select', { class: 'input', id: 'home-start', on: { change: () => { void change({ start: start.value }); } } },
      h('option', { value: '' }, 'Homepage'), list().addons.filter(addon => addon.has_page).map(addon => h('option', { value: addon.id }, addon.name)));
    start.value = home.start;
    return section('Homepage', 'house', h('p', { class: 'soft' }, 'This is the same on all your devices.'),
      choiceField({ label: 'Greeting', options: [['question', 'A question'], ['time', 'Time of day'], ['own', 'My own'], ['none', 'None']], value: home.greeting, onChange: greeting => { words.hidden = greeting !== 'own'; void change({ greeting }); } }), words,
      choiceField({ label: 'Tools', options: LAYOUTS, value: home.layout, onChange: layout => { void change({ layout }); } }),
      switchField({ label: 'In groups', help: 'Otherwise all tools are in one list, in your own order.', checked: home.grouped, onChange: grouped => { void change({ grouped }); } }).element,
      choiceField({ label: 'Background', options: [['none', 'Plain'], ['tint', 'A little colour'], ['dots', 'Dots'], ['lines', 'Lines'], ['squares', 'Squares']], value: home.pattern, onChange: pattern => { void change({ pattern }); } }),
      small('Veil only uses as much colour as leaves everything easy to read.'),
      h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: 'home-start' }, 'When Veil opens, begin with'), start),
      h('details', {}, h('summary', {}, 'Order of the tools'), small('Move the tools with the arrows, or drag them with a mouse. Tools with a pin come first.'), tools.element));
  };
  const side = h('div', { class: 'stack fill' });
  const drawSide = () => {
    const { home } = list();
    fill(side, choiceField({ label: 'Navigation at the side', options: [['device', 'Each device for itself'], ['names', 'Icons with names'], ['wide', 'Wide'], ['icons', 'Only icons'], ['auto', 'By size of the window']], value: home.sidebar, onChange: sidebar => { void change({ sidebar }); } }),
      small('Small windows and phones always have the navigation at the bottom.'));
  };
  const drawWidgets = async () => {
    try {
      const { all } = /** @type {{ all: import('./home.js').WidgetInfo[] }} */ (await api('/api/home/glances'));
      fill(widgets, all.map(({ id, name, icon: sign, from }) => {
        const field = switchField({ label: name, help: from === 'Veil' ? '' : `From ${from}`, checked: list().home.widgets.includes(id), onChange: on => { const now = list().home.widgets.filter(item => item !== id); void change({ widgets: on ? [...now, id] : now }); } });
        return h('div', { class: 'row fill' }, icon(sign), h('div', { class: 'grow' }, field.element));
      }));
    } catch (error) { fill(widgets, h('p', { class: 'problem' }, explain(error))); }
  };
  const draw = () => {
    fill(place, page(), section('At a glance', 'gauge', h('p', { class: 'soft' }, 'Small summaries on the homepage, in the order in which you switch them on. Veil only looks when the homepage opens or something changes.'), widgets), bar.element,
      section('Start over', 'rotate-ccw', h('div', { class: 'row' }, button({ label: 'Reset the homepage', icon: 'rotate-ccw', onClick: async () => {
        if (!await ask({ title: 'Reset the homepage?', text: 'Its look, order, pins, summaries and the shape of everything go back to normal. Your themes and data stay.', confirm: 'Reset' })) return;
        await change({}, '/reset');
        draw();
        toast('The homepage is back to normal.');
      } }))));
    drawSide();
    void drawWidgets();
  };
  bar.element.append(side);
  draw();
  return { element: place, show: () => { tools.draw(); bar.draw(); } };
}
