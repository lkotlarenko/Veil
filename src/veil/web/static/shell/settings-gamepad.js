/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which button of a gamepad does what, how the sticks feel, and a picture that shows what arrives.

import { sliderField } from '../components/slider-field.js';
import { waitForButton, watchPads } from '../input/gamepad.js';
import { assign, buttonName, conflictOf, isFree, JOBS, padFamily, padSettings, PLACES, USUAL } from '../input/pad.js';
import { glyph } from '../input/prompts.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, fill, h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { padPicture } from './pad-picture.js';
import { section } from './settings-parts.js';

/** @typedef {import('../input/pad.js').Job} Job */
/** @typedef {import('../input/pad.js').PadSettings} PadSettings */

const PATIENCE = 6000;
const settings = () => padSettings(prefs.pad);
/** @param {Partial<PadSettings>} changes */
const save = changes => setPrefs({ pad: { ...settings(), ...changes } });

/** The letters of the gamepad that is connected, or of the chosen kind. */
function family() {
  const { glyphs } = settings();
  if (glyphs !== 'auto') return glyphs;
  const pad = 'getGamepads' in navigator ? [...navigator.getGamepads()].find(item => item?.connected) : null;
  return pad ? padFamily(pad.id) : 'generic';
}

/** Ask for a button and give it to a job. @param {Job} job @param {() => void} done */
function change(job, done) {
  const place = h('div', { class: 'stack', role: 'status' });
  const actions = h('div', { class: 'dialog-actions' });
  const dialog = openDialog({ title: `Button for “${JOBS[job]}”`, content: [place, actions] });
  /** @param {number} index */
  const use = index => { save({ buttons: assign(settings().buttons, job, index) }); dialog.close(); done(); };
  let stop = () => {};
  const listen = () => {
    fill(place, h('p', {}, 'Press the button on your gamepad that should do this.'), h('p', { class: 'soft small' }, 'A direction button cancels. Directions always move.'));
    fill(actions, button({ label: 'Cancel', first: true, onClick: () => dialog.close() }));
    stop = waitForButton(index => {
      if (!isFree(index)) { dialog.close(); return false; }
      const other = conflictOf(settings().buttons, job, index);
      if (!other) { use(index); return false; }
      const name = buttonName(index, family());
      fill(place, h('p', {}, `“${name}” already does “${JOBS[other]}”.`), h('p', {}, `If you use it here, “${JOBS[other]}” gets the button that this had before.`));
      const swap = button({ label: 'Swap them', kind: 'primary', onClick: () => use(index) });
      fill(actions, button({ label: 'Press another one', onClick: () => { listen(); /** @type {HTMLElement | null} */ (actions.querySelector('button'))?.focus(); } }), swap);
      swap.focus();
      return false;
    });
  };
  listen();
  /** @type {HTMLElement | null} */ (actions.querySelector('button'))?.focus();
  void dialog.closed.then(() => stop());
}

function buttonsSection() {
  const list = h('ul', { class: 'list pad-jobs' });
  const draw = () => {
    const { buttons } = settings();
    const kind = family();
    fill(list, /** @type {Job[]} */ (Object.keys(JOBS)).map(job => h('li', {},
      h('span', { class: 'grow' }, JOBS[job]),
      h('span', { class: 'pad-key', role: 'img', 'aria-label': buttonName(buttons[job], kind) }, glyph(PLACES[buttons[job]] || `${buttons[job] + 1}`, kind)),
      button({ label: 'Change', about: JOBS[job], onClick: () => change(job, () => { draw(); toast(`“${JOBS[job]}” is now on “${buttonName(settings().buttons[job], family())}”.`); /** @type {HTMLElement | null} */ (list.querySelector(`[data-job="${job}"] button`))?.focus(); }) }))));
    [...list.children].forEach((row, index) => { /** @type {HTMLElement} */ (row).dataset.job = Object.keys(JOBS)[index]; });
  };
  draw();
  return { draw, element: section('Buttons', 'gamepad-2',
    h('p', { class: 'soft' }, 'The pointer can share the button for its click with others, because those rest while it is shown.'), list) };
}

/** @param {() => void} again */
function feelSection(again) {
  const now = settings();
  const percent = (/** @type {number} */ value) => `${value} %`;
  /** @param {string} label @param {'deadZone' | 'speed' | 'curve' | 'scroll'} name @param {number} min @param {number} max */
  const slider = (label, name, min, max) => sliderField({ label, min, max, value: now[name], usual: USUAL[name], text: percent, changed: value => { save({ [name]: value }); again(); } }).element;
  const small = (/** @type {string} */ text) => h('p', { class: 'soft small' }, text);
  return [
    section('Pointer', 'mouse-pointer-2',
      choiceField({ label: 'A pointer like the one of a mouse', options: [['button', 'With its button'], ['stick', 'Also with the right stick'], ['off', 'Never']], value: now.cursor, onChange: cursor => save({ cursor }) }),
      small('The right stick moves it and the left stick scrolls. The button for “Select” clicks. Hold it to drag. The button for “More, or save” does what a right click does. A direction button, a mouse or a finger hides it again.'),
      slider('Speed of the pointer', 'speed', 0, 100), slider('Fine control', 'curve', 0, 100),
      small('With more fine control, small movements of the stick are slower and large ones stay fast.')),
    section('Sticks', 'move',
      slider('Rest area', 'deadZone', 5, 60), small('Make this larger if something moves although nobody touches the stick.'),
      slider('Speed of scrolling', 'scroll', 0, 100),
      switchField({ label: 'Scroll the other way round', checked: now.invert, onChange: invert => save({ invert }) }).element,
      choiceField({ label: 'Letters on the buttons', options: [['auto', 'Like my gamepad'], ['xbox', 'Xbox'], ['playstation', 'PlayStation'], ['nintendo', 'Nintendo'], ['generic', 'Only places']], value: now.glyphs, onChange: glyphs => { save({ glyphs }); again(); } })),
  ];
}

