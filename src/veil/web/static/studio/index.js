/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The studio for people who write addons. It is only loaded when somebody opens it.

import { api } from '../kit/api.js';
import { emptyState } from '../kit/dialog.js';
import { explain, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { buildPart } from './build.js';
import { lookPart } from './look.js';
import { mapPart } from './map.js';
import { sharePart } from './share.js';

const PARTS = [['', t('How it works')], ['build', t('Plan yours')], ['look', t('Look')], ['share', t('Share it')]];
const GUIDE = 'https://github.com/lkotlarenko/Veil/blob/main/docs/ADDON_SDK.md';

/** @param {{ href: string }} [demo] */
export function studioPage(demo) {
  /** @type {{ element: HTMLElement, stop?: () => void } | null} */
  let part = null;
  let current = '-';
  const tabs = h('nav', { class: 'choice', 'aria-label': t('Parts of the studio') }, PARTS.map(([name, label]) => h('a', { href: `#/settings/studio${name && `/${name}`}` }, label)));
  const place = h('div', {});
  const element = h('div', { class: 'studio stack fill' }, h('a', { class: 'button quiet studio-back', href: '#/settings/advanced' }, icon('arrow-left'), t('Back to the settings')), h('h2', { class: 'studio-title' }, t('Build an addon')),
    h('p', { class: 'soft' }, t('Make a tool of your own for Veil. You need some JavaScript, and nothing else.'), ' ', h('a', { href: GUIDE, target: '_blank', rel: 'noopener noreferrer' }, t('The whole guide'))), tabs, place);

  /** @returns {Promise<{ element: HTMLElement, stop?: () => void }>} */
  async function build() {
    if (demo) return { element: emptyState({ icon: 'monitor', title: t('This is part of the desktop app'), text: t('There you plan an addon with a few switches, see the question that people will get, and download the first files.'), action: { label: t('Get Veil'), icon: 'download', run: () => { location.assign(demo.href); } } }) };
    try { return buildPart(await api('/api/studio')); } catch (error) { return { element: h('p', { class: 'problem' }, explain(error)) }; }
  }
  /** @param {string} name */
  async function open(name) {
    const next = PARTS.some(([known]) => known === name) ? name : '';
    if (next === current) return;
    current = next;
    part?.stop?.();
    part = null;
    [...tabs.children].forEach((tab, index) => { if (PARTS[index][0] === next) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current'); });
    /** @type {{ element: HTMLElement, stop?: () => void }} */
    const made = next === 'build' ? await build() : next === 'look' ? lookPart() : next === 'share' ? sharePart(!!demo) : mapPart();
    if (next !== current) { made.stop?.(); return; }
    part = made;
    fill(place, made.element);
  }
  return { element, open, stop: () => { part?.stop?.(); current = '-'; } };
}
