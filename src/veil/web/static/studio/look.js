/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What Veil looks like: its colours, sizes, components and icons, to look at and to copy.

import { sliderField } from '../components/slider-field.js';
import { choose } from '../kit/choose.js';
import { copyText } from '../kit/clipboard.js';
import { ask, emptyState, toast } from '../kit/dialog.js';
import { button, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { iconList } from './icon-list.js';

/** @type {[string, string[]][]} */
const COLOURS = [
  ['Surfaces', ['surface', 'surface-raised', 'surface-sunken', 'surface-hover']], ['Text', ['text', 'text-soft', 'on-accent', 'on-danger']],
  ['Meaning', ['accent', 'accent-hover', 'accent-soft', 'good', 'warn', 'info', 'danger', 'danger-soft']], ['Lines', ['line', 'line-strong', 'focus']],
];
/** @type {[string, string, string[]][]} */
const SIZES = [
  ['Space', 'space', ['space-1', 'space-2', 'space-3', 'space-4', 'space-5', 'space-6', 'space-7']], ['Round corners', 'corner', ['radius-1', 'radius-2', 'radius-3', 'radius-round']],
  ['Text', 'letters', ['text-small', 'text-body', 'text-large', 'text-title', 'text-display']], ['Touch targets', 'space', ['tap']],
];

/** Something on the left, its name, and a click to copy. @param {string} name @param {HTMLElement} sample */
const token = (name, sample) => h('li', {}, h('button', { type: 'button', class: 'studio-token', 'aria-label': `Copy var(--${name})`, on: { click: () => { void copyText(`var(--${name})`, `var(--${name}) is copied.`); } } },
  sample, h('code', { class: 'small any-name' }, `--${name}`)));

/** @param {string} name */
function swatch(name) {
  const sample = h('span', { class: 'swatch' });
  sample.style.setProperty('--swatch', `var(--${name})`);
  return token(name, sample);
}

/** @param {string} kind @param {string} name */
function size(kind, name) {
  const sample = h('span', { class: `studio-size ${kind}` }, kind === 'letters' && 'Aa');
  sample.style.setProperty('--size', `var(--${name})`);
  return token(name, sample);
}

/** A component that works, and the line that makes it. @param {string} title @param {string} code @param {Node} sample */
const example = (title, code, sample) => h('li', { class: 'card stack fill' }, h('h3', {}, title), h('div', {}, sample),
  h('div', { class: 'studio-line' }, h('code', { class: 'studio-code any-name' }, code), button({ label: 'Copy', about: title, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void copyText(code); } })));

export function lookPart() {
  /** @type {[string, string][]} */
  const sides = [['list', 'List'], ['grid', 'Grid']];
  const examples = [
    example('Buttons', "button({ label: 'Save', icon: 'save', kind: 'primary', onClick })", h('div', { class: 'row' }, button({ label: 'Save', icon: 'save', kind: 'primary' }), button({ label: 'Open' }), button({ label: 'Later', kind: 'quiet' }), button({ label: 'Delete', kind: 'danger' }))),
    example('Text', "textField({ label: 'Name', help: 'Up to 40 letters.' })", textField({ label: 'Name', help: 'Up to 40 letters.', maxLength: 40 }).element),
    example('Number', "textField({ label: 'Pieces', type: 'number', steps: true })", textField({ label: 'Pieces', type: 'number', min: 1, max: 99, value: 3, steps: true }).element),
    example('Switch', "switchField({ label: 'Repeat', checked, onChange })", switchField({ label: 'Repeat', help: 'Starts again at the end.', checked: true }).element),
    example('Choice', "choiceField({ label: 'View', options: [['list', 'List'], ['grid', 'Grid']], value, onChange })", choiceField({ label: 'View', options: sides, value: 'list', onChange: () => {} })),
    example('Slider', "sliderField({ label: 'Speed', min: 1, max: 9, value, changed })", sliderField({ label: 'Speed', min: 1, max: 9, value: 5, usual: 5, changed: () => {} }).element),
    example('Card and list', "h('section', { class: 'card stack fill' }, h('ul', { class: 'list' }, …))", h('ul', { class: 'list' }, h('li', {}, icon('file-text'), h('div', { class: 'grow' }, h('p', {}, 'notes.txt'), h('p', { class: 'soft small' }, '4 KB')), h('span', { class: 'badge' }, 'New')), h('li', {}, icon('image'), h('p', { class: 'grow' }, 'cat.jpg')))),
    example('Progress', "h('progress', { max: 100, value: 60, 'aria-label': 'Working' })", h('progress', { max: 100, value: 60, 'aria-label': 'Example of a bar' })),
    example('Message', "toast('Saved.')", button({ label: 'Show a message', onClick: () => toast('Saved.') })),
    example('Question', "await ask({ title: 'Delete it?', text: 'This cannot be undone.', confirm: 'Delete' })", button({ label: 'Ask something', onClick: () => { void ask({ title: 'Delete it?', text: 'This is only an example. Nothing is deleted.', confirm: 'Delete' }); } })),
    example('Pick one', "await choose('Which size?', [{ value: 'a', label: 'Small', note: 'Fits a mail', icon: 'image' }])", button({ label: 'Let somebody choose', onClick: () => { void choose('Which size?', [{ value: 'a', label: 'Small', note: 'Fits a mail', icon: 'image' }, { value: 'b', label: 'Large', note: 'For printing', icon: 'maximize' }], 'a'); } })),
    example('Nothing there', "emptyState({ icon: 'inbox', title: 'Nothing here yet', text: 'Add your first one.' })", emptyState({ icon: 'inbox', title: 'Nothing here yet', text: 'Add your first one.' })),
  ];
  return { element: h('div', { class: 'stack fill' },
    h('p', {}, 'Your page gets the theme of the user by itself. Use these names instead of colours and sizes of your own, and it fits every theme with enough contrast. Choose one to copy it.'),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('palette'), 'Colours'), COLOURS.map(([title, names]) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('ul', { class: 'studio-tokens' }, names.map(swatch))))),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('ruler'), 'Sizes'), SIZES.map(([title, kind, names]) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), h('ul', { class: 'studio-tokens' }, names.map(name => size(kind, name)))))),
    h('section', { class: 'stack fill' }, h('h2', { class: 'row' }, icon('component'), 'Components'), h('p', { class: 'soft' }, 'All of them come from “host”, and work by touch, mouse, keyboard and gamepad.'), h('ul', { class: 'studio-examples' }, examples)),
    h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('shapes'), 'Icons'), h('p', { class: 'soft' }, 'From Lucide. Use the name in “icon”, or with host.icon(name).'), iconList({ pick: name => { void copyText(name, `“${name}” is copied.`); } }))) };
}
