/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How somebody looks to the others: the own name, colour and picture, and the greeting on the homepage.

import { pickOne } from '../components/file-picker.js';
import { sliderField } from '../components/slider-field.js';
import { colourField } from '../components/when-fields.js';
import { attempt } from '../kit/attempt.js';
import { api, apiPicture } from '../kit/api.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { avatar } from './person.js';
import { section } from './settings-parts.js';

/** @typedef {import('./settings-addons.js').Person} Person */
/** @typedef {import('./home-choices.js').Shell} Shell */

/** The side of the square that Veil keeps. */
const EDGE = 256;
/** How large the square is on the page, in the pixels of the canvas. */
const STAGE = 512;
const MOST = 400;

/**
 * Cut a square out of a picture. People move it with a finger, a mouse or the sliders.
 * @param {ImageBitmap} picture
 * @returns {Promise<string>} a small picture as base64, or nothing if somebody changed their mind
 */
async function cutOut(picture) {
  const canvas = h('canvas', { class: 'portrait', width: STAGE, height: STAGE, 'aria-hidden': 'true' });
  const least = Math.max(1 / picture.width, 1 / picture.height);
  const cut = { size: 100, x: 50, y: 50 };
  let result = '';
  /** @param {HTMLCanvasElement} target */
  const draw = target => {
    const context = target.getContext('2d');
    if (!context) return;
    const scale = least * target.width * cut.size / 100;
    const [width, height] = [picture.width * scale, picture.height * scale];
    context.imageSmoothingQuality = 'high';
    context.clearRect(0, 0, target.width, target.height);
    context.drawImage(picture, (target.width - width) * cut.x / 100, (target.height - height) * cut.y / 100, width, height);
  };
  const slider = (/** @type {string} */ label, /** @type {'size' | 'x' | 'y'} */ name, /** @type {number} */ min, /** @type {number} */ max, /** @type {number} */ usual) => sliderField({ label, min, max, value: usual, usual, text: value => `${Math.round(value)} %`, changed: value => { cut[name] = value; draw(canvas); } });
  const [size, across, down] = [slider(t('Size'), 'size', 100, MOST, 100), slider(t('Left and right'), 'x', 0, 100, 50), slider(t('Up and down'), 'y', 0, 100, 50)];
  /** @type {{ x: number, y: number } | null} */
  let held = null;
  const move = (/** @type {PointerEvent} */ event) => {
    if (!held) return;
    const box = canvas.getBoundingClientRect();
    for (const [name, field, by, room] of /** @type {const} */ ([['x', across, (event.clientX - held.x) / box.width, 1 - picture.width * least * cut.size / 100], ['y', down, (event.clientY - held.y) / box.height, 1 - picture.height * least * cut.size / 100]])) {
      if (Math.abs(room) > 0.001) { cut[name] = Math.min(100, Math.max(0, cut[name] + 100 * by / room)); field.set(cut[name]); }
    }
    held = { x: event.clientX, y: event.clientY };
    draw(canvas);
  };
  canvas.addEventListener('pointerdown', event => { canvas.setPointerCapture(event.pointerId); held = { x: event.clientX, y: event.clientY }; });
  canvas.addEventListener('pointermove', move);
  for (const name of ['pointerup', 'pointercancel']) canvas.addEventListener(name, () => { held = null; });
  draw(canvas);
  const dialog = openDialog({ title: t('Your picture'), content: [
    h('p', { class: 'soft' }, t('Move the picture until it looks right. Only this part is kept.')), canvas, size.element, across.element, down.element,
    h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Use picture'), kind: 'primary', onClick: () => {
      const small = h('canvas', { width: EDGE, height: EDGE });
      draw(small);
      result = small.toDataURL('image/png').split(',')[1];
      dialog.close();
    } }))] });
  await dialog.closed;
  picture.close();
  return result;
}

/** Ask for a picture and for the part of it that counts. @returns {Promise<string>} */
export async function choosePicture() {
  const file = await pickOne(['image'], t('Veil only keeps the part that you choose.'));
  if (!file) return '';
  /** @type {ImageBitmap} */
  let picture;
  if (file instanceof File) {
    try { picture = await createImageBitmap(file); } catch { throw new Error(t('This browser cannot open this picture. Choose a JPG or PNG.')); }
  } else picture = await apiPicture('/api/me/look', { ref: file.ref });
  return cutOut(picture);
}

/** What everybody can change about themselves. @param {Shell} shell */
export function youSection(shell) {
  const place = h('div', { class: 'stack fill' });
  const problem = h('p', { class: 'problem', role: 'alert' });
  let known = '';
  /** @param {string} path @param {Record<string, unknown>} data */
  const change = async (path, data) => {
    const { person } = await api(path, data);
    shell.use({ ...shell.list(), person });
    draw();
  };
  /** @param {string} picture */
  const keep = async picture => { await change('/api/me/picture', { picture }); toast(t('Saved.')); };

  const draw = () => {
    const { person, home } = shell.list();
    const news = JSON.stringify([person, home.greeting]);
    if (news === known) return;
    known = news;
    const inside = place.contains(document.activeElement);
    const name = textField({ label: t('Name'), value: person.name, maxLength: 40, autocomplete: 'off', help: t('Everybody who opens the page for logging in sees this name.') });
    const colours = colourField({ label: t('Colour'), value: person.colour });
    const choose = button({ label: person.picture ? t('Another picture') : t('Choose a picture'), icon: 'image', onClick: () => { void attempt(async () => { const picture = await choosePicture(); if (picture) await keep(picture); }); } });
    const form = h('form', { class: 'stack fill', noValidate: true, on: { submit: async (/** @type {Event} */ event) => {
      event.preventDefault();
      fill(problem);
      try { await change('/api/me', { name: name.input.value, colour: colours.read() }); toast(t('Saved.')); } catch (error) { fill(problem, explain(error)); name.input.focus(); }
    } } }, name.element, colours.element, problem, h('div', {}, button({ label: t('Save'), type: 'submit', kind: 'primary' })));
    const greeting = switchField({ label: t('Greet me by name'), help: t`On the homepage, such as “Good evening, ${person.name}”.`, checked: home.greeting === 'name', onChange: on => { void attempt(async () => {
      try { shell.use({ ...shell.list(), home: (await api('/api/home', { greeting: on ? 'name' : 'question' })).home }); } catch (error) { greeting.input.checked = !on; throw error; }
    }); } });
    fill(place, h('div', { class: 'row portrait-row' }, avatar(person), h('div', { class: 'stack stack-tight' }, h('div', { class: 'row' }, choose,
      person.picture && button({ label: t('Remove'), icon: 'trash', onClick: () => { void attempt(() => keep('')); } })),
    h('p', { class: 'soft small' }, t('Without a picture, Veil shows your initials. Only people who are logged in see it.')))), form, greeting.element);
    if (inside) choose.focus();
  };
  draw();
  return { element: section(t('You'), 'user', place), draw };
}
