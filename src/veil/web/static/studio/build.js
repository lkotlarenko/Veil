/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Plan an addon with fields and switches, see what others will see, and take the first files home.

import { attempt } from '../kit/attempt.js';
import { api } from '../kit/api.js';
import { copyText, saveFile } from '../kit/clipboard.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { choiceField, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { tagInput } from '../kit/tags.js';
import { confirmInstall } from '../shell/stranger.js';
import { askField, KINDS } from './field.js';
import { iconList } from './icon-list.js';
import { idOf, keepPlan, manifestOf, readPlan } from './plan.js';

/** @typedef {import('./plan.js').About} About */
/** @typedef {{ problem: string, addon: import('../shell/stranger.js').Offer | null, files: { name: string, text: string }[] }} Answer */

const PAUSE = 250;
const MOST = { fields: 29, widgets: 5 };
const FILES = { image: t('Pictures'), video: t('Videos'), audio: t('Sound'), text: t('Texts'), deck: t('Cards'), book: t('Books'), subtitle: t('Subtitles') };
const BUTTONS = { west: t('X, or the left one'), north: t('Y, or the upper one'), l2: t('Left trigger'), r2: t('Right trigger') };

/** @param {About} about */
export function buildPart(about) {
  const plan = readPlan();
  let timer = 0;
  let asked = 0;
  /** @type {Answer | null} */
  let answer = null;

  const state = h('p', { class: 'row', role: 'status' });
  const shown = h('div', { class: 'stack fill' });
  const look = button({ label: t('See the question'), icon: 'eye', onClick: () => { if (answer?.addon) void confirmInstall(answer.addon).then(agreed => { if (agreed) toast(t('This was only a preview. Nothing is installed.')); }); } });
  const load = button({ label: t('Download the first files'), icon: 'download', kind: 'primary', onClick: () => { void attempt(async () => {
    load.disabled = true;
    try {
      const { name, data } = await api('/api/studio/starter', { manifest: manifestOf(plan, about) });
      saveFile(name, new Blob([Uint8Array.from(atob(data), letter => letter.charCodeAt(0))], { type: 'application/zip' }));
    } finally { load.disabled = !answer?.addon; }
  }); } });

  /** What is still empty, in words for people. */
  const missing = () => (!plan.name ? t('Give your addon a name.') : !plan.description ? t('Say in one sentence what it does.') : !plan.author ? t('Write your name, so that people know who made it.') : !plan.license ? t('Say what others may do with it, such as MIT.')
    : plan.rights.includes('network') && !plan.hosts.length ? t('Name at least one server that it may ask.') : '');

  /** Ask the computer what it thinks, a moment after the last change. A late answer never replaces a newer one. */
  function changed() {
    keepPlan(plan);
    look.disabled = true;
    load.disabled = true;
    clearTimeout(timer);
    asked += 1;
    const mine = asked;
    const gap = missing();
    if (gap) { show({ problem: gap, addon: null, files: [] }); return; }
    timer = setTimeout(async () => {
      /** @type {Answer} */
      let next;
      try { next = await api('/api/studio/check', { manifest: manifestOf(plan, about) }); } catch (error) { next = { problem: explain(error), addon: null, files: [] }; }
      if (mine === asked) show(next);
    }, PAUSE);
  }

  /** @param {Answer} next */
  function show(next) {
    answer = next;
    look.disabled = !next.addon;
    load.disabled = !next.addon;
    fill(state, icon(next.problem ? 'info' : 'circle-check'), h('span', { class: 'grow any-name' }, next.problem || t('Everything fits. The first files are a complete addon that works right away.')));
    const open = [...shown.querySelectorAll('details[open]')].map(item => /** @type {HTMLElement} */ (item).dataset.file);
    const files = next.files.length ? next.files : [{ name: 'veil-addon.json', text: `${JSON.stringify(manifestOf(plan, about), null, 2)}\n` }];
    const main = files.findIndex(file => file.name === 'veil-addon.json');
    fill(shown, [files[main], ...files.filter((_, index) => index !== main)].map(({ name, text }, index) => h('details', { data: { file: name }, open: index ? open.includes(name) : !shown.childElementCount || open.includes(name) }, h('summary', {}, h('span', { class: 'any-name' }, name)),
      h('div', { class: 'md-code' }, h('pre', { tabIndex: 0, 'aria-label': t`Content of ${name}` }, h('code', { class: 'studio-code' }, text)), button({ label: t('Copy'), about: name, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void copyText(text); } })))));
  }

  // --- About ---
  /** @param {'name' | 'author' | 'description' | 'license' | 'homepage' | 'takes'} key @param {Record<string, any> & { label: string }} options */
  const text = (key, options) => {
    const field = textField({ value: plan[key], ...options, on: { input: () => { plan[key] = field.input.value.trim(); id.input.placeholder = idOf({ ...plan, id: '' }); changed(); } } });
    return field.element;
  };
  const id = textField({ label: 'Id', value: plan.id, maxLength: 28, placeholder: idOf({ ...plan, id: '' }), help: t('For the computer. Small letters, digits and “-”. It never changes. Leave it empty to use the name.'), on: { input: () => { plan.id = id.input.value.trim(); changed(); } } });
  const sign = h('span', { class: 'row' });
  const drawSign = () => fill(sign, icon(plan.icon, 'icon-large'), h('span', { class: 'any-name' }, plan.icon));
  drawSign();
  const pickIcon = button({ label: t('Choose an icon'), icon: 'shapes', onClick: () => {
    const dialog = openDialog({ title: t('Choose an icon'), className: 'large', content: [iconList({ chosen: plan.icon, pick: name => { plan.icon = name; drawSign(); changed(); dialog.close(); } })] });
    dialog.body.classList.add('fill');
  } });
  const aboutCard = h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('info'), t('About your addon')),
    text('name', { label: t('Name'), maxLength: 40, first: true }), text('description', { label: t('What it does'), maxLength: 200, help: t('One calm sentence.') }), text('author', { label: t('Your name'), maxLength: 80, help: t('People see it before they install the addon.') }),
    h('div', { class: 'field' }, h('span', { class: 'label' }, t('Icon')), h('div', { class: 'row' }, sign, pickIcon)),
    choiceField({ label: t('Group on the homepage'), options: Object.entries(about.categories), value: plan.category, onChange: value => { plan.category = value; changed(); } }),
    h('details', {}, h('summary', {}, t('Id, licence and website')), h('div', { class: 'stack fill' }, id.element, text('license', { label: t('Licence'), maxLength: 60, help: t('What others may do with it, such as MIT or AGPL-3.0-or-later.') }), text('homepage', { label: t('Website'), maxLength: 300, inputMode: 'url', placeholder: 'https://' }))));

  // --- Rights ---
  const hosts = tagInput({ label: t('Servers that it may ask'), placeholder: 'api.example.org', onChange: tags => { plan.hosts = tags; changed(); } });
  hosts.set(plan.hosts, true);
  hosts.input.addEventListener('change', () => hosts.take());
  hosts.input.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); hosts.take(); } });
  /** @param {'offers' | 'kinds'} key @param {string} label */
  const kindsOf = (key, label) => h('div', { class: 'field wide' }, h('span', { class: 'label' }, label), h('div', { class: 'chips', role: 'group', 'aria-label': label }, about.kinds.map(kind => {
    const chip = h('button', { type: 'button', class: `chip ${plan[key].includes(kind) ? 'chosen' : ''}`, 'aria-pressed': plan[key].includes(kind), on: { click: () => {
      plan[key] = plan[key].includes(kind) ? plan[key].filter(item => item !== kind) : [...plan[key], kind];
      const on = plan[key].includes(kind);
      chip.setAttribute('aria-pressed', String(on));
      chip.classList.toggle('chosen', on);
      changed();
    } } }, FILES[/** @type {keyof typeof FILES} */ (kind)] || kind);
    return chip;
  })));
  /** What a right needs to know, below its switch. @type {Record<string, HTMLElement>} */
  const more = {
    network: h('div', { class: 'stack fill' }, h('div', { class: 'field' }, h('span', { class: 'label' }, t('Servers that it may ask')), hosts.element, h('p', { class: 'soft small' }, t('Press Enter after each one. *.example.org stands for every name below it.')))),
    offer_files: kindsOf('offers', t('Which kinds')),
    input_files: h('div', { class: 'stack fill' }, text('takes', { label: t('Button in other tools'), maxLength: 30, placeholder: t('Count words'), help: t('Lets other tools send files to it. Leave it empty if you do not need that.') }), kindsOf('kinds', t('Files from there'))),
  };
  /** What a right cannot do without. @type {Record<string, string[]>} */
  const needs = { offer_files: ['library'], keep_files: ['library'], resolve_links: ['network'], captions: ['input_files'], speech: ['input_files'], read_text: ['input_files'] };
  /** These only work with a program. */
  const inside = ['programs', 'tools', 'speech', 'read_text', 'own_times', 'resolve_links'];
  const program = switchField({ label: t('With a program'), checked: plan.program, help: t('For work that a page cannot do: secrets, heavy work, or making files.'), onChange: on => { plan.program = on; if (!on) for (const name of inside) set(name, false); changed(); } });
  /** @type {Map<string, HTMLInputElement>} */
  const switches = new Map();
  /** @param {string} name @param {boolean} on */
  function set(name, on) {
    plan.rights = on ? [...new Set([...plan.rights, name])] : plan.rights.filter(item => item !== name);
    const input = switches.get(name);
    if (input) input.checked = on;
    if (more[name]) more[name].hidden = !on;
    if (on) for (const other of needs[name] || []) set(other, true);
    else for (const [other, wanted] of Object.entries(needs)) if (wanted.includes(name) && plan.rights.includes(other)) set(other, false);
    if (on && inside.includes(name)) { plan.program = true; program.input.checked = true; }
  }
  const rights = about.permissions.map(right => {
    const { input, element } = switchField({ label: right.title, help: right.text.replace('“veil-addon-example”', t('named after the addon')).replace('api.example.org', t('the servers that you name')), checked: plan.rights.includes(right.name), onChange: on => { set(right.name, on); changed(); } });
    switches.set(right.name, input);
    element.querySelector('.text > span')?.append(' ', h('span', { class: `badge risk ${right.risk}` }, right.risk_name));
    if (more[right.name]) more[right.name].hidden = !input.checked;
    return h('li', { class: 'stack fill' }, element, more[right.name]);
  });
  const rightsCard = h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('shield-check'), t('What it may do')), h('p', { class: 'soft' }, t('People read exactly these words before they install it. Ask only for what you need.')), program.element, h('ul', { class: 'stack fill' }, rights));

  // --- Settings, widgets and buttons ---
  const fields = h('ul', { class: 'list' });
  const addField = button({ label: t('Add a setting'), icon: 'plus', onClick: () => { void edit(-1); } });
  /** @param {number} index */
  async function edit(index) {
    const next = await askField(plan.fields[index]);
    if (!next) return;
    if (index < 0) plan.fields.push(next); else plan.fields[index] = next;
    drawFields();
    changed();
  }
  function drawFields() {
    addField.disabled = plan.fields.length >= MOST.fields;
    fields.hidden = !plan.fields.length;
    fill(fields, plan.fields.map((field, index) => h('li', {}, h('div', { class: 'grow' }, h('p', { class: 'any-name' }, field.label), h('p', { class: 'soft small' }, KINDS.find(([kind]) => kind === field.kind)?.[1])),
      button({ label: t('Change'), about: field.label, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void edit(index); } }),
      button({ label: t('Remove'), about: field.label, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { plan.fields.splice(index, 1); drawFields(); addField.focus(); changed(); } }))));
  }
  drawFields();
  const widgets = tagInput({ label: t('Short texts for the homepage'), placeholder: t('Words counted'), spaces: true, onChange: tags => { plan.widgets = tags.slice(0, MOST.widgets); changed(); } });
  widgets.set(plan.widgets, true);
  widgets.input.addEventListener('change', () => widgets.take());
  widgets.input.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); widgets.take(); } });
  const pads = about.buttons.map(name => {
    const field = textField({ label: BUTTONS[/** @type {keyof typeof BUTTONS} */ (name)] || name, value: plan.buttons[name] || '', maxLength: 30, placeholder: t('Nothing'), on: { input: () => { plan.buttons[name] = field.input.value.trim(); changed(); } } });
    return field.element;
  });
  const moreCard = h('section', { class: 'card stack fill' }, h('h2', { class: 'row' }, icon('sliders-horizontal'), t('Settings and extras')),
    h('h3', {}, t('Settings that people can change')), fields, h('div', {}, addField),
    h('div', { class: 'field' }, h('span', { class: 'label' }, t('Short texts for the homepage')), widgets.element, h('p', { class: 'soft small' }, t`The names of up to ${MOST.widgets}. Press Enter after each one. People switch them on if they like.`)),
    h('details', {}, h('summary', {}, t('Buttons of a gamepad')), h('div', { class: 'studio-two' }, pads)));

  const preview = h('section', { class: 'card stack fill studio-preview' }, h('h2', { class: 'row' }, icon('package'), t('Your addon')), state, h('div', { class: 'row' }, load, look), shown);
  fill(state, icon('loader-circle', 'spinner'), t('Looking…'));
  changed();
  return { element: h('div', { class: 'studio-build' }, h('div', { class: 'stack fill' }, aboutCard, rightsCard, moreCard), preview), stop: () => { clearTimeout(timer); asked += 1; } };
}
