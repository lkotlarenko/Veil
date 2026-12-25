/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The frame for cropping, on top of a picture or a video.

import { t } from '../../kit/i18n.js';
import { createBox } from './box.js';
import { middleFrame } from './edits.js';

/** @typedef {import('./edits.js').Frame} Frame */

/**
 * ``aspect`` is the width by the height of the whole picture. ``cropped`` learns every new frame.
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ cropped: (frame: Frame) => void, aspect: () => number }} options
 */
export function createFrame(host, { cropped, aspect }) {
  /** @type {[number, number] | null} */
  let ratio = null;
  const layer = host.h('div', { class: 'ed-crop', role: 'group', 'aria-label': t('Crop'), hidden: true });
  const box = createBox(host, { layer, label: t('Move the frame'), moved: cropped, ratio: () => (ratio ? aspect() * (ratio[1] / ratio[0]) : 0) });
  layer.append(box.element);

  return {
    element: layer,
    /** The size of the picture on the page. @param {number} width @param {number} height */
    place: (width, height) => { layer.style.width = `${width}px`; layer.style.height = `${height}px`; },
    /** @param {{ crop: Frame | null, ratio: [number, number] | null }} recipe */
    show: recipe => {
      ratio = recipe.ratio;
      box.show(recipe.crop || (ratio ? middleFrame(aspect(), ratio) : [0, 0, 1, 1]));
    },
    release: box.release,
  };
}
