/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Which button of a gamepad does what, how the sticks feel, and a picture that shows what arrives.

import { keySheets, padFamilyNow, padKey } from '../components/controls.js';
import { sliderField } from '../components/slider-field.js';
import { startGamepad, waitForButton, watchPads } from '../input/gamepad.js';
import { assign, buttonName, conflictOf, isFree, JOBS, padSettings, USUAL } from '../input/pad.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, fill, h } from '../kit/dom.js';
import { choiceField, switchField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { prefs, setPrefs } from '../kit/prefs.js';
import { padPicture } from './pad-picture.js';
import { section } from './settings-parts.js';

/** @typedef {import('../input/pad.js').Job} Job */
/** @typedef {import('../input/pad.js').PadSettings} PadSettings */

const PATIENCE = 6000;
const settings = () => padSettings(prefs.pad);
/** @param {Partial<PadSettings>} changes */
const save = changes => setPrefs({ pad: { ...settings(), ...changes } });

/** Ask for a button and give it to a job. @param {Job} job @param {() => void} done */
function change(job, done) {
  const place = h('div', { class: 'stack', role: 'status' });
  const actions = h('div', { class: 'dialog-actions' });
  const dialog = openDialog({ title: t`Button for “${JOBS[job]}”`, content: [place, actions] });
  /** @param {number} index */
  const use = index => { save({ buttons: assign(settings().buttons, job, index) }); dialog.close(); done(); };
  let stop = () => {};
  const listen = () => {
    fill(place, h('p', {}, t('Press the button on your gamepad that should do this.')), h('p', { class: 'soft small' }, t('A direction button cancels. Directions always move.')));
    fill(actions, button({ label: t('Cancel'), first: true, onClick: () => dialog.close() }));
    stop = waitForButton(index => {
      if (!isFree(index)) { dialog.close(); return false; }
      const other = conflictOf(settings().buttons, job, index);
      if (!other) { use(index); return false; }
      const name = buttonName(index, padFamilyNow());
      fill(place, h('p', {}, t`“${name}” already does “${JOBS[other]}”.`), h('p', {}, t`If you use it here, “${JOBS[other]}” gets the button that this had before.`));
      const swap = button({ label: t('Swap them'), kind: 'primary', onClick: () => use(index) });
      fill(actions, button({ label: t('Press another one'), onClick: () => { listen(); /** @type {HTMLElement | null} */ (actions.querySelector('button'))?.focus(); } }), swap);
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
    const kind = padFamilyNow();
    fill(list, /** @type {Job[]} */ (Object.keys(JOBS)).map(job => h('li', {},
      h('span', { class: 'grow' }, JOBS[job]),
      padKey(buttons[job], kind),
      button({ label: t('Change'), about: JOBS[job], onClick: () => change(job, () => { draw(); toast(t`“${JOBS[job]}” is now on “${buttonName(settings().buttons[job], padFamilyNow())}”.`); /** @type {HTMLElement | null} */ (list.querySelector(`[data-job="${job}"] button`))?.focus(); }) }))));
    [...list.children].forEach((row, index) => { /** @type {HTMLElement} */ (row).dataset.job = Object.keys(JOBS)[index]; });
  };
  draw();
  return { draw, element: section(t('Buttons'), 'gamepad-2',
    h('p', { class: 'soft' }, t('The pointer can share the button for its click with others, because those rest while it is shown.')), list) };
}

/** @param {() => void} again */
function feelSection(again) {
  const now = settings();
  const percent = (/** @type {number} */ value) => `${value} %`;
  /** @param {string} label @param {'deadZone' | 'speed' | 'curve' | 'scroll'} name @param {number} min @param {number} max */
  const slider = (label, name, min, max) => sliderField({ label, min, max, value: now[name], usual: USUAL[name], text: percent, changed: value => { save({ [name]: value }); again(); } }).element;
  const small = (/** @type {string} */ text) => h('p', { class: 'soft small' }, text);
  return [
    section(t('Pointer'), 'mouse-pointer-2',
      choiceField({ label: t('Mouse-style pointer'), options: [['button', t('With its button')], ['stick', t('Also with the right stick')], ['off', t('Never')]], value: now.cursor, onChange: cursor => save({ cursor }) }),
      small(t('The right stick moves it and the left stick scrolls. The button for “Select” clicks. Hold it to drag. The button for “More, or save” does what a right click does. A direction button, a mouse or a finger hides it again.')),
      slider(t('Pointer speed'), 'speed', 0, 100), slider(t('Fine control'), 'curve', 0, 100),
      small(t('With more fine control, small movements of the stick are slower and large ones stay fast.'))),
    section(t('Sticks'), 'move',
      slider(t('Dead zone'), 'deadZone', 5, 60), small(t('Increase this if things move while you are not touching the stick.')),
      slider(t('Scroll speed'), 'scroll', 0, 100),
      switchField({ label: t('Invert scrolling'), checked: now.invert, onChange: invert => save({ invert }) }).element,
      choiceField({ label: t('Button labels'), options: [['auto', t('Match my gamepad')], ['xbox', 'Xbox'], ['playstation', 'PlayStation'], ['nintendo', 'Nintendo'], ['generic', t('Positions only')]], value: now.glyphs, onChange: glyphs => { save({ glyphs }); again(); } })),
  ];
}

function keyboardSection() {
  return section(t('Keyboard'), 'keyboard',
    choiceField({ label: t('On-screen keyboard'), options: [['auto', t('With a gamepad')], ['always', t('Always')], ['never', t('Never')]], value: prefs.keyboard, onChange: keyboard => setPrefs({ keyboard }) }),
    switchField({ label: t('Microphone in search fields'), help: t('Speak instead of typing. Your computer with Veil writes it down, or your browser if you choose that.'), checked: prefs.speak, onChange: speak => setPrefs({ speak }) }).element,
    h('details', {}, h('summary', {}, t('Keyboard shortcuts')), keySheets().flatMap(([title, list]) => [h('h3', {}, title), list])));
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
  const start = button({ label: t('Test the buttons'), icon: 'gamepad-2', onClick: () => { if (testing) end(); else begin(); } });
  const caption = () => fill(say, !id ? t('Connect a gamepad and press any button on it.') : testing ? t('Press everything you like. The buttons do nothing else now. The test ends when you touch nothing for some seconds.') : t('Your gamepad is connected.'));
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
    const text = t`Left stick ${a.toFixed(2)}, ${b.toFixed(2)} · Right stick ${c.toFixed(2)}, ${d.toFixed(2)}`;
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
    onOther: run => { redraw = () => { picture.name(padFamilyNow()); run(); }; redraw(); },
    letters: () => picture.name(padFamilyNow()),
    element: section(t('Your gamepad'), 'gamepad-2', picture.element, say, values, h('div', { class: 'row' }, start)),
    stop: () => { end(); stop(); },
  };
}

/** @returns {import('./settings.js').Part} */
export function gamepadPart() {
  startGamepad(); // The picture shows what arrives, also from one that is connected now.
  const test = testSection();
  const place = h('div', { class: 'settings-part' });
  const draw = () => {
    const buttons = buttonsSection();
    test.onOther(buttons.draw);
    fill(place, test.element, buttons.element, ...feelSection(() => { test.letters(); buttons.draw(); }), keyboardSection(),
      section(t('Start over'), 'rotate-ccw', h('p', { class: 'soft' }, t('These settings apply to this device only.')),
        h('div', { class: 'row' }, button({ label: t('Reset to defaults'), icon: 'rotate-ccw', onClick: () => { setPrefs({ pad: null }); draw(); /** @type {HTMLElement | null} */ (place.querySelector('section:last-child button'))?.focus(); toast(t('Buttons, sticks and pointer have been reset.')); } }))));
  };
  draw();
  return { element: place, stop: test.stop };
}
