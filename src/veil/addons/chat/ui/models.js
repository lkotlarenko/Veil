/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The models on this computer, those that can be downloaded, and the services that somebody connected.

import { many, t } from '../../kit/i18n.js';
import { agree } from './choice.js';
import { createPower } from './power.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Overview} Overview */
/** @typedef {{ id: string, name: string, note: string, size: number, layers: number, sees: boolean, licence: string, home: string, own: boolean, remembers: number, checked: boolean, fits: string, length: number }} Here */
/** @typedef {{ id: string, name: string, purpose: string, licence: string, homepage: string, size: number, state: string, offered: boolean, unavailable: string, job: string, task: string, memory: number, fits: string, from: string[], unrestricted: boolean }} Offered */
/** @typedef {{ name: string, quant: string, size: number, sees: boolean, parts: number, checked: boolean, fits: string }} Offer */
/** @typedef {{ id: string, name: string, where: string, model: string, allowed: boolean }} Service */
/** @typedef {{ program: boolean, graphics: boolean, maybe: boolean, loaded: string, helped: import('./types.js').Helped | null, power: import('./types.js').Power, cards: import('./power.js').Card[], memory: number, models: Here[], owner: boolean, offered: Offered[], services: Service[] }} State */

const GRAPHICS = 'graphics';
const GRAPHICS_PART = 'llama-graphics';
const CHATS = 'chat';
/** A small model that describes pictures. It is also the quickest one for chatting. */
const LIGHT = 'llama-small';
const QUICK = 4 * 1024 ** 3; // Bytes. A processor alone is slow with larger models.

