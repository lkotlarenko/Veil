/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Texts, links, code, pictures and sounds that every device sees at once.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createPictures, written } from './pictures.js';
import { createSounds, heardAs } from './sounds.js';

/**
 * @typedef {{ id: number, text: string, image: import('./pictures.js').Picture | null, sound?: import('./sounds.js').Sound | null, pinned: boolean, created: number, expires: number | null }} Clip
 * @typedef {{ clips: Clip[], keep: string }} State
 */

const FEW = 4;
const LONG = 400; // Characters after which a text is folded.
const KEEP = /** @type {[string, string][]} */ ([['Until I delete them', t('Keep')], ['1 hour', t('1 hour')], ['24 hours', t('24 hours')]]);

/** Whether a text looks like a program, a command or data. @param {string} text */
export function looksLikeCode(text) {
  const lines = text.split('\n').slice(0, 200);
  const signs = lines.filter(line => /[;{}]\s*$|^\s*(?:<\/?\w|[}\])]|import |from \w+ import|def |function |const |let |var |class |return\b|if ?\(|for ?\(|#include|\$ |[\w.-]+\s*[:=]\s*["'[{\d])/.test(line)).length;
  return signs > 0 && signs >= lines.filter(line => line.trim()).length / 3;
}

/** @param {number} seconds */
function span(seconds) {
  for (const [length, say] of /** @type {[number, (count: number) => string][]} */ ([
    [86400, count => many(count, '{n} day', '{n} days')], [3600, count => many(count, '{n} hour', '{n} hours')], [60, count => many(count, '{n} minute', '{n} minutes')]])) {
    const count = Math.round(seconds / length);
    if (count >= 1) return say(count);
  }
  return '';
}

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createClips(host) {
  const { h, fill, button } = host;
  const pictures = createPictures(host);
  const sounds = createSounds(host);
  let everything = false;
  /** Texts that are shown whole. @type {Set<number>} */
  const whole = new Set();
  const area = host.textField({ label: t('A text, a link or some code'), multiline: true, rows: 3, maxLength: 100_000, on: {
    keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); void share(area.input.value); } },
  } });
  /** @param {File[]} files */
  const shareFiles = async files => { await pictures.send(files, { share: true }); await live.reload(); };
  /** @param {File[]} files */
  const shareSounds = async files => { await sounds.send(files, { share: true, sent: () => live.reload() }); };
  /** @param {string} text */
  const share = async text => {
    if (!text.trim()) { host.toast(t('There is no text yet.')); host.focusElement(area.input); return; }
    if (await host.attempt(async () => { await host.api('share', { text }); await live.reload(); })) { area.input.value = ''; host.focusElement(area.input); }
  };
  const paste = async () => {
    let text = '';
    try {
      const items = navigator.clipboard.read ? await navigator.clipboard.read() : [];
      const item = items.find(({ types }) => types.some(type => type.startsWith('image/')) && !types.includes('text/plain'));
      if (item) {
        const type = item.types.find(name => name.startsWith('image/')) || '';
        await shareFiles([new File([await item.getType(type)], t('Picture'), { type })]);
        return;
      }
      text = await navigator.clipboard.readText();
    } catch {
      host.toast(t('This browser does not let a page read what you copied. Touch the text field and paste there.'), { problem: true });
      host.focusElement(area.input);
      return;
    }
    await share(text);
  };
  const keep = h('div');
  const list = h('ul', { class: 'list notes-clips' });
  const status = h('p', { class: 'soft', role: 'status' });
  const rest = button({ label: '', onClick: () => { everything = !everything; const state = live.value(); if (state) draw(state); } });
  const clear = button({ label: t('Delete all that are not pinned'), icon: 'trash', kind: 'quiet', onClick: async () => {
    if (await host.ask({ title: t('Delete everything that you shared?'), text: t('What is pinned stays.'), confirm: t('Delete') })) await change('unshare', { all: true });
  } });
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = (path, data) => host.attempt(async () => { await host.api(path, data); await live.reload(); });

  /** @param {Clip} clip */
  const row = clip => {
    const long = clip.text.length > LONG || clip.text.split('\n').length > 8;
    const open = whole.has(clip.id);
    const link = host.webAddress(clip.text) && !/\s/.test(clip.text.trim());
    const { image, sound } = clip;
    const about = image ? image.name : sound ? sound.name : clip.text.trim().replace(/\s+/g, ' ').slice(0, 40);
    const about2 = [image ? `${image.moving ? t('Moving picture') : t('Picture')}, ${image.width} × ${image.height}` : sound ? t('Sound') : link ? t('Link') : looksLikeCode(clip.text) ? t('Code') : t('Text'), new Date(clip.created * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' }),
      clip.expires && t`deleted in ${span(clip.expires - Date.now() / 1000) || t('less than a minute')}`].filter(Boolean).join(' · ');
    return h('li', { data: { clip: clip.id, item: `clip/${clip.id}` }, class: 'notes-clip' },
      image ? pictures.preview(image.id, image.name, () => (live.value()?.clips || []).flatMap(item => item.image?.id || []))
        : sound ? sounds.view(sound.id, sound.name) : h('p', { class: `notes-text ${looksLikeCode(clip.text) && !link ? 'code' : ''} ${long && !open ? 'folded' : ''}` }, host.linked(clip.text)),
      long && button({ label: open ? t('Show less') : t('Show all'), about, kind: 'quiet', onClick: () => { if (!whole.delete(clip.id)) whole.add(clip.id); const state = live.value(); if (state) draw(state); } }),
      h('div', { class: 'row row-apart' }, h('p', { class: 'soft small' }, about2), h('div', { class: 'row' },
        !sound && button({ label: t('Copy'), about, icon: 'copy', onClick: () => { void (image ? pictures.copy(image) : host.copyText(clip.text)); } }),
        (image || sound) && h('a', { class: 'button quiet icon-only', href: (image || sound)?.download, download: '', 'aria-label': t`Download: ${about}`, title: t('Download') }, host.icon('download')),
        (image || sound) && button({ label: t('Use in another tool'), about, icon: 'wrench', iconOnly: true, kind: 'quiet', onClick: () => (sound ? sounds.pass(sound) : image && pictures.pass(image)) }),
        button({ label: t('Keep as a note'), about, icon: 'notebook-pen', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => { await host.api('save', { body: image ? written(image) : sound ? heardAs(sound) : clip.text }); host.toast(t('Kept as a note.')); }) }),
        button({ label: clip.pinned ? t('Unpin') : t('Pin'), about, icon: 'pin', iconOnly: true, kind: 'quiet', pressed: clip.pinned, onClick: () => change('pin', { id: clip.id, pinned: !clip.pinned }) }),
        button({ label: t('Delete'), about, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => change('unshare', { id: clip.id }) }))));
  };

  /** @param {State} state */
  const draw = ({ clips, keep: now }) => {
    pictures.learn(clips.flatMap(clip => clip.image || []));
    sounds.learn(clips.flatMap(clip => clip.sound || []));
    sounds.only(clips.flatMap(clip => clip.sound?.id || []));
    // The list is made again, so remember which button of which text had the focus.
    const active = document.activeElement instanceof HTMLElement && list.contains(document.activeElement) ? document.activeElement : null;
    const old = active?.closest('li');
    const at = old ? [...list.children].indexOf(old) : -1;
    const which = old && active ? [...old.querySelectorAll('button, a')].indexOf(active) : -1;
    const shown = everything ? clips : clips.slice(0, Math.max(FEW, clips.filter(clip => clip.pinned).length));
    fill(list, shown.map(row));
    if (old) {
      const same = list.querySelector(`[data-clip="${old.dataset.clip}"]`);
      const next = same || list.children[Math.min(at, list.children.length - 1)];
      host.focusElement(/** @type {HTMLElement} */ ((same && same.querySelectorAll('button, a')[which]) || next?.querySelector('button') || area.input));
    }
    fill(status, clips.length ? '' : t('Share a text, a picture or a sound here. It appears at once on every device that is logged in.'));
    rest.hidden = clips.length <= FEW || (!everything && shown.length === clips.length);
    fill(rest, everything ? t('Show fewer') : t`Show all ${clips.length}`);
    clear.hidden = !clips.some(clip => !clip.pinned);
    if (!keep.contains(document.activeElement)) fill(keep, host.choiceField({ label: t('Delete what you share after'), options: KEEP.map(([value, name]) => [value, value === KEEP[0][0] ? t('Never') : name]), value: now, onChange: value => { void host.attempt(async () => { await host.saveSettings({ keep: value }); await live.reload(); }); } }));
  };
  const live = host.live(() => host.api('clips'), draw);
  const element = h('section', { class: 'card stack fill' }, h('h2', {}, t('On all your devices')), area.element,
      h('div', { class: 'row' }, button({ label: t('Share'), icon: 'send', kind: 'primary', onClick: () => share(area.input.value) }), button({ label: t('Paste and share'), icon: 'clipboard-paste', onClick: paste }), pictures.picker(t('Picture'), files => { void shareFiles(files); }), sounds.picker(files => { void shareSounds(files); })),
      sounds.progress, status, list, h('div', { class: 'row' }, rest, clear), h('details', {}, h('summary', {}, t('Delete by itself')), keep));
  pictures.take(element, files => { void shareFiles(files); }, files => { void shareSounds(files); });
  /** @param {boolean} [all] show old ones as well */
  const load = (all = false) => { everything ||= all; return live.reload(); };
  return { load, element, sounds };
}
