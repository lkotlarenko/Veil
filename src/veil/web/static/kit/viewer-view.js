/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How a picture or a video sits on the screen, and how fast a video plays. Every viewer begins with the whole picture in
// its true shape and at the usual speed. What somebody chooses holds until they close it.

import { button, h } from './dom.js';
import { choiceField } from './form.js';
import { LOCALE, t } from './i18n.js';

/** @typedef {'fit' | 'fill' | 'stretch' | 'original'} Fit */
/** @type {[Fit, string, string][]} */
const FITS = [
  ['fit', t('Whole picture'), t('Everything is visible, in its true shape.')],
  ['fill', t('Fill the screen'), t('Keeps the true shape. What does not fit is cut off at the edges.')],
  ['stretch', t('Stretch'), t('Fills the screen and changes the shape.')],
  ['original', t('Original size'), t('Every dot of the picture is one dot of the screen. Drag to see the rest.')],
];
export const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];

/** @param {number} speed */
const named = speed => `${speed.toLocaleString(LOCALE)}×`;

/** @param {HTMLElement} media @returns {[number, number]} how many dots it has, or zeros as long as nobody knows */
function dotsOf(media) {
  if (media instanceof HTMLVideoElement) return [media.videoWidth, media.videoHeight];
  if (media instanceof HTMLImageElement) return [media.naturalWidth, media.naturalHeight];
  return media instanceof HTMLCanvasElement ? [media.width, media.height] : [0, 0];
}

/**
 * ``changed`` is called after every choice. ``zoom``, ``whole``, ``quarters`` and ``turn`` are the ones of the picture.
 * @param {{ area: HTMLElement, media: () => HTMLElement | null, changed: () => void, zoom: (factor: number) => void, whole: () => void, quarters: () => number, turn: () => void }} options
 */
export function createView({ area, media, changed, zoom, whole, quarters, turn }) {
  /** @type {Fit} */
  let fit = 'fit';
  let speed = 1;
  const speedButton = h('button', { type: 'button', class: 'button speed' });

  /** Put the picture on the screen as somebody chose it. */
  const place = () => {
    const element = media();
    area.dataset.fit = fit;
    if (!element) return;
    // A picture that lies on its side has the height of the screen for its width.
    if (fit !== 'original' && quarters() % 2) { element.style.width = `${area.clientHeight}px`; element.style.height = `${area.clientWidth}px`; return; }
    const [width, height] = fit === 'original' ? dotsOf(element) : [0, 0];
    // The dots of a sharp screen are smaller than what a page calls a pixel.
    element.style.width = width ? `${width / devicePixelRatio}px` : '';
    element.style.height = height ? `${height / devicePixelRatio}px` : '';
  };
  const pace = () => {
    const element = media();
    if (element instanceof HTMLVideoElement) { element.defaultPlaybackRate = speed; element.playbackRate = speed; }
    speedButton.textContent = named(speed);
    speedButton.setAttribute('aria-label', t`Speed ${named(speed)}`);
  };
  /** @param {Fit} next */
  const setFit = next => { fit = next; whole(); place(); whole(); changed(); };
  /** @param {number} next */
  const setSpeed = next => { speed = next; pace(); changed(); };
  pace();

  return {
    speedButton, place, pace,
    fit: () => fit,
    /** The name of the next way to show the picture. */
    nextFit: () => { const at = (FITS.findIndex(([key]) => key === fit) + 1) % FITS.length; setFit(FITS[at][0]); return FITS[at][1]; },
    /** @param {number} step @returns {string} the new speed */
    faster: step => { setSpeed(SPEEDS[Math.max(0, Math.min(SPEEDS.length - 1, SPEEDS.indexOf(speed) + step))]); return named(speed); },
    fitControls: () => {
      const note = h('p', { class: 'soft small', role: 'status' }, FITS.find(([key]) => key === fit)?.[2] || '');
      return [
        choiceField({ label: t('Size on the screen'), options: FITS.map(([key, name]) => [key, name]), value: fit, onChange: next => { setFit(/** @type {Fit} */ (next)); note.textContent = FITS.find(([key]) => key === next)?.[2] || ''; } }), note,
        h('div', { class: 'field' }, h('span', { class: 'label' }, t('Zoom')), h('div', { class: 'row', role: 'group', 'aria-label': t('Zoom') },
          button({ label: t('Zoom out'), icon: 'zoom-out', iconOnly: true, onClick: () => zoom(1 / 1.4) }), button({ label: t('Zoom in'), icon: 'zoom-in', iconOnly: true, onClick: () => zoom(1.4) }),
          button({ label: t('Reset zoom and place'), icon: 'rotate-ccw', onClick: whole }), button({ label: t('Turn'), icon: 'rotate-cw', onClick: turn }))),
        h('p', { class: 'soft small' }, t('Turning only changes what you see. The file stays as it is.')),
      ];
    },
    speedControls: () => [choiceField({ label: t('Speed'), options: SPEEDS.map(value => [String(value), named(value)]), value: String(speed), onChange: next => setSpeed(Number(next)) })],
  };
}