/** @param {Host} host @param {{ about: () => Overview, refresh: () => Promise<unknown> }} place */
export function createModels(host, { about, refresh }) {
  const { h, fill, icon, button } = host;
  /** @type {Record<string, () => HTMLElement>} */
  const places = {
    card: () => h('p', { class: 'chat-fits small' }, icon('circle-check'), t('Fits on the graphics card, so it is fast')),
    both: () => h('p', { class: 'chat-fits small' }, icon('circle-check'), t('Fits partly on the graphics card')),
    memory: () => h('p', { class: 'chat-fits small' }, icon('circle-check'), t('Fits into the memory. The processor does the work.')),
    no: () => h('p', { class: 'chat-fits small' }, icon('info'), t('Too large for this computer')),
  };
  const fits = (/** @type {string} */ where) => places[where]?.();
  const power = createPower(host, { setUp: () => { void setUp(power.element, [GRAPHICS_PART]); }, changed: state => { draw(/** @type {State} */ (/** @type {unknown} */ (state))); void refresh(); } });

  const computer = h('p', { class: 'soft' });
  const here = h('section', { class: 'card stack fill' });
  const catalogue = h('section', { class: 'stack fill chat-catalogue' });
  const found = h('div', { class: 'stack fill', 'aria-live': 'polite' });
  const field = host.textField({ label: t('Name or address on Hugging Face'), help: t('Such as “maker/model-GGUF”, or the address of a file that ends with .gguf. Veil only takes this kind of file, which cannot run anything.'), type: 'text', inputMode: 'url', maxLength: 2000 });
  const other = h('section', { class: 'card stack fill' }, h('h2', {}, t('Another model')), h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void look(); } } }, field.element, h('div', {}, button({ label: t('Look for it'), icon: 'search', type: 'submit' }))), found);
  const services = h('section', { class: 'card stack fill' });
  const element = h('div', { class: 'stack fill chat-models', tabIndex: -1 }, computer, here, power.element, catalogue, other, services);
  /** Jobs that are shown already, so that a change does not begin their card anew. @type {Map<string, HTMLElement>} */
  const cards = new Map();

  /** @param {import('../../../web/static/kit/events.js').Job} job @param {() => void} again @returns {HTMLElement} */
  const follow = (job, again) => {
    const known = cards.get(job.id);
    if (known) return known;
    const card = host.jobCard(job, now => {
      if (now.state !== 'succeeded') return host.jobProblem(now, { label: t('Try again'), run: again });
      queueMicrotask(() => { cards.delete(job.id); void reload(); });
      return [h('p', { class: 'row' }, icon('circle-check'), t('Ready.'))];
    });
    cards.set(job.id, card.element);
    return card.element;
  };

  /** @param {HTMLElement} area @param {string[]} parts */
  const setUp = (area, parts) => host.attempt(async () => { const { job } = await host.api('setup', { parts }); fill(area, follow(job, () => { void setUp(area, parts); })); });

  /** @param {State} state */
  const draw = state => {
    const card = state.cards[0];
    const memory = host.sizeText(state.memory);
    fill(computer, card ? t`This computer has the graphics card ${card.name} with ${host.sizeText(card.size)}, and ${memory} of memory are free.` : t`${memory} of memory are free on this computer.`);
    power.show(state);
    const extra = state.offered.find(({ task }) => task === GRAPHICS);
    const talkers = state.offered.filter(({ task }) => task !== GRAPHICS);
    here.hidden = !state.models.length;
    fill(here, h('h2', {}, t('On this computer')), h('ul', { class: 'list' }, state.models.map(one => h('li', {}, icon(one.sees ? 'image' : 'message-circle'), h('div', { class: 'grow stack stack-none' },
      h('strong', { class: 'any-name' }, one.name), h('span', { class: 'soft small' }, [one.note, host.sizeText(one.size), one.licence, one.sees ? t('Can see pictures') : ''].filter(Boolean).join(' · ')), fits(one.fits),
      one.own && !one.checked && h('span', { class: 'soft small' }, t('Its maker published no checksum, so Veil could not check that it arrived unchanged.'))),
    state.loaded === one.id && h('b', { class: 'badge' }, t('Loaded')),
    state.owner && one.own && button({ label: t('Delete'), about: one.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
      if (await host.ask({ title: t`Delete “${one.name}”?`, text: t`This frees ${host.sizeText(one.size)}. Your chats stay.`, confirm: t('Delete') }) && await host.attempt(() => host.api('forget', { id: one.id }))) { await reload(); element.focus(); }
    } })))));
    const missing = talkers.filter(({ state: now }) => now === 'missing').map(one => (one.id === LIGHT ? { ...one, name: t('Fast and light'), purpose: t('Quick answers to simple questions, also on older computers, and it can see pictures. It knows less than the others. Needs about 1.5 GB of memory.') } : one));
    const open = missing.filter(one => one.unrestricted);
    const usual = missing.filter(({ id, task, unrestricted }) => !unrestricted && (id === LIGHT || task === CHATS));
    const rest = missing.filter(one => !usual.includes(one) && !open.includes(one));
    catalogue.hidden = !state.owner || !missing.length;
    /** The strongest one that runs quickly here, or else the smallest one. */
    const best = [...usual].reverse().find(one => one.fits === 'card' || (one.fits === 'memory' && one.size < QUICK)) || usual[0];
    /** @param {Offered} one */
    const row = one => {
      const area = h('div', { class: 'fill' });
      if (one.job) { const known = cards.get(one.job); if (known) fill(area, known); }
      const parts = [...(state.program ? [] : ['llama-server']), ...(extra && extra !== one && extra.offered && extra.state === 'missing' ? [extra.id] : []), one.id];
      return h('li', { class: 'chat-offer' }, h('div', { class: 'row row-apart' }, h('h3', {}, one.name), one === best && h('b', { class: 'badge' }, t('Suggested'))),
        h('p', { class: 'soft small' }, one.purpose), fits(one.fits), one.unavailable && h('p', { class: 'small' }, one.unavailable),
        h('p', { class: 'soft small' }, one.licence, ' · ', h('a', { href: one.homepage, target: '_blank', rel: 'noopener noreferrer' }, t('Website'))), area,
        one.offered && !area.childElementCount && button({ label: t`Download ${host.sizeText(one.size)}`, about: one.name, icon: 'cloud-download', kind: one === best ? 'primary' : '', onClick: () => { void setUp(area, [...new Set(parts)]); } }));
    };
    fill(catalogue, h('div', { class: 'stack stack-tight' }, h('h2', {}, t('Ready to download')), h('p', { class: 'soft small' }, t('The first download also brings llama.cpp, the free program that runs the models. Veil checks every file.'))), h('ul', { class: 'chat-offers' }, [...usual].map(row)),
      open.length > 0 && h('div', { class: 'stack stack-tight' }, h('h2', {}, t('Without restrictions')), h('p', { class: 'soft small' }, t('Other people changed these models so that they no longer refuse a question. That helps with fiction, medicine, law or security. They can also say things that are wrong, dangerous or not for children, so check what matters, and remember who uses this Veil.'))),
      open.length > 0 && h('ul', { class: 'chat-offers' }, open.map(row)),
      rest.length > 0 && h('details', {}, h('summary', {}, t('Models of Caption that can chat, too')), h('ul', { class: 'chat-offers' }, rest.map(row))));
    other.hidden = !state.owner;
    fill(services, h('h2', {}, t('Services')), h('p', { class: 'soft' }, t('A program on another computer, such as Ollama or LM Studio, or a cloud with your own key.')),
      state.services.length > 0 && h('ul', { class: 'list' }, state.services.map(one => h('li', {}, icon(one.where === 'cloud' ? 'cloud' : one.where === 'home' ? 'house' : 'monitor'), h('div', { class: 'grow stack stack-none' }, h('strong', { class: 'any-name' }, one.name), h('span', { class: 'soft small' }, one.where !== 'cloud' ? t('In your home') : one.allowed ? t('You agreed to send your questions there.') : t('Nothing is sent before you agree.'))),
        one.where === 'cloud' && button({ label: one.allowed ? t('Do not send any more') : t('Agree…'), about: one.name, onClick: async () => {
          const id = about().models.find(({ service }) => service === one.id)?.id || `service:${one.id}/`;
          if (one.allowed ? await host.attempt(() => host.api('allow', { model: id, allowed: false })) : await agree(host, id, about().models)) await reload();
        } })))),
      state.owner ? h('div', {}, h('a', { class: 'button', href: '#/settings/services' }, icon('cloud'), t('Connect a service'))) : !state.services.length && h('p', { class: 'soft' }, t('The owner of this Veil can connect one.')));
  };
  const reload = async () => {
    await host.attempt(async () => {
      const focused = document.activeElement instanceof HTMLElement && element.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') || document.activeElement.textContent : '';
      draw(await host.api('models'));
      if (focused && document.activeElement === document.body) /** @type {HTMLElement | undefined} */ ([...element.querySelectorAll('button, a')].find(one => (one.getAttribute('aria-label') || one.textContent) === focused))?.focus({ preventScroll: true });
    });
    await refresh();
  };

  const look = async () => {
    const address = field.input.value.trim();
    if (!address) { field.input.focus(); return; }
    host.showLoading(found);
    try {
      const { page } = /** @type {{ page: { title: string, licence: string, home: string, offers: Offer[] } }} */ (await host.api('look', { address }));
      const eyes = page.offers.filter(({ sees }) => sees);
      const eye = eyes.sort((one, two) => one.size - two.size)[0];
      const offers = page.offers.filter(({ sees }) => !sees);
      /** What most people want: the largest one that fits well. */
      const best = [...offers].sort((one, two) => two.size - one.size).find(one => one.fits === 'card') || [...offers].sort((one, two) => two.size - one.size).find(one => one.fits !== 'no');
      fill(found, h('h3', { class: 'any-name' }, page.title), h('p', { class: 'soft small' }, page.licence ? t`Licence: ${page.licence}` : t('The page does not name a licence. Look at it before you use the model.'), ' · ', h('a', { href: page.home, target: '_blank', rel: 'noopener noreferrer' }, t('Open its page'))),
        h('p', { class: 'soft' }, t('The same model in several sizes. Smaller ones are faster and a little less exact.')),
        h('ul', { class: 'list' }, offers.map(one => {
          const area = h('div', { class: 'fill' });
          const get = () => host.attempt(async () => { const { job } = await host.api('fetch', { address, name: one.name, eye: eye?.name || '' }); fill(area, follow(job, () => { void get(); })); });
          return h('li', {}, h('div', { class: 'grow stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('strong', { class: 'any-name' }, one.quant || one.name), h('div', { class: 'row' }, one === best && h('b', { class: 'badge' }, t('Suggested')), button({ label: t`Download ${host.sizeText(one.size + (eye?.size || 0))}`, about: one.quant || one.name, icon: 'cloud-download', disabled: one.fits === 'no', onClick: () => { void get(); } }))),
            fits(one.fits), one.parts > 1 && h('span', { class: 'soft small' }, many(one.parts, '{n} file', '{n} files')), area));
        })), eye && h('p', { class: 'soft small' }, t('The part with which it sees pictures is downloaded, too.')));
    } catch (error) { fill(found, h('p', { class: 'problem', role: 'alert' }, host.explain(error))); }
  };
  return { element, show: reload };
}
