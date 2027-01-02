/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Live Mode: a conversation by voice. Veil listens, asks the model and reads its answer, sentence by sentence, until somebody ends it.
// Who speaks when is in turns.js. The microphone is only open between ``wake`` and ``sleep``.

import { LANGUAGE, t } from '../../kit/i18n.js';
import { createFeed, keepVoice } from './aloud.js';
import { createTurns } from './turns.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Person} Person @typedef {import('./types.js').Message} Message */
/** @typedef {import('./turns.js').State} State */
/** @typedef {Awaited<ReturnType<Awaited<ReturnType<Host['ears']>>['openEars']>>} Ears */
/** @typedef {ReturnType<Awaited<ReturnType<Host['voices']>>['createReader']>} Reader */
/** What the chat does for a conversation. ``ask`` gives the number of the new answer, and ``follow`` is told how answers grow.
 * @typedef {{ name: string, who: Person | null, ask: (text: string) => Promise<number>, stop: () => Promise<void>, follow: (listen: (one: { message: Message, text: string }) => void) => () => void, tell: () => void }} Talk */

const PAUSES = /** @type {Record<string, number>} */ ({ 'After a short pause': 800, 'After a pause': 1300, 'After a long pause': 2200 });
const ALONE = 120_000; // Nobody says anything for so long: the microphone is closed.
const HOLD = 350; // Pressed for longer than this, a button is held and not tapped.

