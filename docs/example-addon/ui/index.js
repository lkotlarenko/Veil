/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the example. It runs in a frame of its own, and ``host`` is its only connection to Veil.

export default function start(host) {
  const { h, fill, button, textField, onAction } = host;

  // One part of the page: type a text and see its numbers.
  const result = h('p', { class: 'numbers', role: 'status' });
  let last = null;
  const show = found => { last = found; share.disabled = !found; fill(result, found ? [h('strong', {}, String(found.words)), ` words, ${found.letters} letters, about ${found.minutes} min to read`] : 'Nothing counted yet.'); };
  // What a page made can go into other addons. The user decides what happens with it.
  const share = button({ label: 'Save the numbers', icon: 'share-2', disabled: true, onClick: () => host.attempt(async () => {
    await host.shareFile({ name: 'numbers.csv', kind: 'text', content: `Words,Letters,Minutes\n${last.words},${last.letters},${last.minutes}\n` });
  }) });
  const text = textField({ label: 'Your text', multiline: true, maxLength: 100000 });
  const countNow = () => host.attempt(async () => { show(await host.run('count', { text: text.input.value })); });
  const typing = h('section', { class: 'card stack fill' }, h('h2', {}, 'Count a text'), text.element,
    h('div', { class: 'row' }, button({ label: 'Count', icon: 'sigma', kind: 'primary', onClick: countNow }), button({ label: 'Reading speed', icon: 'settings', onClick: () => host.openSettings() }), share), result);
  // Every action also needs a visible button. This is only a shortcut: X on a gamepad.
  onAction(typing, ({ action }) => action === 'extra' && (countNow(), true));
  host.showPrompts(typing, [[['south'], 'Select'], [['west'], 'Count'], [['east'], 'Back']]);

  // The other part: a whole form for files, made by Veil.
  const files = host.taskPage({ kinds: ['text'], action: 'Count words', task: 'report', describe: answer => `${answer.words} words in ${answer.files} ${answer.files === 1 ? 'file' : 'files'}.` });
  fill(host.root, h('div', { class: 'tool' }, files.element, typing));

  return {
    async show() {
      files.show();
      show(await host.store.get('last'));
    },
    receive: files.receive,
  };
}
