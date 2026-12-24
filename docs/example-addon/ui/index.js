/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the example. It runs in a frame of its own, and ``host`` is its only connection to Veil.

const FOUND = "SELECT id, name, words, letters FROM texts WHERE name LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 50";

export default function start(host) {
  const { h, fill, button, textField, sizeText } = host;

  // One part of the page: type a text and see its numbers.
  const result = h('p', { class: 'numbers', role: 'status' }, 'Nothing counted yet.');
  let last = null;
  const show = found => { last = found; share.disabled = false; fill(result, h('strong', {}, String(found.words)), ` words, ${found.letters} letters, about ${found.minutes} min to read`); };
  // What a page made can go into other addons. The user decides what happens with it.
  const share = button({ label: 'Save the numbers', icon: 'share-2', disabled: true, onClick: () => host.attempt(async () => {
    await host.shareFile({ name: 'numbers.csv', kind: 'text', content: `Words,Letters,Minutes\n${last.words},${last.letters},${last.minutes}\n` });
  }) });
  const text = textField({ label: 'Your text', multiline: true, maxLength: 100000 });
  const countNow = () => host.attempt(async () => { show(await host.run('count', { text: text.input.value })); });
  const typing = h('section', { class: 'card stack fill' }, h('h2', {}, 'Count a text'), text.element,
    h('div', { class: 'row' }, button({ label: 'Count', icon: 'sigma', kind: 'primary', onClick: countNow }), button({ label: 'Reading speed', icon: 'settings', onClick: () => host.openSettings() }), share), result);

  // A whole form for files, made by Veil. The task shows its progress in it.
  const files = host.taskPage({ kinds: ['text'], action: 'Count words', task: 'report', describe: answer => `${answer.words} words in ${answer.files} ${answer.files === 1 ? 'file' : 'files'}.` });

  // What was counted before comes from the database of the addon. The page asks again whenever the program tells it to.
  const search = textField({ label: 'Search', type: 'search', maxLength: 60 });
  const list = h('ul', { class: 'list', 'aria-label': 'Counted texts' });
  const texts = host.live(
    () => host.db.all(FOUND, [`%${search.input.value.trim().replace(/[\\%_]/g, '\\$&')}%`]),
    rows => fill(list, rows.length ? rows.map(row => h('li', {}, h('div', { class: 'grow' }, h('p', { class: 'any-name' }, row.name), h('p', { class: 'soft small' }, `${row.words} words, ${row.letters} letters`)),
      button({ label: 'Remove', about: row.name, icon: 'trash', iconOnly: true, onClick: () => host.attempt(() => host.run('forget', { id: row.id })) }))) : h('li', { class: 'soft' }, 'No texts here.')));
  search.input.addEventListener('input', () => { void texts.reload(); });

  // The reports are files in the library of the addon. They stay until somebody removes them.
  const reports = h('ul', { class: 'list', 'aria-label': 'Reports' });
  const library = host.live(() => host.library.list({ limit: 20 }), ({ files: kept }) => fill(reports, kept.length ? kept.map(file => h('li', {},
    h('div', { class: 'grow' }, h('p', { class: 'any-name' }, file.name), h('p', { class: 'soft small' }, `${new Date(file.created * 1000).toLocaleString()}, ${sizeText(file.size)}`)),
    button({ label: 'Download', about: file.name, icon: 'download', iconOnly: true, onClick: () => host.attempt(() => host.library.save(file.id)) }),
    button({ label: 'Remove', about: file.name, icon: 'trash', iconOnly: true, onClick: () => host.attempt(async () => { await host.library.remove(file.id); await library.reload(); }) }))) : h('li', { class: 'soft' }, 'No reports yet.')));

  fill(host.root, h('div', { class: 'tool' }, files.element, typing,
    h('section', { class: 'card stack fill' }, h('h2', {}, 'Counted before'), search.element, list),
    h('section', { class: 'card stack fill' }, h('h2', {}, 'Reports'), reports)));

  // Every action also has a visible button or field. These are shortcuts, named in the description of the addon.
  host.onGamepad('count', countNow);
  host.onGamepad('search', () => search.input.focus());

  return {
    async show() {
      files.show();
      await Promise.all([texts.reload(), library.reload(), host.badge('')]);
    },
    receive: files.receive,
  };
}
