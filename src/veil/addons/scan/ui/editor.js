/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One page: move the corners, choose a look, turn it, and see the result at once.

import { t } from '../../kit/i18n.js';
import { createCorners } from './corners.js';
import { EDGE, sendResult } from './document.js';
import { draw, openPhoto, pack } from './engine.js';
import { WHOLE } from './find.js';

/** @typedef {import('./flatten.js').Recipe} Recipe */
/** @typedef {import('./document.js').Page} Page */

const LOOKS = /** @type {[import('./flatten.js').Look, string][]} */ ([['colour', t('Colour')], ['grey', t('Grey')], ['black', t('Black and white')], ['photo', t('Like the photo')]]);
const PREVIEW = 900;
const PAUSE = 80;

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createEditor(host) {
  const { h, fill, button } = host;
  /** @type {Page | null} */
  let page = null;
  /** @type {import('./engine.js').Photo | null} */
  let photo = null;
  /** @type {Recipe} */
  let recipe = { corners: WHOLE, look: 'colour', turn: 0 };
  let run = 0;
  /** @type {number | undefined} */
  let timer;

  const corners = createCorners(host, { changed: next => { recipe = { ...recipe, corners: next }; preview(); } });
  const result = h('div', { class: 'scan-result', role: 'img', 'aria-label': t('How the page will look') });
  const looks = h('div');
  const status = h('p', { class: 'soft small', role: 'status' });
  const save = button({ label: t('Save'), icon: 'check', kind: 'primary', onClick: async () => {
    const [opened, now] = [photo, page];
    if (!opened || !now) return;
    save.disabled = true;
    fill(status, t('Making the page …'));
    if (await host.attempt(async () => { await sendResult(host, now, recipe, await pack(await opened.make(recipe, EDGE))); })) back();
    fill(status);
    save.disabled = false;
  } });
  const back = () => host.go(page ? `document/${page.document}` : '');
  const turn = (/** @type {number} */ by) => { recipe = { ...recipe, turn: (recipe.turn + by + 4) % 4 }; preview(); };
  /** @param {import('./find.js').Corners} next */
  const use = next => { recipe = { ...recipe, corners: next }; corners.set(next); preview(); };
  const tools = h('div', { class: 'row' },
    button({ label: t('Find the paper'), icon: 'scan-line', onClick: async () => { const found = await photo?.find(); if (found) use(found); else host.toast(t('No paper was found. Please move the corners yourself.')); } }),
    button({ label: t('Whole photo'), icon: 'maximize', onClick: () => use(WHOLE) }));
  const turns = h('div', { class: 'row' },
    button({ label: t('Turn left'), icon: 'rotate-ccw', iconOnly: true, onClick: () => turn(-1) }),
    button({ label: t('Turn right'), icon: 'rotate-cw', iconOnly: true, onClick: () => turn(1) }));
  const element = h('div', { class: 'stack fill' },
    h('div', {}, button({ label: t('All pages'), icon: 'arrow-left', kind: 'quiet', onClick: () => back() })),
    h('h1', { tabIndex: -1 }, t('Change the page')),
    h('div', { class: 'scan-editor' },
      h('section', { class: 'card stack fill' }, h('h2', {}, t('Photo')), h('p', { class: 'soft small' }, t('Drag the corners onto the corners of the paper. With keys or a gamepad, press on a corner to take it, then move it with the arrows.')), corners.element, tools),
      h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Page')), turns), looks, result, h('div', { class: 'row' }, save, status))));

  const preview = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const mine = run += 1;
      try {
        const made = await photo?.make(recipe, PREVIEW);
        if (made && mine === run) fill(result, draw(made));
      } catch (error) { if (mine === run && photo) fill(status, host.explain(error)); }
    }, PAUSE);
  };
  const leave = () => { run += 1; clearTimeout(timer); photo?.close(); photo = null; page = null; };
  return {
    element, leave,
    /** @param {number} id */
    show: async id => {
      leave();
      const mine = run;
      fill(result, h('p', { class: 'soft' }, t('Opening the photo …')));
      await host.attempt(async () => {
        const reply = /** @type {{ page: Page }} */ (await host.api(`page?id=${id}`));
        const opened = await openPhoto(reply.page.addresses.photo);
        if (mine !== run) { opened.close(); return; }
        [page, photo] = [reply.page, opened];
        corners.photo(page.addresses.photo);
        recipe = page.recipe || { corners: await opened.find() || WHOLE, look: 'colour', turn: 0 };
        fill(looks, host.choiceField({ label: t('Look'), options: LOOKS, value: recipe.look, onChange: look => { recipe = { ...recipe, look }; preview(); } }));
        use(recipe.corners);
      });
    },
  };
}
