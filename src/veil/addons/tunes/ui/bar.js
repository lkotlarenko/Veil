/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The player at the bottom of every page of Tunes.

import { t } from '../../kit/i18n.js';
import { clock, pictureOf } from './parts.js';

/** @param {import('./parts.js').Kit} kit */
export function createBar(kit) {
  const { host, player } = kit;
  const { h, fill, icon, button } = host;
  const art = h('span', { class: 'tn-bar-art' });
  const title = h('span', { class: 'cut tn-title' });
  const about = h('span', { class: 'cut soft small' });
  const line = h('progress', { class: 'tn-line', max: 1, value: 0, 'aria-hidden': 'true' });
  const open = h('button', { type: 'button', class: 'tn-bar-song', on: { click: () => host.go('now') } }, art, h('span', { class: 'tn-text' }, title, about));
  const play = h('button', { type: 'button', class: 'button icon-only primary', data: { play: '' }, on: { click: () => player.toggle() } });
  const element = h('section', { class: 'tn-bar no-print', hidden: true, 'aria-label': t('Player') }, line, open, h('div', { class: 'tn-bar-buttons' },
    button({ label: t('Previous song'), icon: 'skip-back', iconOnly: true, kind: 'quiet tn-wide', onClick: () => player.previous() }), play, button({ label: t('Next song'), icon: 'skip-forward', iconOnly: true, kind: 'quiet', onClick: () => player.next() })));
  let away = false;
  let key = '';
  const track = () => {
    const now = player.current();
    element.hidden = away || !now;
    if (!now || key === now.key) return;
    key = now.key;
    fill(art, pictureOf(kit, now.art, now.kind === 'song' ? 'music' : 'podcast'));
    fill(title, now.title);
    open.setAttribute('aria-label', t`Open the player: ${now.title}`);
  };
  const time = () => {
    if (element.hidden) return;
    const [at, all] = [player.place(), player.length()];
    line.max = all || 1;
    line.value = Math.min(at, all || 1);
    fill(about, [player.current()?.artist, `${clock(at)} / ${clock(all)}`].filter(Boolean).join(' · '));
  };
  const state = () => {
    const on = player.playing();
    if (play.dataset.on === String(on)) return;
    play.dataset.on = String(on);
    fill(play, icon(on ? 'pause' : 'play'));
    play.title = on ? t('Pause') : t('Play');
    play.setAttribute('aria-label', play.title);
  };
  player.on(news => { if (news === 'track') track(); if (news === 'time' || news === 'track') time(); if (news === 'state' || news === 'track') state(); });
  state();
  return { element, /** The big player shows the same. */ hide: (/** @type {boolean} */ hide) => { away = hide; track(); time(); } };
}
