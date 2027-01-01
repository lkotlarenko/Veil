/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The homepage, its summaries, and the shape of everything.

import { api } from '../kit/api.js';
import { attempt } from '../kit/attempt.js';
import { ask, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { createChanger, LAYOUTS } from './home-choices.js';
import { arrangeTools } from './home-tools.js';
import { barSection } from './settings-bar.js';
import { section } from './settings-parts.js';

/** @typedef {import('./home-choices.js').HomeChoices} HomeChoices */

/** The look that holds on all devices. @param {import('./home-choices.js').Shell} shell */
export function shapeCard(shell) {
  const change = createChanger(shell, () => {});
  const { home } = shell.list();
  return section(t('Layout & style'), 'shapes',
    choiceField({ label: t('Spacing'), options: [['theme', t('Match the theme')], ['compact', t('Compact')], ['balanced', t('Comfortable')], ['cozy', t('Spacious')]], value: home.density, onChange: density => { void change({ density }); } }),
    choiceField({ label: t('Corners'), options: [['theme', t('Match the theme')], ['sharp', t('Sharp')], ['rounded', t('Soft')], ['pill', t('Rounded')]], value: home.corners, onChange: corners => { void change({ corners }); } }),
    choiceField({ label: t('Card style'), options: [['theme', t('Match the theme')], ['raised', t('Elevated')], ['bordered', t('Bordered')], ['flat', t('Flat')]], value: home.surfaces, onChange: surfaces => { void change({ surfaces }); } }),
    choiceField({ label: t('Animations'), options: [['system', t('Match this device')], ['full', t('Normal')], ['subtle', t('Subtle')], ['less', t('Off')]], value: home.motion === 'system' ? prefs.motion : home.motion, onChange: motion => { setPrefs({ motion: 'system' }); void change({ motion }); } }),
    h('p', { class: 'soft small' }, t('Applies to all your devices.')));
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
    const title = textField({ label: t('Greeting text'), value: home.title, maxLength: 60, help: t('Leave this empty to use the default question.') });
    const subtitle = textField({ label: t('Subtitle'), value: home.subtitle, maxLength: 140 });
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
    return section(t('Homepage'), 'house', h('p', { class: 'soft' }, t('Applies to all your devices.')),
      choiceField({ label: t('Greeting'), options: [['question', t('A question')], ['name', t('With my name')], ['time', t('Time of day')], ['own', t('My own')], ['none', t('None')]], value: home.greeting, onChange: greeting => { words.hidden = greeting !== 'own'; void change({ greeting }); } }), words,
      choiceField({ label: t('Tools'), options: LAYOUTS, value: home.layout, onChange: layout => { void change({ layout }); } }),
      switchField({ label: t('Group by category'), help: t('When off, all tools appear in one list in your own order.'), checked: home.grouped, onChange: grouped => { void change({ grouped }); } }).element,
      switchField({ label: t('Show descriptions'), help: t('A short line below the name of each tool, in the layout “Cards” and “List”.'), checked: home.descriptions, onChange: descriptions => { void change({ descriptions }); } }).element,
      choiceField({ label: t('Background'), options: [['none', t('Plain')], ['tint', t('Soft tint')], ['dots', t('Dots')], ['lines', t('Lines')], ['squares', t('Squares')]], value: home.pattern, onChange: pattern => { void change({ pattern }); } }),
      small(t('Veil keeps the tint light enough for text to stay readable.')),
      h('div', { class: 'field' }, h('label', { class: 'label', htmlFor: 'home-start' }, t('Start page')), start),
      favourites(),
      h('details', {}, h('summary', {}, t('Order of the tools')), small(t('Move the tools with the arrows, or drag them with a mouse. Tools with a pin come first.')), tools.element));
  };
  /** The most used tools can wait for somebody, instead of the other way round. */
  const favourites = () => {
    const { element, input } = switchField({ label: t('Preload my most used tools'), help: t('The three tools that you open most load as soon as you open Veil. This needs a little more memory. It does not happen while the computer is busy.'), checked: !!list().preload,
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
    fill(side, choiceField({ label: t('Sidebar'), options: [['device', t('Set on each device')], ['names', t('Icons and names')], ['wide', t('Expanded with labels')], ['icons', t('Compact icons only')], ['auto', t('Auto')]], value: home.sidebar, onChange: sidebar => { void change({ sidebar }); } }),
      choiceField({ label: t('Place'), options: [['left', t('Left')], ['right', t('Right')], ['bottom', t('Bottom')]], value: home.bar_side, onChange: value => { void change({ bar_side: value }); } }),
      small(t('On phones and in small windows, the navigation is always at the bottom.')),
      switchField({ label: t('Hide the bar automatically'), help: t('The page gets the whole window. The bar comes back when the pointer touches the edge, with the small button in the corner, with Alt + M, or with the menu button of a gamepad.'), checked: home.bar_hide === 'auto', onChange: on => { void change({ bar_hide: on ? 'auto' : 'never' }); } }).element,
      switchField({ label: t('Show names at the bottom'), help: t('When off, a bar at the bottom only has icons, and more tools fit.'), checked: home.bar_names, onChange: on => { void change({ bar_names: on }); } }).element,
      switchField({ label: t('Show dividing lines'), checked: home.bar_lines, onChange: on => { void change({ bar_lines: on }); } }).element,
      switchField({ label: t('Show signs for news'), help: t('The small marks on tools with something new.'), checked: home.bar_signs, onChange: on => { void change({ bar_signs: on }); } }).element);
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
    fill(place, page(), section(t('At a glance'), 'gauge', h('p', { class: 'soft' }, t('Small summaries on your homepage, in the order in which you turn them on. They update when the homepage opens or something changes.')), widgets), bar.element,
      section(t('Start over'), 'rotate-ccw', h('div', { class: 'row' }, button({ label: t('Reset the homepage'), icon: 'rotate-ccw', onClick: async () => {
        if (!await ask({ title: t('Reset the homepage?'), text: t('Its look, order, pins and summaries, and your layout, animation, clock and week settings return to their defaults. Your themes and data stay.'), confirm: t('Reset') })) return;
        await change({}, '/reset');
        draw();
        toast(t('The homepage has been reset.'));
      } }))));
    drawSide();
    void drawWidgets();
  };
  bar.element.append(side);
  draw();
  return { element: place, show: () => { tools.draw(); bar.draw(); } };
}
