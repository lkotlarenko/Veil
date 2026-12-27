/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Pictures in Notes: sending them, looking at them in full size, copying them and handing them to other tools.

import { t } from '../../kit/i18n.js';
import { soundsIn } from './sounds.js';

/** @typedef {{ id: string, name: string, file: string, size: number, width: number, height: number, full: string, small: string, download: string, moving?: boolean }} Picture */

const MOST = 20;
const IN_TEXT = /!\[[^[\]\n]{0,200}\]\(image:([0-9a-f]{32})\)/g;
const FILES = /!\[[^[\]\n]{0,200}\]\((?:image|sound):[0-9a-f]{32}\)/g;

/** How a note names a picture. @param {{ id: string, name: string }} picture */
export const written = ({ id, name }) => `![${name}](image:${id})`;

/** The ids of the pictures of a note, in their order. @param {string} body */
export const picturesOf = body => [...new Set([...body.matchAll(IN_TEXT)].map(([, id]) => id))];

/** The text of a note with only the names of its pictures and sounds. @param {string} body */
export const withoutFiles = body => body.replace(FILES, text => text.slice(2, text.lastIndexOf('](')));

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createPictures(host) {
  const { h, button } = host;
  /** What Veil said about pictures. @type {Map<string, Picture>} */
  const known = new Map();
  /** @param {Picture[]} list */
  const learn = list => { for (const picture of list) known.set(picture.id, picture); };

  /** Send pictures, one after the other. @param {File[]} files @param {{ share?: boolean, sent?: (picture: Picture) => void }} options */
  const send = async (files, { share = false, sent = () => {} }) => {
    if (files.length > MOST) { host.toast(t`Choose up to ${MOST} pictures at once.`, { problem: true }); return; }
    for (const file of files) {
      const done = await host.attempt(async () => {
        const { picture } = await host.upload('picture', { name: file.name || t('Picture'), ...(share ? { share: '1' } : {}) }, file, () => {}, new AbortController().signal);
        learn([picture]);
        sent(picture);
      });
      if (!done) return;
    }
  };

  /** A button that opens the pictures or the camera of the device. @param {string} label @param {(files: File[]) => void} chosen */
  const picker = (label, chosen) => {
    const input = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true, on: { change: () => { chosen([...(input.files || [])]); input.value = ''; } } });
    return h('span', {}, button({ label, icon: 'image-plus', onClick: () => { void host.openFiles(input); } }), input);
  };

  /** Take pictures and sounds that are pasted or dropped there. @param {HTMLElement} element @param {(files: File[]) => void} chosen @param {(files: File[]) => void} heard */
  const take = (element, chosen, heard) => {
    element.addEventListener('paste', event => {
      const files = host.picturesIn(event.clipboardData);
      // Programs for texts and tables put a picture of the text next to it. Then the text is meant.
      if (files.length && !event.clipboardData?.types.includes('text/plain')) { event.preventDefault(); chosen(files); }
      const sounds = soundsIn(event.clipboardData);
      if (sounds.length && !files.length) { event.preventDefault(); heard(sounds); }
    });
    element.addEventListener('dragover', event => { if (event.dataTransfer?.types.includes('Files')) event.preventDefault(); });
    element.addEventListener('drop', event => {
      if (!event.dataTransfer?.types.includes('Files')) return;
      event.preventDefault();
      const files = host.picturesIn(event.dataTransfer);
      const sounds = soundsIn(event.dataTransfer);
      if (files.length) chosen(files);
      if (sounds.length) heard(sounds);
      if (!files.length && !sounds.length) host.toast(t('Notes takes pictures and sounds. Use Drop for other files.'));
    });
  };

  /** @param {Picture} picture */
  const pass = picture => host.sendTo([{ id: `image-${picture.id}`, name: picture.file, kind: 'image', size: picture.size, thumb: picture.small }], [], { save: true });

  /** Copy a picture. Other programs take only still ones from a browser. @param {Picture} picture */
  const copy = picture => (picture.moving ? host.copyPicture(picture.full, t('The first picture was copied. Download the file to keep it moving.')) : host.copyPicture(picture.full));

  /** Only a picture that moves needs more than its address. @param {Picture} picture */
  const motion = picture => (picture.moving ? { name: picture.file, ref: `${host.addon.id}:image-${picture.id}` } : { name: picture.name });

  /** Look at pictures in full size. @param {string[]} ids @param {string} first */
  const open = (ids, first) => {
    const list = ids.flatMap(id => known.get(id) || []);
    return host.openViewer({
      count: () => list.length,
      item: index => ({ ...motion(list[index]), sources: [{ url: list[index].full, kind: 'image' }], download: list[index].download }),
      actions: [{ label: t('Copy'), icon: 'copy', run: index => copy(list[index]) }, { label: t('Use in another tool'), icon: 'wrench', run: index => pass(list[index]) }],
    }, Math.max(0, list.findIndex(({ id }) => id === first)));
  };

  /** A small picture that opens in full size. @param {string} id @param {string} name how the note calls it @param {() => string[]} others the ids of all pictures around it */
  const preview = (id, name, others) => {
    const picture = known.get(id);
    if (!picture) return h('span', { class: 'notes-missing' }, host.icon('image-off'), t`${name || t('Picture')}: this picture is missing.`);
    const image = h('img', { src: picture.small, alt: '', width: picture.width, height: picture.height, loading: 'lazy' });
    const show = h('button', { type: 'button', class: 'notes-picture', 'aria-label': t`Show ${name || t('the picture')} in full size`, on: { click: () => { void open(others(), id); } } }, image);
    if (!picture.moving) return show;
    return h('span', { class: 'notes-moving' }, show, host.movingPreview({ still: picture.small, moving: picture.full, name: name || t('the picture'), image }).button);
  };
  return { learn, send, picker, take, pass, copy, preview };
}
