/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One article: its text, what is attached to it, and what somebody can do with it.

import { t } from '../../kit/i18n.js';
import { openLook, paint, savedLook } from './look.js';
import { moment, signOf } from './parts.js';

/** @typedef {import('./parts.js').Article} Article @typedef {import('./parts.js').Attached} Attached */

const FRONT = 300;

/**
 * @param {import('./parts.js').Host} host
 * @param {{ back: () => void, beside: (way: 1 | -1) => void, mark: (article: Article, read: boolean) => void, star: (article: Article, on: boolean) => void, source: (feed: number) => import('./parts.js').Feed | undefined, keepers: () => { id: string, name: string }[] }} options
 */
export function createArticle(host, { back, beside, mark, star, source, keepers }) {
  const { h, fill, icon, button } = host;
  /** @type {Article | null} */
  let article = null;
  let turn = 0;
  const look = savedLook(host);
  const page = h('article', { class: 'fd-page' });
  const status = h('p', { class: 'soft small', role: 'status' });
  const tools = h('div', { class: 'row fd-tools', role: 'toolbar', 'aria-label': t('Article') });
  const nothing = h('div', { class: 'fd-nothing soft' }, icon('newspaper', 'large'), h('p', {}, t('Choose an article to read it here.')));
  const element = h('section', { class: 'fd-reader', 'aria-label': t('Article') }, nothing, tools, status, page);

  const drawTools = () => {
    if (!article) return;
    const one = article;
    const focused = [...tools.children].indexOf(/** @type {Element} */ (document.activeElement));
    fill(tools,
      h('span', { class: 'fd-back' }, button({ label: t('Back to the list'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: back })),
      button({ label: one.starred ? t('Take the star away') : t('Give it a star'), icon: 'star', iconOnly: true, kind: 'quiet', pressed: one.starred, onClick: () => star(one, !one.starred) }),
      button({ label: one.read ? t('Mark as unread') : t('Mark as read'), icon: one.read ? 'circle' : 'circle-check', iconOnly: true, kind: 'quiet', onClick: () => mark(one, !one.read) }),
      one.link && button({ label: one.whole ? t('The whole text is here') : t('Get the whole text'), icon: 'book-open-text', iconOnly: true, kind: 'quiet', pressed: one.whole, disabled: one.whole, onClick: () => { void whole(); } }),
      button({ label: t('How articles look'), icon: 'a-large-small', iconOnly: true, kind: 'quiet', onClick: () => openLook(host, look, () => paint(page, look)) }),
      button({ label: t('Save or send'), icon: 'share-2', iconOnly: true, kind: 'quiet', onClick: () => { void send(); } }),
      h('span', { class: 'grow' }),
      button({ label: t('Previous article'), icon: 'arrow-up', iconOnly: true, kind: 'quiet', onClick: () => beside(-1) }),
      button({ label: t('Next article'), icon: 'arrow-down', iconOnly: true, kind: 'quiet', onClick: () => beside(1) }));
    if (focused >= 0) host.focusElement(/** @type {HTMLElement} */ (tools.children[focused]));
  };

  /** @param {Attached} file */
  const attached = file => {
    const podcast = file.kind === 'audio' ? host.linkTools('podcast') : [];
    const feed = article && source(article.feed);
    const name = decodeURIComponentSafely(new URL(file.address).pathname.split('/').pop() || '') || new URL(file.address).hostname;
    return h('li', { class: 'fd-file' }, icon(file.kind === 'audio' ? 'headphones' : file.kind === 'video' ? 'film' : file.kind === 'image' ? 'image' : 'file'), h('span', { class: 'grow any-name' }, name, file.size > 0 && h('span', { class: 'soft small' }, ` · ${host.sizeText(file.size)}`)),
      feed && podcast.map(tool => button({ label: tool.action, icon: tool.icon, about: name, onClick: () => host.openLink(tool.id, `${feed.address}#${encodeURIComponent(file.address)}`) })),
      host.linkTools('file').map(tool => button({ label: tool.action, icon: tool.icon, about: name, onClick: () => host.openLink(tool.id, file.address) })));
  };

  const draw = async () => {
    const one = /** @type {Article} */ (article);
    const mine = turn;
    const { richText } = await host.richText();
    if (mine !== turn) return;
    nothing.hidden = true;
    tools.hidden = page.hidden = false;
    drawTools();
    paint(page, look);
    const blocks = richText(one.content, { top: 2, picture: key => host.url(`picture/${one.id}`, { at: key }) });
    fill(page, h('header', { class: 'fd-head' }, h('p', { class: 'fd-from' }, signOf(host, { id: one.feed, icon: one.icon }), h('span', {}, one.source)),
      h('h2', { tabIndex: -1 }, one.title),
      h('p', { class: 'fd-about' }, [one.author, moment(one.published)].filter(Boolean).join(' · '))),
    h('div', { class: 'rt fd-text' }, blocks.length ? blocks : h('p', {}, t('This feed only gave a title. Get the whole text, or open the web page.'))),
    one.files.length > 0 && h('section', { class: 'stack fill' }, h('h3', {}, t('With this article')), h('ul', { class: 'fd-files' }, one.files.map(attached))),
    h('div', { class: 'row fd-end' }, one.link && !one.whole && button({ label: t('Get the whole text'), icon: 'book-open-text', onClick: () => { void whole(); } }), one.link && h('a', { class: 'button', href: one.link, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), t('Open the web page'))));
  };

  const whole = async () => {
    if (!article?.link || article.whole) return;
    const mine = turn;
    const { id } = article;
    fill(status, t('Getting the text from the web page …'));
    await host.attempt(async () => {
      const found = await host.api('whole', { id });
      if (mine !== turn || !article) return;
      article = { ...found, read: article.read, starred: article.starred };
      await draw();
    });
    if (mine === turn) fill(status);
  };

  const card = () => {
    const one = /** @type {Article} */ (article);
    const places = keepers();
    let [keeper] = places;
    const front = host.textField({ label: t('Front'), multiline: true, rows: 2, maxLength: 5000, value: one.title });
    const reverse = host.textField({ label: t('Back'), multiline: true, rows: 5, maxLength: 5000, value: chosenText || one.excerpt });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const dialog = host.openDialog({ title: t('Make a card'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      try { host.toast((await host.api('card', { id: one.id, keeper: keeper.id, front: front.input.value, back: reverse.input.value })).text); dialog.close(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, h('p', { class: 'soft' }, t('Ask something on the front, and write what you want to remember on the back.')), front.element, reverse.element,
    places.length > 1 && host.choiceField({ label: t('Put it into'), options: places.map(place => [place.id, place.name]), value: keeper.id, onChange: id => { keeper = places.find(place => place.id === id) || keeper; } }), problem, h('div', { class: 'row' }, button({ label: t('Make the card'), icon: 'layers', kind: 'primary', type: 'submit' })))] });
  };
  let chosenText = '';

  /** Save the article in another addon, or do something with its address. */
  const send = async () => {
    if (!article) return;
    const one = article;
    const chosen = String(getSelection() || '').trim();
    chosenText = chosen && page.contains(getSelection()?.anchorNode || null) ? chosen.slice(0, FRONT * 10) : '';
    await host.sendTo([{ id: one.id, name: `${one.title}.md`, kind: 'text', size: 0, thumb: '' }], [
      ...(keepers().length ? [{ icon: 'graduation-cap', action: t('Make a card for learning'), description: t('With a question and an answer that you write or change.'), run: card }] : []),
      ...(one.link ? [{ icon: 'link', action: t('Copy the address'), description: one.link, run: () => { void host.attempt(async () => { await host.copyText(one.link); host.toast(t('The address is copied.')); }); } },
        ...host.linkTools().map(tool => ({ icon: tool.icon, action: tool.action, description: t('With the address of the web page.'), run: () => host.openLink(tool.id, one.link) }))] : []),
    ], { save: true });
  };

  tools.hidden = page.hidden = true;
  return {
    element, whole,
    current: () => article,
    /** @param {number} id */
    open: async id => {
      const mine = turn += 1;
      fill(status);
      const found = await host.api(`article/${id}`);
      if (mine !== turn) return null;
      article = found;
      await draw();
      if (found.want_whole) void whole();
      return article;
    },
    close: () => { turn += 1; article = null; nothing.hidden = false; tools.hidden = page.hidden = true; fill(page); fill(status); },
    drawTools,
    focus: () => page.querySelector('h2')?.focus({ preventScroll: true }),
    openPage: () => { if (article?.link) window.open(article.link, '_blank', 'noopener,noreferrer'); },
  };
}

/** @param {string} text */
function decodeURIComponentSafely(text) {
  try { return decodeURIComponent(text); } catch { return text; }
}
