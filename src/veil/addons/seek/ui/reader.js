/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The text of a page that was found, and what else can be done with a result.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./parts.js').Result} Result */

/**
 * @param {import('./parts.js').Host} host
 * @param {{ keepers: () => { id: string, name: string }[], collections: () => { name: string, count: number }[], onlyHere: (site: string) => void, changed: () => void }} options
 */
export function createReader(host, { keepers, collections, onlyHere, changed }) {
  const { h, fill, icon, button } = host;
  const outside = (/** @type {string} */ url, label = t('Open the web page')) => h('a', { class: 'button', href: url, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), label);

  /** Show the text here. The website only sees Veil. @param {Result} result */
  const read = async result => {
    const body = h('div', { class: 'stack fill' });
    const dialog = host.openDialog({ title: result.title, className: 'large', content: [body], foot: [h('div', { class: 'row' },
      button({ label: t('Save or send'), icon: 'share-2', onClick: () => { void send(result); } }), button({ label: t('Keep'), icon: 'bookmark', onClick: () => { void keep(result, 'web'); } }), outside(result.url))] });
    host.showLoading(body);
    try {
      const [page, { richText }] = await Promise.all([host.api('read', { id: result.ref }), host.richText()]);
      fill(body, h('p', { class: 'soft small' }, page.site), h('div', { class: 'rt seek-text' }, richText(page.content, { top: 2 })));
    } catch (error) {
      fill(body, host.emptyState({ icon: 'book-open-text', title: t('Veil cannot show the text here'), text: host.explain(error) }));
    }
    await dialog.closed;
  };

  /** Put a result into a collection. @param {Result} result @param {string} kind */
  const keep = async (result, kind) => {
    const known = collections();
    const into = async (/** @type {string} */ name) => { host.toast((await host.api('pin/add', { id: result.ref, collection: name, kind })).text); changed(); };
    const chosen = known.length ? await host.choose(t('Keep it in'), [...known.map(one => ({ value: one.name, label: one.name, icon: 'bookmark' })), { value: '', label: t('New collection'), icon: 'plus' }]) : '';
    if (chosen) await host.attempt(() => into(chosen));
    else if (chosen === '') await host.askText({ title: t('New collection'), label: t('Name'), value: known.length ? '' : t('Kept'), confirm: t('Keep'), maxLength: 60 }, into);
  };

  /** @param {Result} result */
  const card = result => {
    const places = keepers();
    let [keeper] = places;
    const front = host.textField({ label: t('Front'), multiline: true, rows: 2, maxLength: 5000, value: result.title });
    const back = host.textField({ label: t('Back'), multiline: true, rows: 5, maxLength: 5000, value: result.text });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: t('Make a card'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      try { host.toast((await host.api('card', { id: result.ref, keeper: keeper.id, front: front.input.value, back: back.input.value })).text); dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, h('p', { class: 'soft' }, t('Ask something on the front, and write what you want to remember on the back.')), front.element, back.element,
    places.length > 1 && host.choiceField({ label: t('Put it into'), options: places.map(place => [place.id, place.name]), value: keeper.id, onChange: id => { keeper = places.find(place => place.id === id) || keeper; } }), problem, h('div', { class: 'row' }, button({ label: t('Make the card'), icon: 'layers', kind: 'primary', type: 'submit' })))] });
  };

  /** Save the page as a text, or its picture, or do something with the address. @param {Result} result @param {boolean} [picture] */
  const send = (result, picture = false) => host.sendTo([picture ? { id: result.ref, name: `${result.title}.jpg`, kind: 'image', size: 0, thumb: '' } : { id: `text:${result.ref}`, name: `${result.title}.md`, kind: 'text', size: 0, thumb: '' }], [
    { icon: 'link', action: t('Copy the address'), description: result.url, run: () => { void host.attempt(async () => { await host.copyText(result.url); host.toast(t('The address is copied.')); }); } },
    { icon: 'search', action: t('Only search on this website'), description: result.site, run: () => onlyHere(result.site) },
    ...(keepers().length ? [{ icon: 'graduation-cap', action: t('Make a card for learning'), description: t('With a question and an answer that you write or change.'), run: () => card(result) }] : []),
    ...host.linkTools().map(tool => ({ icon: tool.icon, action: tool.action, description: t('With the address of the web page.'), run: () => host.openLink(tool.id, result.url) })),
  ], { save: true });

  return { read, keep, send, outside };
}
