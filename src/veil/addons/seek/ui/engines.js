/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Who is asked, and how: engines, lenses, rules for websites, shortcuts, and searching from the address bar.

import { t } from '../../kit/i18n.js';
import { KINDS, kindName } from './parts.js';

/** @typedef {import('./parts.js').Engine} Engine @typedef {import('./parts.js').Lens} Lens */

/** @type {[string, string][]} */
const WEIGHTS = [['0.5', t('Less')], ['1', t('Normal')], ['2', t('More')]];
/** @type {[string, string, string][]} */
const RULES = [['raise', t('First'), 'arrow-up'], ['lower', t('Later'), 'arrow-down'], ['hide', t('Never'), 'ban']];

/** @param {import('./parts.js').Host} host @param {{ state: () => import('./parts.js').State | null, changed: () => Promise<unknown> }} options */
export function createEngines(host, { state, changed }) {
  const { h, fill, icon, button } = host;
  const element = h('div', { class: 'stack fill' });
  const act = (/** @type {string} */ path, /** @type {Record<string, unknown>} */ data) => host.attempt(async () => { await host.api(path, data); await changed(); });

  /** A dialog with a form that stays open until it worked. @param {string} title @param {import('../../../web/static/kit/dom.js').Child[]} content @param {() => Promise<unknown>} save @param {string} [label] */
  const formDialog = (title, content, save, label = t('Save')) => {
    const problem = h('p', { class: 'problem', role: 'alert' });
    const go = button({ label, icon: 'check', kind: 'primary', type: 'submit' });
    const dialog = host.openDialog({ title, content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      go.disabled = true;
      fill(problem);
      try { await save(); await changed(); dialog.close(); } catch (error) { fill(problem, host.explain(error)); } finally { go.disabled = false; }
    } } }, content, problem, h('div', { class: 'row' }, go))] });
    return dialog.closed;
  };
  /** Several answers at once. @param {string} label @param {[string, string][]} options @param {Set<string>} chosen */
  const severalField = (label, options, chosen) => h('div', { class: 'field', role: 'group', 'aria-label': label }, h('span', { class: 'label' }, label), h('div', { class: 'chips' }, options.map(([id, name]) => {
    const chip = button({ label: name, pressed: chosen.has(id), onClick: () => { if (!chosen.delete(id)) chosen.add(id); chip.setAttribute('aria-pressed', String(chosen.has(id))); } });
    return chip;
  })));
  /** @param {string} label @param {string} value @param {Record<string, any>} [more] */
  const plainField = (label, value, more = {}) => host.textField({ label, value, autocomplete: 'off', autocapitalize: 'off', spellcheck: false, ...more });

  /** @param {Engine} [engine] */
  const edit = engine => {
    let form = engine?.form || 'page';
    const kinds = new Set(engine?.kinds || ['web']);
    const name = plainField(t('Name'), engine?.name || '', { maxLength: 40 });
    const address = plainField(t('Address'), engine?.address || '', { maxLength: 2000, inputMode: 'url', first: true });
    const short = plainField(t('Shortcut'), engine?.short || '', { maxLength: 12, placeholder: 'w', help: t('With !w in front of your words, only this engine is asked.') });
    const help = h('p', { class: 'soft small' });
    const tell = () => fill(help, form === 'wiki' ? t('The address of any page of a wiki that uses MediaWiki is enough.') : form === 'feed' ? t('Some websites give their results as RSS or Atom. Put {query} where the words belong.') : t('Search for the word test on that website, and copy the address here. Then replace the word test by {query}. Veil reads the results from that page.'));
    tell();
    return formDialog(engine ? t('Change this search engine') : t('Add a search engine'), [
      host.choiceField({ label: t('What it is'), options: Object.entries(state()?.forms || {}), value: form, onChange: value => { form = value; tell(); } }), address.element, help, name.element,
      severalField(t('It finds'), KINDS.map(([id, text]) => /** @type {[string, string]} */ ([id, text])), kinds), short.element,
      h('p', { class: 'soft small' }, t('Some websites do not allow programs to read their results. Look at their terms first. Veil leaves those alone that refuse, and never gets around it.')),
    ], () => host.api('engine/save', { id: engine?.id || '', form, name: name.input.value, address: address.input.value, kinds: [...kinds], short: short.input.value }), engine ? t('Save') : t('Try and add'));
  };
  /** @param {Engine} engine */
  const remove = async engine => { if (await host.ask({ title: t`Remove “${engine.name}”?`, text: t('Veil does not ask it any more.'), confirm: t('Remove') })) await act('engine/remove', { id: engine.id }); };
  const engineRow = (/** @type {Engine} */ engine) => h('li', { class: 'seek-engine' },
    h('div', { class: 'grow any-name' }, h('strong', {}, engine.name), engine.short && h('code', { class: 'seek-short' }, `!${engine.short}`), h('p', { class: 'soft small' }, engine.kinds.map(kindName).join(', ')), engine.problem && h('p', { class: 'problem small' }, engine.problem)),
    host.choiceField({ label: t`How much ${engine.name} counts`, options: WEIGHTS, value: WEIGHTS.find(one => Number(one[0]) === engine.weight)?.[0] || '1', onChange: weight => { void act('engine/adjust', { id: engine.id, on: engine.on, weight: Number(weight) }); } }),
    host.switchField({ label: t`Ask ${engine.name}`, checked: engine.on, onChange: on => { void act('engine/adjust', { id: engine.id, on, weight: engine.weight }); } }).element,
    !engine.service && button({ label: t('Change'), about: engine.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void edit(engine); } }),
    !engine.service && button({ label: t('Remove'), about: engine.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void remove(engine); } }));

  /** @param {Lens} [lens] */
  const editLens = lens => {
    const engines = new Set(lens?.engines || []);
    const name = plainField(t('Name'), lens?.name || '', { maxLength: 60, first: true, placeholder: t('Recipes') });
    const raised = plainField(t('Websites that come first'), (lens?.raised || []).join('\n'), { multiline: true, rows: 3, placeholder: 'example.org' });
    const hidden = plainField(t('Websites that are left out'), (lens?.hidden || []).join('\n'), { multiline: true, rows: 3, placeholder: 'example.com' });
    const lines = (/** @type {{ input: HTMLInputElement | HTMLTextAreaElement }} */ field) => field.input.value.split(/[\s,]+/).filter(Boolean);
    return formDialog(lens ? t('Change this lens') : t('New lens'), [h('p', { class: 'soft' }, t('A lens is a way to search for one purpose. Choose it above the results.')), name.element,
      severalField(t('Only ask these engines. Choose none to ask all.'), (state()?.engines || []).map(one => /** @type {[string, string]} */ ([one.id, one.name])), engines), raised.element, hidden.element,
    ], () => host.api('lens/save', { ...(lens ? { id: lens.id } : {}), name: name.input.value, engines: [...engines], raised: lines(raised), hidden: lines(hidden), language: lens?.language || '' }));
  };
  const addRule = () => {
    let rule = 'raise';
    const site = plainField(t('Website'), '', { maxLength: 253, placeholder: 'example.org', first: true });
    return formDialog(t('Rule for a website'), [site.element, host.choiceField({ label: t('Show its results'), options: RULES.map(([id, name]) => [id, name]), value: rule, onChange: value => { rule = value; } })], () => host.api('rule', { site: site.input.value, rule }));
  };
  const addShortcut = () => {
    const short = plainField(t('Short word'), '', { maxLength: 12, placeholder: 'm', first: true });
    const name = plainField(t('Name'), '', { maxLength: 60 });
    const address = plainField(t('Address'), '', { maxLength: 2000, inputMode: 'url', placeholder: 'https://example.org/search?q={query}' });
    return formDialog(t('New shortcut'), [h('p', { class: 'soft' }, t('It opens the search of another website in your browser. Veil asks nobody then.')), short.element, name.element, address.element], () => host.api('shortcut/save', { short: short.input.value, name: name.input.value, address: address.input.value }));
  };

  /** @param {string} title @param {string} text @param {string} label @param {() => unknown} add @param {(HTMLElement | false)[]} rows */
  const part = (title, text, label, add, rows) => h('section', { class: 'stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, title), button({ label, icon: 'plus', onClick: () => { void add(); } })), h('p', { class: 'soft' }, text), rows.length > 0 && h('ul', { class: 'list' }, rows));
  const draw = () => {
    const now = state();
    if (!now) return;
    const bar = `${location.origin}${location.pathname}#/${host.addon.id}/find/%s`;
    fill(element,
      part(t('Search engines'), t('Veil asks all of them at once, and shows first what several of them found. It brings none of its own.'), t('Add a search engine'), () => edit(), now.engines.map(engineRow)),
      host.isOwner && h('p', { class: 'soft' }, t('A search server of your own, or a search service with a key, belongs to the services of Veil.'), ' ', h('a', { class: 'button', href: '#/settings/services' }, icon('cloud'), t('Open the services'))),
      part(t('Lenses'), t('For one purpose, such as recipes or programming: other engines, and other websites first.'), t('New lens'), () => editLens(), now.lenses.map(lens => h('li', {}, icon('aperture'), h('span', { class: 'grow any-name' }, lens.name), button({ label: t('Change'), about: lens.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void editLens(lens); } }), button({ label: t('Remove'), about: lens.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void act('lens/remove', { id: lens.id }); } })))),
      part(t('Websites'), t('They come first, later or never in every search. The arrows next to a result do the same.'), t('New rule'), addRule, now.rules.map(one => { const [, label, sign] = RULES.find(rule => rule[0] === one.rule) || RULES[0]; return h('li', {}, icon(sign), h('span', { class: 'grow any-name' }, one.site), h('span', { class: 'soft small' }, label), button({ label: t('Remove'), about: one.site, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void act('rule', { site: one.site, rule: 'none' }); } })); })),
      part(t('Shortcuts'), t('Write !img, !news, !vid, !tech or !science in front of your words, or the name of a tool such as !notes. Your own ones open another website.'), t('New shortcut'), addShortcut, now.shortcuts.map(one => h('li', {}, h('code', { class: 'seek-short' }, `!${one.short}`), h('span', { class: 'grow any-name' }, one.name), button({ label: t('Remove'), about: one.name, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void act('shortcut/remove', { short: one.short }); } })))),
      h('section', { class: 'stack fill' }, h('h2', {}, t('Search from the address bar')), h('p', { class: 'soft' }, t('Open the settings of your browser, look for its search engines, and add one with this address. Then your browser searches with Veil.')), h('div', { class: 'row' }, h('code', { class: 'seek-address' }, bar), button({ label: t('Copy'), about: t('Address'), icon: 'copy', onClick: () => { void host.attempt(async () => { await host.copyText(bar); host.toast(t('The address is copied.')); }); } }))));
  };
  return { element, draw, add: () => edit() };
}
