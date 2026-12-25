/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Opens a photo and lets the worker make pages out of it.

import { t } from '../../kit/i18n.js';

/** @typedef {import('./worker.js').Tasks} Tasks */
/** @typedef {import('./find.js').Pixels} Pixels */

const PATIENCE = 60_000;
const QUALITY = 0.92;

/** @param {string} address @returns {Promise<{ width: number, height: number, image: HTMLImageElement }>} */
async function load(address) {
  const image = new Image();
  image.src = address;
  try { await image.decode(); } catch { throw new Error(t('This photo could not be opened. Please check the connection and try again.')); }
  return { width: image.naturalWidth, height: image.naturalHeight, image };
}

/** @param {number} width @param {number} height */
function board(width, height) {
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [width, height];
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error(t('This browser has too little memory for the photo.'));
  return { canvas, context };
}

/** @param {Pixels} page */
export function draw({ width, height, data }) {
  const { canvas, context } = board(width, height);
  context.putImageData(new ImageData(data, width, height), 0, 0);
  return canvas;
}

/** @param {Pixels} page @returns {Promise<Blob>} */
export async function pack(page) {
  const canvas = draw(page);
  /** @type {Blob | null} */
  const file = await new Promise(resolve => { canvas.toBlob(resolve, 'image/jpeg', QUALITY); });
  canvas.width = 0; // Some phones only give the memory back this way.
  if (!file) throw new Error(t('This browser has too little memory for the photo.'));
  return file;
}

/** The pixels of a picture. @param {string} address @returns {Promise<Pixels>} */
export async function pixels(address) {
  const { width, height, image } = await load(address);
  const { canvas, context } = board(width, height);
  context.drawImage(image, 0, 0);
  const { data } = context.getImageData(0, 0, width, height);
  canvas.width = 0;
  return { width, height, data };
}

/** Open a photo. Call ``close`` in the end. @param {string} address */
export async function openPhoto(address) {
  const photo = await pixels(address);
  const worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
  let last = 0;
  /** @type {Map<number, { resolve: (value: any) => void, reject: (problem: Error) => void }>} */
  const waiting = new Map();
  const close = (problem = t('The work was stopped.')) => {
    worker.terminate();
    for (const { reject } of waiting.values()) reject(new Error(problem));
    waiting.clear();
  };
  worker.addEventListener('message', ({ data }) => {
    const task = waiting.get(data.id);
    waiting.delete(data.id);
    if (data.problem) task?.reject(new Error(t('This page could not be made. Please move the corners.'))); else task?.resolve(data.result);
  });
  worker.addEventListener('error', () => close(t('This page could not be made. Please try again.')));
  /**
   * @template {keyof Tasks} T
   * @param {T} task @param {Parameters<Tasks[T]>} args @param {Transferable[]} [moved] @returns {Promise<ReturnType<Tasks[T]>>}
   */
  const run = async (task, args, moved = []) => {
    const id = last += 1;
    const timer = setTimeout(() => close(t('This page takes too long for this device. Try it on another one.')), PATIENCE);
    try { return await new Promise((resolve, reject) => { waiting.set(id, { resolve, reject }); worker.postMessage({ id, task, args }, moved); }); } finally { clearTimeout(timer); }
  };
  const size = { width: photo.width, height: photo.height };
  await run('open', [photo], [photo.data.buffer]);
  return {
    ...size,
    find: () => run('find', []),
    /** @param {import('./flatten.js').Recipe} recipe @param {number} edge */
    make: async (recipe, edge) => /** @type {Pixels} */ (await run('make', [recipe, edge])),
    close: () => close(),
  };
}
/** @typedef {Awaited<ReturnType<typeof openPhoto>>} Photo */
