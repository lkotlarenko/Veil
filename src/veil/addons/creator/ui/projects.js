/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All projects, and how to begin one.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./desk.js').State} State */
const AUTHOR = 'veil.creator.author';

/** @param {import('./desk.js').Host} host @param {State} state @param {(id: string) => void} open */
export function createProjects(host, state, open) {
  const { h, fill, button, icon } = host;
  const element = h('div', { class: 'stack fill' });
  const input = h('input', { type: 'file', accept: '.veiladdon', hidden: true, 'aria-label': t('Addon file'), on: { change: () => { const file = input.files?.[0]; input.value = ''; if (file) void host.attempt(async () => { const { ref } = await host.sendFile(file); const made = await host.api('open', { ref }); open(made.project.id); }); } } });

  /** @param {import('./desk.js').Start} start */
  async function begin({ id: start, usual = '' }) {
    const name = host.textField({ label: t('Name of your addon'), maxLength: 40, first: true, value: usual }), author = host.textField({ label: t('Your name, as others see it'), maxLength: 80, value: host.memory.getItem(AUTHOR) || '', help: t('It stands next to the addon. A made-up name is fine.') });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: t('New addon'), content: [h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); fill(problem); void host.api('new', { start, name: name.input.value, author: author.input.value }).then(made => {
      host.memory.setItem(AUTHOR, author.input.value);
      dialog.close();
      open(made.project.id);
    }).catch(error => fill(problem, host.explain(error))); } } }, name.element, author.element, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Begin'), kind: 'primary', type: 'submit' })))] });
  }
  /** @param {import('./desk.js').Start[]} list */
  const starts = list => h('div', { class: 'mk-starts' }, list.map(one => h('button', { type: 'button', class: 'preset', on: { click: () => { void begin(one); } } }, icon(one.icon, 'icon-large'), h('span', { class: 'grow' }, h('strong', {}, one.name), h('span', { class: 'soft small' }, one.text)))));
  /** @param {import('./desk.js').Item} project */
  const row = project => h('li', {}, icon(project.icon), h('div', { class: 'grow' }, h('a', { class: 'any-name mk-project', href: `#/creator/p/${project.id}` }, project.name || t('Without a name')), h('p', { class: 'soft small' }, t`Version ${project.version}`)),
    button({ label: t('Copy'), about: project.name, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => { await host.api('copy', { id: project.id }); }) }),
    button({ label: t('Delete'), about: project.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => {
      if (!await host.ask({ title: t`Delete the project “${project.name}”?`, text: t('If you installed the addon, it stays. Save a file first if you want to go on with it later.'), confirm: t('Delete') })) return;
      await host.api('remove', { id: project.id });
    }) }));
  return {
    element,
    /** Somebody already said that they want to make something. */
    ask: async () => {
      const all = [...state.starts, ...state.blueprints];
      const chosen = await host.choose(t('Begin something new'), all.map(({ id, icon: sign, name, usual, text }) => ({ value: id, label: usual ? t`Like ${name}` : name, note: text, icon: sign })));
      const found = all.find(one => one.id === chosen);
      if (found) await begin(found);
    },
    /** @param {State} next */
    draw: next => {
      state = next;
      fill(element, h('p', { class: 'soft' }, t('Make a tool of your own. Put it together from parts, or write it as code, and try it right here.')),
        next.projects.length > 0 && h('section', { class: 'stack fill' }, h('h2', {}, t('Your projects')), h('ul', { class: 'list mk-projects' }, next.projects.map(row))),
        h('section', { class: 'stack fill' }, h('h2', {}, t('Begin something new')), starts(next.starts), h('div', {}, button({ label: t('Open an addon file'), icon: 'folder-open', onClick: () => { void host.openFiles(input); } }), input)),
        h('section', { class: 'stack fill' }, h('h2', {}, t('Start from a tool of Veil')), h('p', { class: 'soft' }, t('Each of them becomes a new addon of your own that works like the tool you know. Change whatever you like. The tool itself stays as it is, and the new one never sees what you keep there.')), starts(next.blueprints)));
    },
  };
}
