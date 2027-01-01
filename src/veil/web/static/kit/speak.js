/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The microphone in a field: somebody speaks instead of typing. What listens is in ``components/listening.js``, which is only loaded
// when somebody presses the button. An addon by others never gets the microphone, only the words, see ``speakThrough``.

import { button, h, icon } from './dom.js';
import { t } from './i18n.js';

/** @typedef {HTMLInputElement | HTMLTextAreaElement} Field */

/** What listens instead of this page. Null is nobody, so there is no button. @type {(() => Promise<string>) | null | undefined} */
let through;

/** Let somebody else listen, such as the page around a frame. @param {(() => Promise<string>) | null} listen */
export function speakThrough(listen) { through = listen; }

/** Whether this browser may use a microphone here. Browsers only allow it on pages that they trust. */
export const canSpeak = () => (through !== undefined ? !!through
  : !!navigator.mediaDevices?.getUserMedia && ('MediaRecorder' in window || 'SpeechRecognition' in window || 'webkitSpeechRecognition' in window));

/** Listen, and return the words. They are empty if somebody changed their mind. @returns {Promise<string>} */
export async function listen() {
  if (through) return through();
  const { listening } = await import('../components/listening.js');
  return listening();
}

/** Put words where the cursor is, like somebody who types. A search gets them as a whole. @param {Field} field @param {string} words */
export function putWords(field, words) {
  if (!words || field.readOnly || field.disabled) return;
  const single = field instanceof HTMLInputElement;
  // A model writes sentences, but nobody looks for a full stop.
  let text = single ? words.replace(/[.。]$/u, '') : words;
  const all = single && field.type === 'search';
  const [start, end] = all ? [0, field.value.length] : [field.selectionStart ?? field.value.length, field.selectionEnd ?? field.value.length];
  if (!all && /\S$/u.test(field.value.slice(0, start))) text = ` ${text}`;
  if (!all && /^[^\s.,;:!?)]/u.test(field.value.slice(end))) text += ' ';
  if (field.maxLength >= 0) text = text.slice(0, Math.max(0, field.maxLength - field.value.length + end - start));
  field.setRangeText(text, start, end, 'end');
  field.dispatchEvent(new InputEvent('input', { bubbles: true, data: text }));
}

/** A button that lets somebody speak into a field, or nothing where that is not possible. @param {Field} field @returns {HTMLButtonElement | null} */
export function speakButton(field) {
  if (!canSpeak()) return null;
  const element = /** @type {HTMLButtonElement} */ (button({ label: t('Speak instead of typing'), icon: 'mic', iconOnly: true, kind: 'quiet', onClick: async () => {
    element.disabled = true;
    const words = await listen().catch(() => '').finally(() => { element.disabled = false; });
    if (!field.isConnected) return;
    putWords(field, words);
    field.focus({ preventScroll: true });
  } }));
  element.classList.add('speak');
  return element;
}

/** A search field with its sign and the microphone. ``more`` are classes such as ``grow``. @param {HTMLInputElement} field @param {string} [more] @param {string} [sign] */
export const searchBox = (field, more = '', sign = 'search') => h('div', { class: `search ${more}` }, icon(sign), field, speakButton(field));