function keyboardSection() {
  const keys = [['Arrow keys', 'Move'], ['Enter', 'Open or press'], ['Escape', 'Back'], ['/', 'Search'], ['[ and ]', 'Previous or next page'], ['+ and −', 'Scroll or zoom'],
    ['S, I, B, C, F, M', 'In the viewer: save, details, blur, subtitles, full screen, sound'], ['Space', 'In the viewer: play or pause']];
  return section('Keyboard', 'keyboard',
    choiceField({ label: 'On-screen keyboard', options: [['auto', 'With a gamepad'], ['always', 'Always'], ['never', 'Never']], value: prefs.keyboard, onChange: keyboard => setPrefs({ keyboard }) }),
    h('details', {}, h('summary', {}, 'Keyboard shortcuts'), h('ul', { class: 'list' }, keys.map(([key, text]) => h('li', {}, h('strong', { class: 'grow' }, key), h('span', { class: 'grow' }, text))))));
}

function testSection() {
  const picture = padPicture();
  const say = h('p', { role: 'status' });
  const values = h('p', { class: 'soft small numbers' });
  let testing = false;
  let last = 0;
  let id = '';
  let stopTest = () => {};
  let redraw = () => {};
  const start = button({ label: 'Test the buttons', icon: 'gamepad-2', onClick: () => { if (testing) end(); else begin(); } });
  const caption = () => fill(say, !id ? 'Connect a gamepad and press any button on it.' : testing ? 'Press everything you like. The buttons do nothing else now. The test ends when you touch nothing for some seconds.' : 'Your gamepad is connected.');
  const end = () => { testing = false; stopTest(); start.setAttribute('aria-pressed', 'false'); caption(); };
  const begin = () => {
    testing = true;
    last = performance.now();
    start.setAttribute('aria-pressed', 'true');
    stopTest = waitForButton(() => testing);
    caption();
  };
  start.setAttribute('aria-pressed', 'false');
  const stop = watchPads(pads => {
    const [pad] = pads;
    const zone = settings().deadZone;
    if ((pad?.id || '') !== id) { id = pad?.id || ''; if (!pad && testing) end(); caption(); start.disabled = !pad; redraw(); }
    if (!pad) { picture.show(null, zone); values.textContent = ''; return; }
    picture.show(pad, zone);
    const [a = 0, b = 0, c = 0, d = 0] = pad.axes;
    const text = `Left stick ${a.toFixed(2)}, ${b.toFixed(2)} · Right stick ${c.toFixed(2)}, ${d.toFixed(2)}`;
    if (values.textContent !== text) values.textContent = text;
    if (!testing) return;
    const now = performance.now();
    if (pad.buttons.some(item => item.pressed) || [Math.hypot(a, b), Math.hypot(c, d)].some(far => far > zone / 100)) last = now;
    if (now - last > PATIENCE) end();
  });
  start.disabled = !id;
  caption();
  return {
    /** @param {() => void} run */
    onOther: run => { redraw = () => { picture.name(family()); run(); }; redraw(); },
    letters: () => picture.name(family()),
    element: section('Your gamepad', 'gamepad-2', picture.element, say, values, h('div', { class: 'row' }, start)),
    stop: () => { end(); stop(); },
  };
}

/** @returns {import('./settings.js').Part} */
export function gamepadPart() {
  const test = testSection();
  const place = h('div', { class: 'settings-part' });
  const draw = () => {
    const buttons = buttonsSection();
    test.onOther(buttons.draw);
    fill(place, test.element, buttons.element, ...feelSection(() => { test.letters(); buttons.draw(); }), keyboardSection(),
      section('Start over', 'rotate-ccw', h('p', { class: 'soft' }, 'These choices apply only to this device.'),
        h('div', { class: 'row' }, button({ label: 'Reset to defaults', icon: 'rotate-ccw', onClick: () => { setPrefs({ pad: null }); draw(); /** @type {HTMLElement | null} */ (place.querySelector('section:last-child button'))?.focus(); toast('Buttons, sticks and pointer are back to normal.'); } }))));
  };
  draw();
  return { element: place, stop: test.stop };
}
