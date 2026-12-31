/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Veil looks like: its colours, sizes, components and icons, to look at and to copy.

import { sliderField } from '../components/slider-field.js';
import { choose } from '../kit/choose.js';
import { copyText } from '../kit/clipboard.js';
import { ask, emptyState, toast } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { iconList } from './icon-list.js';

/** @type {[string, string[]][]} */
const COLOURS = [
  [t('Surfaces'), ['surface', 'surface-raised', 'surface-sunken', 'surface-hover']], [t('Text'), ['text', 'text-soft', 'on-accent', 'on-danger']],
  [t('Meaning'), ['accent', 'accent-hover', 'accent-soft', 'good', 'warn', 'info', 'danger', 'danger-soft']], [t('Lines'), ['line', 'line-strong', 'focus']],
];
/** @type {[string, string, string[]][]} */
const SIZES = [
  [t('Space'), 'space', ['space-1', 'space-2', 'space-3', 'space-4', 'space-5', 'space-6', 'space-7']], [t('Round corners'), 'corner', ['radius-1', 'radius-2', 'radius-3', 'radius-round']],
  [t('Text'), 'letters', ['text-small', 'text-body', 'text-large', 'text-title', 'text-display']], [t('Touch targets'), 'space', ['tap']],
];

/** Something on the left, its name, and a click to copy. @param {string} name @param {HTMLElement} sample */
const token = (name, sample) => h('li', {}, h('button', { type: 'button', class: 'studio-token', 'aria-label': t`Copy ${`var(--${name})`}`, on: { click: () => { void copyText(`var(--${name})`, t`“${`var(--${name})`}” is copied.`); } } },
  sample, h('code', { class: 'small any-name' }, `--${name}`)));

/** @param {string} name */
function swatch(name) {
  const sample = h('span', { class: 'swatch' });
  sample.style.setProperty('--swatch', `var(--${name})`);
  return token(name, sample);
}

/** @param {string} kind @param {string} name */
function size(kind, name) {
  const sample = h('span', { class: `studio-size ${kind}` }, kind === 'letters' && t('Aa'));
  sample.style.setProperty('--size', `var(--${name})`);
  return token(name, sample);
}

/** A component that works, and the line that makes it. @param {string} title @param {string} code @param {Node} sample */
const example = (title, code, sample) => h('li', { class: 'card stack fill' }, h('h3', {}, title), h('div', {}, sample),
  h('div', { class: 'studio-line' }, h('code', { class: 'studio-code any-name' }, code), button({ label: t('Copy'), about: title, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void copyText(code); } })));

export function lookPart() {
  /** @type {[string, string][]} */
  const sides = [['list', t('List')], ['grid', t('Grid')]];
  const examples = [
    example(t('Buttons'), "button({ label: 'Save', icon: 'save', kind: 'primary', onClick })", h('div', { class: 'row' }, button({ label: t('Save'), icon: 'save', kind: 'primary' }), button({ label: t('Open') }), button({ label: t('Later'), kind: 'quiet' }), button({ label: t('Delete'), kind: 'danger' }))),
    example(t('Text'), "textField({ label: 'Name', help: 'Up to 40 letters.' })", textField({ label: t('Name'), help: t('Up to 40 letters.'), maxLength: 40 }).element),
    example(t('Number'), "textField({ label: 'Pieces', type: 'number', steps: true })", textField({ label: t('Pieces'), type: 'number', min: 1, max: 99, value: 3, steps: true }).element),
    example(t('Switch'), "switchField({ label: 'Repeat', checked, onChange })", switchField({ label: t('Repeat'), help: t('Starts again at the end.'), checked: true }).element),
    example(t('Choice'), "choiceField({ label: 'View', options: [['list', 'List'], ['grid', 'Grid']], value, onChange })", choiceField({ label: t('View'), options: sides, value: 'list', onChange: () => {} })),
    example(t('Slider'), "sliderField({ label: 'Speed', min: 1, max: 9, value, changed })", sliderField({ label: t('Speed'), min: 1, max: 9, value: 5, usual: 5, changed: () => {} }).element),
    example(t('Card and list'), "h('section', { class: 'card stack fill' }, h('ul', { class: 'list' }, …))", h('ul', { class: 'list' }, h('li', {}, icon('file-text'), h('div', { class: 'grow' }, h('p', {}, 'notes.txt'), h('p', { class: 'soft small' }, '4 KB')), h('span', { class: 'badge' }, t('New'))), h('li', {}, icon('image'), h('p', { class: 'grow' }, 'cat.jpg')))),
    example(t('Progress'), "h('progress', { max: 100, value: 60, 'aria-label': 'Working' })", h('progress', { max: 100, value: 60, 'aria-label': t('Example of a bar') })),
    example(t('Message'), "toast('Saved.')", button({ label: t('Show a message'), onClick: () => toast(t('Saved.')) })),
    example(t('Question'), "await ask({ title: 'Delete it?', text: 'This cannot be undone.', confirm: 'Delete' })", button({ label: t('Ask something'), onClick: () => { void ask({ title: t('Delete it?'), text: t('This is only an example. Nothing is deleted.'), confirm: t('Delete') }); } })),
    example(t('Pick one'), "await choose('Which size?', [{ value: 'a', label: 'Small', note: 'Fits a mail', icon: 'image' }])", button({ label: t('Let someone choose'), onClick: () => { void choose(t('Which size?'), [{ value: 'a', label: t('Small'), note: t('Fits a mail'), icon: 'image' }, { value: 'b', label: t('Large'), note: t('For printing'), icon: 'maximize' }], 'a'); } })),
    example(t('Nothing there'), "emptyState({ icon: 'inbox', title: 'Nothing here yet', text: 'Add your first one.' })", emptyState({ icon: 'inbox', title: t('Nothing here yet'), text: t('Add your first one.') })),
  ];
  return { element: h('div', { class: 'stack fill' },
    h('p', {}, t('Your page gets the theme of the user automatically. Use these names instead of colours and sizes of your own, and it fits every theme with enough contrast. Choose one to copy it.')),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('palette'), t('Colours')), COLOURS.map(([title, names]) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('ul', { class: 'studio-tokens' }, names.map(swatch))))),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('ruler'), t('Sizes')), SIZES.map(([title, kind, names]) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('ul', { class: 'studio-tokens' }, names.map(name => size(kind, name)))))),
    h('section', { class: 'stack fill' }, h('h2', { class: 'row' }, icon('component'), t('Components')), h('p', { class: 'soft' }, t('All of them come from “host”, and work by touch, mouse, keyboard and gamepad.')), h('ul', { class: 'studio-examples' }, examples)),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('shapes'), t('Icons')), h('p', { class: 'soft' }, t('From Lucide. Use the name in “icon”, or with host.icon(name).')), iconList({ pick: name => { void copyText(name, t`“${name}” is copied.`); } }))) };
}
