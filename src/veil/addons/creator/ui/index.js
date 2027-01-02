/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of the Addon Creator: the projects, and one of them with its parts and the preview beside it.

import { t } from '../../kit/i18n.js';
import { createCode } from './code.js';
import { createData } from './data.js';
import { createDesigner } from './designer.js';
import { createDesk } from './desk.js';
import { createFacts } from './facts.js';
import { createPreview } from './preview.js';
import { createProjects } from './projects.js';
import { createShare } from './share.js';
import { createWords } from './words.js';

/** @type {[string, string, string][]} */
const TABS = [['pages', 'layout-dashboard', t('Pages')], ['data', 'database', t('Data')], ['about', 'info', t('About')], ['words', 'languages', t('Languages')], ['code', 'code-xml', t('Code')], ['share', 'share-2', t('Check and share')], ['preview', 'eye', t('Preview')]];
const WIDE = 64; // Root lengths, from which the preview fits beside the rest.

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, button, icon } = host;
  /** @type {import('./desk.js').State | null} */
  let state = null;
  /** @type {ReturnType<typeof createProjects> | null} */
  let projects = null;
  /** @type {ReturnType<typeof createDesk> | null} */
  let desk = null;
  /** @type {Record<string, import('./desk.js').View>} */
  let views = {};
  /** @type {ReturnType<typeof createPreview> | null} */
  let preview = null;
  /** One for all projects, so that their drafts never get into each other's way. @type {Awaited<ReturnType<import('./desk.js').Host['workshop']>> | null} */
  let kit = null;
  let open = '';
  let tab = '';
  let wide = false;

  const title = h('h1', { tabIndex: -1, class: 'grow cut' }, host.addon.name);
  const back = button({ label: t('All projects'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: () => host.go('') });
  const saved = h('p', { class: 'soft small', role: 'status' });
  const undo = button({ label: t('Undo'), icon: 'undo-2', iconOnly: true, kind: 'quiet', onClick: () => desk?.undo() });
  const redo = button({ label: t('Redo'), icon: 'redo-2', iconOnly: true, kind: 'quiet', onClick: () => desk?.redo() });
  const head = h('div', { class: 'row mk-head' }, back, title, saved, undo, redo);
  const tabs = h('nav', { class: 'mk-tabs', 'aria-label': t('Parts of the project') });
  const place = h('div', { class: 'mk-place' });
  const beside = h('div', { class: 'mk-beside' });
  const body = h('div', { class: 'mk-body' }, place, beside);
  fill(host.root, h('div', { class: 'stack fill mk' }, head, tabs, body));

  // Inside a field, these keys belong to what somebody writes there.
  host.root.addEventListener('keydown', event => {
    if (!desk || !(event.ctrlKey || event.metaKey) || event.altKey || (event.target instanceof Element && event.target.closest('input, textarea, select'))) return;
    const again = event.key === 'y' || (event.key.toLowerCase() === 'z' && event.shiftKey);
    if (event.key !== 'z' && !again) return;
    event.preventDefault();
    if (again) desk.redo(); else desk.undo();
  });
  const showState = () => { undo.disabled = !desk?.canUndo(); redo.disabled = !desk?.canRedo(); };
  const measure = () => host.root.clientWidth >= WIDE * parseFloat(getComputedStyle(document.documentElement).fontSize);
  const size = new ResizeObserver(() => { if (open && host.root.isConnected && measure() !== wide) { wide = measure(); arrange(); } });
  size.observe(host.root);
  host.signal.addEventListener('abort', () => size.disconnect());

  /** The preview stands beside the rest, or has a place of its own. */
  function arrange() {
    if (!preview) return;
    const shown = wide ? tab !== 'share' && tab !== 'words' : tab === 'preview';
    body.toggleAttribute('data-wide', wide && shown);
    host.root.querySelector('.mk')?.toggleAttribute('data-wide', wide);
    if (shown) { const target = wide ? beside : place; if (preview.element.parentElement !== target) { fill(target, preview.element); preview.show?.(''); } } else if (preview.element.isConnected) { preview.element.remove(); preview.hide?.(); }
  }
  function drawTabs() {
    fill(tabs, TABS.map(([name, sign, label]) => h('a', { href: `#/creator/p/${open}/${name}`, class: name === 'preview' ? 'mk-only-small' : '', 'aria-current': name === tab ? 'page' : null }, icon(sign), h('span', {}, label))));
  }

  /** @param {string} id */
  async function openProject(id) {
    if (open === id && desk) return;
    close();
    kit ||= await host.workshop();
    const own = createDesk(host, kit, /** @type {import('./desk.js').State} */ (state), {
      state: (text, saving) => { fill(saved, text); showState(); preview?.waits(saving); },
      saved: () => { title.textContent = own.project().project.name; views[tab]?.changed?.(); preview?.later(); },
      redraw: () => { views[tab]?.show?.(''); showState(); },
      page: name => preview?.page(name === own.design().pages[0]?.id ? '' : name),
    });
    await own.open(id);
    desk = own;
    open = id;
    preview = createPreview(own);
    const go = (/** @type {string} */ path) => host.go(`p/${id}/${path}`);
    views = { pages: createDesigner(own), data: createData(own), about: createFacts(own), words: createWords(own), code: createCode(own), share: createShare(own, go), preview };
    fill(saved);
    showState();
  }
  function close() {
    desk?.flush();
    if (tab) views[tab]?.hide?.();
    preview?.hide?.();
    if (preview) void kit?.change(() => host.api('stop', {})).catch(() => {});
    desk = null; preview = null; views = {}; open = ''; tab = '';
    fill(beside);
  }
  /** What the builder cannot show, and the way to go on. */
  const onlyCode = () => host.emptyState({ icon: 'code-xml', title: t('This project is code now'), text: `${desk?.project().design_problem} ${t('You can go on in the code. Nothing of it is lost.')}`, action: { label: t('Open the code'), run: () => host.go(`p/${open}/code/ui/design.js`) } });

  async function load() { state = await host.api('state'); projects?.draw(/** @type {import('./desk.js').State} */ (state)); }
  host.onChange(() => { if (host.root.isConnected && state && !open) void load().catch(() => {}); });
  host.onAction(host.root, ({ action }) => { if (action !== 'back' || !open) return false; host.go(''); return true; });

  return {
    show: async path => {
      const [first = '', id = '', wanted = '', ...rest] = path.split('/');
      if (!state || first !== 'p') { await load(); }
      const known = /** @type {import('./desk.js').State} */ (state);
      head.hidden = false;
      const inside = first === 'p' && !!id;
      [back, saved, undo, redo, tabs].forEach(item => { item.hidden = !inside; });
      if (!inside) {
        close();
        title.textContent = host.addon.name;
        body.removeAttribute('data-wide');
        projects ||= createProjects(host, known, project => host.go(`p/${project}`));
        projects.draw(known);
        fill(place, projects.element);
        if (first === 'new') void projects.ask();
        return;
      }
      if (open !== id) {
        title.textContent = known.projects.find(one => one.id === id)?.name || host.addon.name;
        fill(place, h('p', { class: 'row', role: 'status' }, h('span', { class: 'spinner' }), t('One moment…')));
      }
      try { await openProject(id); } catch (error) { host.toast(host.explain(error), { problem: true }); host.go(''); return; }
      const own = /** @type {ReturnType<typeof createDesk>} */ (desk);
      const next = TABS.some(([name]) => name === wanted) ? wanted : 'pages';
      wide = measure();
      if (tab && tab !== next) { views[tab]?.hide?.(); own.flush(); await own.done(); }
      tab = next === 'preview' && wide ? 'pages' : next;
      title.textContent = own.project().project.name;
      drawTabs();
      const blocked = ['pages', 'data'].includes(tab) && !own.project().design;
      if (tab !== 'preview') { fill(place, blocked ? onlyCode() : views[tab].element); if (!blocked) views[tab].show?.(rest.join('/')); }
      arrange();
      const now = tabs.querySelector('[aria-current]');
      now?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    },
    hide: () => { desk?.flush(); if (tab) views[tab]?.hide?.(); preview?.hide?.(); preview?.element.remove(); },
    canClose: () => !open,
    settingsChanged: () => {},
  };
}
