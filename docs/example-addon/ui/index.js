/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the example. It runs in a frame of its own, and ``host`` is its only connection to Veil.

const FOUND = "SELECT id, name, words, letters FROM texts WHERE name LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 50";

export default function start(host) {
  const { h, fill, button, textField, sizeText, t, many, number } = host;  // ``t`` and ``many`` speak the language of the user, see locales.

  // One part of the page: type a text and see its numbers.
  const result = h('p', { class: 'numbers', role: 'status' }, t('Nothing counted yet.'));
  let last = null;
  const show = found => { last = found; share.disabled = false; fill(result, h('strong', {}, many(found.words, '{n} word', '{n} words')), ' · ', many(found.letters, '{n} letter', '{n} letters'), ' · ', t`about ${number(found.minutes)} min to read`); };
  // What a page made can go into other addons. The user decides what happens with it.
  const share = button({ label: t('Save the numbers'), icon: 'share-2', disabled: true, onClick: () => host.attempt(async () => {
    await host.shareFile({ name: 'numbers.csv', kind: 'text', content: `Words,Letters,Minutes\n${last.words},${last.letters},${last.minutes}\n` });
  }) });
  // A language model that the person chose in a dialog of Veil. That dialog says where the text goes. Pressing the button again stops it.
  const summary = h('div', { role: 'status' });
  let asking = null;
  const summarize = () => host.attempt(async () => {
    if (asking) { asking.abort(); return; }
    const words = text.input.value.trim();
    if (!words) throw new Error(t('Write a text first.'));
    const [model = await host.models.choose()] = await host.models.chosen();
    if (!model) return;
    asking = new AbortController();
    try {
      const turns = [{ role: 'system', text: 'Say in at most three sentences what the text is about, in its language.' }, { role: 'person', text: words }];
      const answer = await host.models.ask({ model: model.id, turns, signal: asking.signal, onText: soFar => fill(summary, host.markdown(soFar)) });
      if (!answer?.text) fill(summary);
    } finally { asking = null; }
  });
  const text = textField({ label: t('Your text'), multiline: true, maxLength: 100000 });
  const countNow = () => host.attempt(async () => { show(await host.run('count', { text: text.input.value })); });
  const typing = h('section', { class: 'card stack fill' }, h('h2', {}, t('Count a text')), text.element,
    h('div', { class: 'row' }, button({ label: t('Count'), icon: 'sigma', kind: 'primary', onClick: countNow }), button({ label: t('Reading speed'), icon: 'settings', onClick: () => host.openSettings() }),
      button({ label: t('Summarize'), icon: 'brain', onClick: summarize }), share), result, summary);

  // A whole form for files, made by Veil. The task shows its progress in it.
  const files = host.taskPage({ kinds: ['text'], action: t('Count words'), task: 'report', describe: answer => `${many(answer.words, '{n} word', '{n} words')} · ${many(answer.files, '{n} file', '{n} files')}` });

  // What was counted before comes from the database of the addon. The page asks again whenever the program tells it to.
  const search = textField({ label: t('Search'), type: 'search', maxLength: 60 });
  const list = h('ul', { class: 'list', 'aria-label': t('Counted texts') });
  // Veil asks in a dialog of its own who may see it. The addon never learns who that is.
  const giveAway = async ({ id, name, words, letters }) => {
    await host.sharing.put({ id: `text-${id}`, title: name, facts: [[t('Words'), number(words)], [t('Letters'), number(letters)]], data: { name, words, letters } });
    await host.sharing.choose(`text-${id}`);
  };
  const texts = host.live(
    () => host.db.all(FOUND, [`%${search.input.value.trim().replace(/[\\%_]/g, '\\$&')}%`]),
    rows => fill(list, rows.length ? rows.map(row => h('li', {}, h('div', { class: 'grow' }, h('p', { class: 'any-name' }, row.name), h('p', { class: 'soft small' }, `${many(row.words, '{n} word', '{n} words')} · ${many(row.letters, '{n} letter', '{n} letters')}`)),
      button({ label: t('Share'), about: row.name, icon: 'share-2', iconOnly: true, onClick: () => host.attempt(() => giveAway(row)) }),
      button({ label: t('Remove'), about: row.name, icon: 'trash', iconOnly: true, onClick: () => host.attempt(() => host.run('forget', { id: row.id })) }))) : h('li', { class: 'soft' }, t('No texts here.'))));
  search.input.addEventListener('input', () => { void texts.reload(); });

  // The reports are files in the library of the addon. They stay until somebody removes them.
  const reports = h('ul', { class: 'list', 'aria-label': t('Reports') });
  const library = host.live(() => host.library.list({ limit: 20 }), ({ files: kept }) => fill(reports, kept.length ? kept.map(file => h('li', {},
    h('div', { class: 'grow' }, h('p', { class: 'any-name' }, file.name), h('p', { class: 'soft small' }, `${new Date(file.created * 1000).toLocaleString(host.language)}, ${sizeText(file.size)}`)),
    button({ label: t('Download'), about: file.name, icon: 'download', iconOnly: true, onClick: () => host.attempt(() => host.library.save(file.id)) }),
    button({ label: t('Remove'), about: file.name, icon: 'trash', iconOnly: true, onClick: () => host.attempt(async () => { await host.library.remove(file.id); await library.reload(); }) }))) : h('li', { class: 'soft' }, t('No reports yet.'))));

  // Copies that others gave to this person. Their content can be anything, so it is checked before it is used.
  const copies = h('ul', { class: 'list', 'aria-label': t('From other people') });
  const others = h('section', { class: 'card stack fill', hidden: true }, h('h2', {}, t('From other people')), copies);
  const received = host.live(() => host.sharing.received(), found => {
    others.hidden = !found.length;
    fill(copies, found.map(({ id, title, data }) => h('li', {}, h('div', { class: 'grow' }, h('p', { class: 'any-name' }, title),
      h('p', { class: 'soft small' }, Number.isInteger(data?.words) ? many(data.words, '{n} word', '{n} words') : '')),
    button({ label: t('Remove'), about: title, icon: 'trash', iconOnly: true, onClick: () => host.attempt(async () => { await host.sharing.remove(id, { received: true }); await received.reload(); }) }))));
  });

  fill(host.root, h('div', { class: 'tool' }, files.element, typing,
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Counted before')), search.element, list),
    others, h('section', { class: 'card stack fill' }, h('h2', {}, t('Reports')), reports)));

  // Every action also has a visible button or field. These are shortcuts, named in the description of the addon.
  host.onGamepad('count', countNow);
  host.onGamepad('search', () => search.input.focus());

  return {
    /** ``path`` is the part of the address behind the addon. The search and calendars open texts like this. */
    async show(path = '') {
      files.show();
      const [, id] = /^text\/(\d+)$/.exec(path) || [];
      const wanted = id && await host.db.get('SELECT name FROM texts WHERE id = ?', [Number(id)]);
      if (wanted) search.input.value = wanted.name;
      await Promise.all([texts.reload(), received.reload(), library.reload(), host.badge('')]);
    },
    receive: files.receive,
  };
}