/** @param {Host} host @param {Talk} talk */
export async function openLive(host, talk) {
  const { h, fill, icon, button } = host;
  const values = host.addon.values;
  const life = new AbortController();
  // This has to be made while somebody presses the button, because browsers only allow sounds then.
  const context = new AudioContext();
  void context.resume();

  /** @type {Ears | null} */
  let ears = null;
  /** @type {Reader | null} */
  let reader = null;
  /** @type {ReturnType<typeof createFeed> | null} */
  let feed = null;
  /** The answer that is read now. */
  let answer = 0;
  /** Ends writing down the last sentence. @type {AbortController | null} */
  let hearing = null;
  let stopping = Promise.resolve();
  let setup = { way: /** @type {'here' | 'browser'} */ ('here'), language: LANGUAGE.split('-')[0] };
  let sound = { voice: talk.who?.voice || '', speed: talk.who?.voice_speed || 0 };
  let muted = false;
  let byPress = !!values.live_press;
  let pressed = false;
  let captions = values.live_captions !== false;
  let lonely = 0;
  let round = 0;
  let waking = false;
  /** @type {WakeLockSentinel | null} */
  let awake = null;

  const place = h('div', { class: 'live', data: { state: 'idle' } });
  const dialog = host.openDialog({ title: talk.name ? t`Live with ${talk.name}` : t('Talk live'), content: [place] });
  dialog.element.classList.add('live-window');
  dialog.body.classList.add('fill');

  const pill = h('p', { class: 'live-state', role: 'status' });
  const mine = h('p', { class: 'live-mine any-name soft' });
  const theirs = h('p', { class: 'live-theirs any-name' });
  const words = h('div', { class: 'live-words' }, mine, theirs);
  const note = h('div', { class: 'live-note' });
  const orb = h('button', { type: 'button', class: 'live-orb', data: { first: '' } }, h('span', { class: 'live-glow' }), h('span', { class: 'live-heart' }, icon('mic')));

  const say = (/** @type {string} */ text, /** @type {HTMLElement | null} */ more = null) => { fill(note, text && h('p', { class: 'problem', role: 'alert' }, text), more); };

  let quiet = false;
  /** Something that is no problem, such as that nobody is heard. It goes away again. @param {string} text */
  const tellQuietly = text => { quiet = !!text; fill(note, text && h('p', { class: 'soft', role: 'status' }, text)); };

  // --- Turns ---

  const silence = () => {
    hearing?.abort();
    hearing = null;
    answer = 0;
    feed = null;
    const was = reader;
    reader = null;
    was?.stop();
  };
  const rest = () => { clearTimeout(lonely); lonely = window.setTimeout(() => { if (turns.tell('hold')) say(t('Nobody has said anything for a while, so the microphone is off.')); }, ALONE); };
  const turns = createTurns((now, before) => {
    clearTimeout(lonely);
    round += 1;
    if (now === 'listening') {
      // Whoever interrupts does not want to hear the rest, and the model does not need to write it.
      if (before === 'speaking' || before === 'thinking' || before === 'transcribing') { const busy = !!answer; silence(); if (busy) stopping = talk.stop().catch(() => {}); }
      pressed = false;
      ears?.mode(byPress ? 'off' : 'listen');
      rest();
    }
    if (now === 'thinking' || now === 'speaking') ears?.mode(!byPress && values.live_interrupt !== false ? 'guard' : 'off');
    if (now === 'paused' || now === 'idle') { const busy = !!answer; silence(); if (busy) stopping = talk.stop().catch(() => {}); sleep(); }
    draw();
  });

  /** @param {import('../../../web/static/components/ears.js').Words} later */
  const heard = async later => {
    if (!turns.tell('heard')) return;
    const mineRound = round;
    const task = hearing = new AbortController();
    try {
      const text = (await later(task.signal)).trim();
      if (round !== mineRound) return;
      if (!text) { turns.tell('nothing'); tellQuietly(t('I did not understand that. Please say it again.')); return; }
      say('');
      fill(mine, text);
      fill(theirs);
      turns.tell('words');
      await think(text);
    } catch (error) { if (!task.signal.aborted && round === mineRound) { say(host.explain(error)); turns.tell('nothing'); } }
  };
  /** @param {string} text */
  const think = async text => {
    const mineRound = round;
    await stopping;
    const { createReader } = await host.voices();
    if (round !== mineRound) return;
    const current = reader = createReader({
      voice: sound.voice, speed: sound.speed, language: setup.language, context,
      state: now => { if (reader === current && now === 'speaking') turns.tell('sound'); },
      said: line => { if (reader === current) fill(theirs, line); },
      problem: error => { if (reader !== current) return; say(host.explain(error), button({ label: t('Choose a voice'), icon: 'mic-vocal', onClick: () => { void pick(); } })); turns.tell('hold'); },
    });
    feed = createFeed(current);
    void current.done.then(() => { if (reader === current) { answer = 0; turns.tell('said'); } });
    const id = await talk.ask(text);
    if (reader !== current) { if (id) await talk.stop().catch(() => {}); return; }
    if (!id) { say(t('The question could not be asked. Close this window to see why.')); turns.tell('hold'); return; }
    answer = id;
    talk.tell();
  };
  const end = talk.follow(({ message, text }) => {
    if (!feed || message.id !== answer) return;
    if (message.state === 'writing') { feed.text(text); return; }
    answer = 0;
    if (message.state === 'waiting') { say(t('The agent needs your permission for the next step.'), button({ label: t('Look at it'), icon: 'shield-check', kind: 'primary', onClick: () => dialog.close() })); turns.tell('hold'); return; }
    if (message.state === 'failed') say(message.error || t('Something went wrong. Please try again.'));
    feed.end(text);
  });

  // --- Microphone ---

  const sleep = () => { ears?.close(); ears = null; void awake?.release().catch(() => {}); awake = null; if (context.state === 'running') void context.suspend(); };
  /** @param {boolean} [again] ask who should listen */
  const wake = async (again = false) => {
    if (waking || ears || life.signal.aborted) return;
    waking = true;
    say('');
    try {
      const kit = await host.ears();
      const box = h('div', { class: 'stack fill' });
      const found = kit.readyEars(box, life.signal, again);
      // Only what has to be set up first takes the place of the conversation.
      const quick = await Promise.race([found.then(() => true), new Promise(resolve => setTimeout(() => resolve(false), 400))]);
      if (!quick) { fill(place, box); /** @type {HTMLElement | null} */ (box.querySelector('[data-first], button'))?.focus(); }
      setup = await found;
      if (!quick) show();
      fill(pill, t('Waiting for the microphone …'));
      await context.resume();
      const opened = await kit.openEars(setup.way, {
        language: setup.language, context, pause: PAUSES[String(values.live_pause)] || 1300,
        began: () => { turns.tell('interrupt'); },
        heard: later => { void heard(later); },
        problem: error => { say(host.explain(error)); turns.tell('hold'); },
        still: hint => { if (hint || quiet) tellQuietly(hint); },
      });
      if (life.signal.aborted || document.hidden) { opened.close(); if (!life.signal.aborted) hide(); return; }
      ears = opened;
      ears.mute(muted);
      void navigator.wakeLock?.request('screen').then(lock => { if (ears === opened) awake = lock; else void lock.release(); }).catch(() => {});
      if (!turns.tell('start')) turns.tell('go');
      void move();
    } catch (error) {
      if (life.signal.aborted) return;
      show();
      say(host.explain(error));
      sleep();
      draw();
    } finally { waking = false; }
  };

  // --- What somebody presses ---

  const press = () => {
    say('');
    const { state } = turns;
    if (state === 'idle' || state === 'paused') { void wake(); return; }
    if (state !== 'listening') turns.tell('interrupt');
    else if (!byPress) { ears?.mode('held'); ears?.mode('off'); if (turns.state === 'listening') ears?.mode('listen'); return; }
    if (byPress) {
      pressed = !pressed;
      if (pressed) { clearTimeout(lonely); ears?.mode('held'); } else { ears?.mode('off'); rest(); }
      draw();
    }
  };
  let down = 0;
  const begin = () => { down = performance.now(); press(); };
  const finish = () => { const long = down && performance.now() - down > HOLD; down = 0; if (long && byPress && pressed) press(); };
  orb.addEventListener('pointerdown', event => { if (!event.button) begin(); });
  for (const name of ['pointerup', 'pointercancel']) orb.addEventListener(name, finish);
  orb.addEventListener('contextmenu', event => event.preventDefault());
  // A gamepad and a screen reader only click. A finger or a mouse was noticed above already.
  orb.addEventListener('click', event => { if (!event.detail) press(); });
  dialog.element.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === ' ' && event.target === orb) { event.preventDefault(); if (!event.repeat) begin(); }
    if (event.key.toLowerCase() === 'm' && ears) { event.preventDefault(); mute(); }
  });
  dialog.element.addEventListener('keyup', event => { if (event.key === ' ' && event.target === orb) { event.preventDefault(); finish(); } });

  const mute = () => { muted = !muted; ears?.mute(muted); draw(); };
  const pick = async () => {
    const { chooseVoice, readingOptions } = await host.voices();
    const usual = await readingOptions();
    turns.tell('hold');
    const chosen = await chooseVoice({ voice: sound.voice || usual.voice, speed: sound.speed || usual.speed, owner: host.isOwner });
    if (!chosen || life.signal.aborted) return;
    if (talk.who?.voice) sound = chosen; else { sound = { voice: '', speed: talk.who?.voice_speed || 0 }; await keepVoice(host, chosen); }
    say('');
    void wake();
  };
  const tool = (/** @type {string} */ label, /** @type {string} */ sign, /** @type {() => void} */ run) => button({ label, icon: sign, iconOnly: true, onClick: run });
  const muteButton = tool(t('Switch the microphone off'), 'mic', mute);
  const holdButton = tool(t('Pause'), 'pause', () => { if (turns.state === 'paused' || turns.state === 'idle') void wake(); else turns.tell('hold'); });
  const pressButton = tool(t('Only listen while I press'), 'hand', () => {
    byPress = !byPress;
    void host.attempt(() => host.saveSettings({ live_press: byPress }));
    if (turns.state === 'listening') { pressed = false; ears?.mode(byPress ? 'off' : 'listen'); }
    draw();
  });
  const wordsButton = tool(t('Show what is said'), 'captions', () => { captions = !captions; void host.attempt(() => host.saveSettings({ live_captions: captions })); draw(); });
  const voiceButton = tool(t('Voice'), 'mic-vocal', () => { void pick(); });
  const earsButton = tool(t('Language and microphone'), 'languages', () => { turns.tell('hold'); sleep(); void listener(); });
  const listener = async () => {
    const { languages } = await (await host.ears()).earOptions();
    const names = new Intl.DisplayNames([LANGUAGE], { type: 'language' });
    const known = languages.length ? languages : ['en', 'es', 'pt'].map(id => ({ id, name: names.of(id) || id }));
    const chosen = await host.choose(t('Which language do you speak?'), known.map(({ id, name }) => ({ value: id, label: name })), setup.language);
    if (life.signal.aborted) return;
    if (chosen) (await host.ears()).keepEars({ way: setup.way, language: chosen });
    void wake(true);
  };
  const endButton = button({ label: t('End'), icon: 'x', kind: 'danger', onClick: () => dialog.close() });

  const show = () => { fill(place, pill, orb, words, note, h('div', { class: 'live-tools' }, muteButton, holdButton, pressButton, wordsButton, voiceButton, earsButton, endButton)); orb.focus(); };
  const draw = () => {
    const { state } = turns;
    place.dataset.state = state;
    place.toggleAttribute('data-muted', muted);
    const text = { idle: t('Ready'), listening: byPress ? (pressed ? t('Listening …') : t('Press and speak')) : t('Listening …'), transcribing: t('Writing down what you said …'), thinking: t('Thinking …'), speaking: t('Speaking…'), paused: t('Paused') }[state];
    fill(pill, state === 'listening' && muted ? t('The microphone is off') : text);
    orb.setAttribute('aria-label', { idle: t('Start'), listening: byPress && !pressed ? t('Speak') : t('I have finished'), transcribing: t('Say something else'), thinking: t('Interrupt'), speaking: t('Interrupt'), paused: t('Go on') }[state]);
    fill(/** @type {HTMLElement} */ (orb.lastElementChild), icon(state === 'paused' || state === 'idle' ? 'play' : state === 'speaking' || state === 'thinking' ? 'square' : 'mic'));
    muteButton.setAttribute('aria-pressed', String(muted));
    pressButton.setAttribute('aria-pressed', String(byPress));
    wordsButton.setAttribute('aria-pressed', String(captions));
    words.hidden = !captions;
    const still = state === 'paused' || state === 'idle';
    fill(holdButton, icon(still ? 'play' : 'pause'));
    holdButton.setAttribute('aria-label', still ? t('Go on') : t('Pause'));
    holdButton.title = still ? t('Go on') : t('Pause');
    muteButton.disabled = still;
  };
  /** The circle follows the voice. It only moves during a conversation, and not for somebody who wants less of that. */
  const move = async () => {
    const calm = document.documentElement.dataset.motion === 'less' || matchMedia('(prefers-reduced-motion: reduce)').matches;
    while (ears && !calm) {
      const level = turns.state === 'speaking' ? reader?.level() ?? 0 : turns.state === 'listening' ? ears.level() : 0;
      orb.style.setProperty('--level', String(Math.max(0, level)));
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
    orb.style.setProperty('--level', '0');
  };
  const hide = () => { if (document.hidden && turns.tell('hold')) say(t('Live Mode pauses while you are somewhere else.')); };
  document.addEventListener('visibilitychange', hide, { signal: life.signal });
  host.signal.addEventListener('abort', () => dialog.close(), { once: true, signal: life.signal });

  show();
  draw();
  void wake();
  await dialog.closed;
  life.abort();
  turns.tell('end');
  silence();
  sleep();
  clearTimeout(lonely);
  end();
  await context.close();
}
