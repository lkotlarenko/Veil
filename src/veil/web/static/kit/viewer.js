/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Shows one picture or video after the other, full screen.

import { CAN_MOVE, createAnimatedPlayer, lookForMotion } from '../components/animated-player.js';
import { createSubtitles } from '../components/subtitles.js';
import { onAction } from '../input/actions.js';
import { focusables, focusElement } from '../input/focus.js';
import { clock } from './clock.js';
import { showModal, toast } from './dialog.js';
import { button, explain, fill, h, icon } from './dom.js';
import { LOCALE, t } from './i18n.js';
import { prefs, setPrefs } from './prefs.js';
import { createView } from './viewer-view.js';
import { createZoom } from './zoom.js';

/**
 * ``sources`` are tried in order until one works. ``ready`` returns a promise if
 * an item must be loaded first. ``actions`` are more buttons, such as for putting an item somewhere else. Each can have a ``key``.
 * With ``wide``, a phone does not show it, because there it can be found in the details.
 * With ``ref``, Veil looks for subtitles of a video, and helps to play a picture that moves. Without ``save``, there is no star.
 * @typedef {{ name: string, sources: { url: string, kind: string }[], saved?: boolean, ref?: string, download?: string, link?: string }} ViewerItem
 * @typedef {{ count: () => number, item: (index: number) => ViewerItem, need?: (index: number) => void, ready?: (index: number) => Promise<void> | undefined,
 *   save?: (index: number) => Promise<void>, actions?: { label: string, icon: string, key?: string, wide?: boolean, run: (index: number) => unknown }[], caption?: (index: number, signal: AbortSignal) => Promise<string>, details?: (index: number, close: () => void, redraw: () => void, player: () => HTMLMediaElement | null) => import('./dom.js').Child[],
 *   speech?: { panel: (index: number, player: import('../components/spoken.js').Player, signal: AbortSignal) => HTMLElement, opened: (index: number, player: import('../components/spoken.js').Player, signal: AbortSignal) => void } }} ViewerList
 * ``speech`` makes subtitles: its panel belongs to the other settings for subtitles, and it hears of each video that opens
 */

const HIDE_AFTER = 2800;
const REST = 700; // Somebody who goes on more quickly than this does not read.
const SKIP_SECONDS = 5;

/**
 * @param {ViewerList} list
 * @param {number} start
 * @returns {Promise<number>} the last position, when the viewer closes
 */
export async function openViewer(list, start) {
  let index = start;
  /** @type {HTMLImageElement | HTMLVideoElement | HTMLCanvasElement | null} */
  let media = null;
  let hideTimer = 0;
  let slideTimer = 0;
  let sliding = false;
  /** Somebody has put the controls away. They stay away until they are wanted again. */
  let away = false;
  let explained = false;
  /** A finger or the mouse is down on the controls, such as on the handle of the timeline. */
  let held = false;

  const area = h('div', { class: 'stage-media', tabIndex: 0, role: 'group', 'aria-label': t('Picture or video'), data: { first: '' } });
  const title = h('p', { class: 'grow cut' });
  const position = h('span', { class: 'soft small' });
  /** @param {string} label @param {string} name @param {() => void} onClick @param {boolean} [pressed] */
  const tool = (label, name, onClick, pressed) => button({ label, icon: name, iconOnly: true, onClick, pressed });
  const saveButton = tool(t('Save'), 'star', () => { void save(); }, false);
  const downloadLink = h('a', { class: 'button icon-only', 'aria-label': t('Download'), title: t('Download'), download: '' }, icon('download'));
  const postLink = h('a', { class: 'button icon-only', 'aria-label': t('Open the original page'), title: t('Open the original page'), target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'));
  const slideButton = tool(t('Slideshow'), 'circle-play', () => slide(!sliding), false);
  const blurButton = tool(t('Blur'), 'eye-off', () => blur(), prefs.blur);
  const fullButton = tool(t('Full screen'), 'maximize', () => { void toggleFullScreen(); });
  const detailsButton = tool(t('Details'), 'info', () => togglePanel('details'), false);
  const subtitleButton = tool(t('Subtitles'), 'captions-off', () => togglePanel('subtitles'), false);
  const sizeButton = tool(t('Size on the screen'), 'proportions', () => togglePanel('size'), false);
  for (const item of [subtitleButton, sizeButton]) item.setAttribute('aria-expanded', 'false');
  const { zoom, pan, reset, movable, scale, quarters, turn: turnTo } = createZoom({ area, target: () => media, exact: true, changed: () => stir(), lifted: (event, gesture) => lifted(event, gesture) });
  const view = createView({ area, media: () => media, zoom, whole: () => reset(), quarters, turn: () => rotate(), changed: () => { sizeButton.setAttribute('aria-pressed', String(view.fit() !== 'fit')); stir(); } });
  view.speedButton.setAttribute('aria-expanded', 'false');
  view.speedButton.addEventListener('click', () => togglePanel('speed'));

  const playButton = tool(t('Play or pause'), 'pause', () => togglePlay());
  const muteButton = tool(t('Sound'), 'volume-2', () => mute(), false);
  const loopButton = tool(t('Repeat'), 'repeat', () => { setPrefs({ loop: !prefs.loop }); applyVideo(); }, prefs.loop);
  const time = h('span', {});
  const seek = h('input', { type: 'range', class: 'range', min: 0, max: 1000, value: 0, 'aria-label': t('Position'), on: { input: () => { if (media instanceof HTMLVideoElement && media.duration) media.currentTime = (Number(seek.value) / 1000) * media.duration; } } });
  const volume = h('input', { type: 'range', class: 'range volume', min: 0, max: 100, step: 5, value: prefs.volume * 100, 'aria-label': t('Volume'), on: { input: () => { setPrefs({ volume: Number(volume.value) / 100, muted: false }); applyVideo(); } } });
  const videoRow = h('div', { class: 'stage-video', hidden: true }, playButton, subtitleButton, time, seek, view.speedButton, loopButton, muteButton, volume);
  /** What the picture shows, in words. */
  const captionLine = h('p', { class: 'stage-caption any-name', role: 'status', hidden: true });
  const playerRow = h('div', { class: 'stage-player' });
  /** A picture that moves. @type {ReturnType<typeof createAnimatedPlayer> | null} */
  let player = null;

  // A phone has less room, and there two taps or two fingers zoom.
  const zoomButtons = [tool(t('Turn'), 'rotate-cw', () => rotate()), tool(t('Zoom out'), 'zoom-out', () => zoom(1 / 1.4)), tool(t('Zoom in'), 'zoom-in', () => zoom(1.4))];
  for (const item of [...zoomButtons, fullButton]) item.classList.add('wide-only');

  const showButton = h('button', { type: 'button', class: 'button stage-show', hidden: true, on: { click: () => putAway(false) } }, icon('chevron-up'), t('Show controls'));
  const bars = [
    h('div', { class: 'stage-bar top' }, title, position, tool(t('Hide controls'), 'chevron-down', () => putAway(true)), sizeButton, blurButton, button({ label: t('Close'), icon: 'x', iconOnly: true, onClick: () => dialog.close() })),
    h('div', { class: 'stage-bar' }, captionLine, videoRow, playerRow, h('div', { class: 'stage-buttons' },
      tool(t('Previous'), 'chevron-left', () => go(-1)), list.save && saveButton, (list.actions || []).map(action => { const button = tool(action.label, action.icon, () => action.run(index)); button.classList.toggle('wide-only', !!action.wide); return button; }), list.details && detailsButton, slideButton,
      zoomButtons, downloadLink, postLink, document.fullscreenEnabled && fullButton, tool(t('Next'), 'chevron-right', () => go(1))))];
  const stage = h('div', { class: 'stage' }, area,
    h('button', { type: 'button', class: 'button icon-only stage-step previous', tabIndex: -1, 'aria-label': t('Previous'), on: { click: () => go(-1) } }, icon('chevron-left')),
    h('button', { type: 'button', class: 'button icon-only stage-step next', tabIndex: -1, 'aria-label': t('Next'), on: { click: () => go(1) } }, icon('chevron-right')),
    bars, showButton);
  const dialog = h('dialog', { class: 'viewer', 'aria-label': t('Viewer'), data: { prompts: 'viewer' } }, stage);

  // --- Showing ---

  /** What somebody uses must not disappear. A click leaves the focus on a button, but that alone is no use of it. */
  const inUse = () => {
    if (held) return true;
    const { input } = document.documentElement.dataset;
    if (stage.querySelector('.stage-panel')) return true;
    if (input === 'touch') return false; // There, the browser believes that the last button is still pointed at.
    return !!stage.querySelector('.stage-bar:hover, .stage-show:hover') || (input !== 'mouse' && !!stage.querySelector('.stage-bar :focus, .stage-show:focus'));
  };
  const wake = () => {
    stage.classList.remove('quiet');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!inUse() && media && !(media instanceof HTMLVideoElement && media.paused) && (!player || player.isPlaying())) stage.classList.add('quiet');
    }, HIDE_AFTER);
  };
  /** Something happens. Controls that can be seen stay a little longer, and hidden ones stay hidden. */
  const stir = () => { if (!away && !stage.classList.contains('quiet')) wake(); };
  /** What the key and the button for the controls do. */
  const turn = () => { if (!away && stage.classList.contains('quiet')) wake(); else putAway(!away); };
  /** What somebody has turned, until the viewer closes. @type {Map<number, number>} */
  const turned = new Map();
  const rotate = () => { if (!media) return; reset(); turnTo(quarters() + 1); turned.set(index, quarters()); view.place(); pan(0, 0); stir(); };
  /** Is the mouse where the controls are, or on a button at the side? @param {PointerEvent} event */
  const near = event => [...stage.querySelectorAll('.stage-bar, .stage-step, .stage-show')].some(part => {
    const { left, right, top, bottom, width } = part.getBoundingClientRect();
    return width > 0 && event.clientX >= left && event.clientX <= right && event.clientY >= top && event.clientY <= bottom;
  });
  /** Hide the controls until somebody wants them, or show them again. @param {boolean} next */
  const putAway = next => {
    if (away === next) return;
    const inside = next ? bars.some(bar => bar.contains(document.activeElement)) : document.activeElement === showButton;
    away = next;
    stage.classList.toggle('away', away);
    showButton.hidden = !away;
    if (inside) area.focus();
    if (away && !explained) { explained = true; toast(t('The controls are hidden. Click or tap the picture, or press H, to see them again.')); }
    wake();
  };

  /** Ends the search for motion in a picture that is not shown any more. */
  let looking = new AbortController();
  /** The same for the words. */
  let reading = new AbortController();
  let restTimer = 0;
  /** Belongs to the video that is shown. */
  let watching = new AbortController();
  /** @type {HTMLElement | null} */
  let speechPanel = null;
  const drop = () => {
    clearTimeout(restTimer);
    watching.abort();
    speechPanel = null;
    reading.abort();
    captionLine.hidden = true;
    if (media instanceof HTMLVideoElement) { media.pause(); media.removeAttribute('src'); media.load(); }
    player?.close();
    player = null;
    fill(playerRow);
    looking.abort();
    media?.remove();
    media = null;
    subtitles.close();
    clearTimeout(slideTimer);
  };

  /** @param {number} next */
  const show = next => {
    index = next;
    const waiting = list.ready?.(index);
    drop();
    if (waiting) {
      fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner')));
      void waiting.then(() => { if (index === next && dialog.open && !media && !list.ready?.(next)) show(next); });
      return;
    }
    const item = list.item(index);
    turnTo(turned.get(index) || 0);
    reset();
    title.textContent = item.name;
    position.textContent = t`${(index + 1).toLocaleString(LOCALE)} of ${list.count().toLocaleString(LOCALE)}`;
    showSaved(!!item.saved);
    downloadLink.hidden = !item.download;
    if (item.download) downloadLink.href = item.download;
    postLink.hidden = !item.link;
    if (item.link) postLink.href = item.link;
    load(item, 0);
    if (panel.isConnected && (shownPanel === 'subtitles' || shownPanel === 'speed') && videoRow.hidden) togglePanel();
    drawPanel();
    list.need?.(index + 5);
    read();
    stir();
  };

  /** Show what is written about a picture, as soon as somebody stays with it. */
  const read = () => {
    if (!list.caption) return;
    reading = new AbortController();
    const { signal } = reading;
    const mine = index;
    restTimer = setTimeout(() => {
      list.caption?.(mine, signal).then(text => { if (!signal.aborted && text) { captionLine.textContent = text; captionLine.hidden = false; stir(); } }, () => {}); // The picture is what counts.
    }, REST);
  };

  /** @param {boolean} saved */
  const showSaved = saved => {
    saveButton.setAttribute('aria-pressed', String(saved));
    saveButton.setAttribute('aria-label', saved ? t('Remove from saved') : t('Save'));
    saveButton.title = saved ? t('Remove from saved') : t('Save');
    fill(saveButton, icon('star', saved ? 'icon-filled' : ''));
  };

  /** @param {ViewerItem} item @param {number} attempt */
  const load = (item, attempt) => {
    const source = item.sources[attempt];
    const plays = source?.kind === 'video' || source?.kind === 'audio';
    videoRow.hidden = !plays;
    if (!source) {
      media = null;
      const wasVideo = item.sources.at(-1)?.kind === 'video';
      fill(area, h('div', { class: 'empty' }, icon(wasVideo ? 'film' : 'image'),
        h('p', {}, wasVideo ? t('This browser cannot play this video. It probably does not know the format.') : t('This file cannot be shown here. Your browser may not know its format, or it no longer exists.')),
        item.download && h('p', { class: 'small' }, wasVideo ? t('Download it and open it with a video player such as the one of your system.') : t('You can still download it.'))));
      if (sliding) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000);
      return;
    }
    const failed = () => { if (media === element) { drop(); load(item, attempt + 1); } };
    const ready = () => {
      if (media !== element) return;
      view.place();
      area.querySelector('.empty')?.remove();
      if (sliding && !(element instanceof HTMLVideoElement)) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000);
      prepareNext();
    };
    /** @type {HTMLImageElement | HTMLVideoElement | HTMLCanvasElement} */
    let element;
    if (plays) {
      const video = h('video', { class: 'private', playsInline: true, preload: 'auto', src: source.url, 'aria-label': item.name, on: {
        error: failed, loadeddata: () => { if (video.videoWidth || source.kind === 'audio') ready(); else failed(); }, // Only the sound can be played.
        timeupdate: showTime, durationchange: showTime,
        play: showPlaying, pause: showPlaying, ended: () => { if (sliding) go(1); },
      } });
      element = video;
      media = video;
      applyVideo();
      // Browsers refuse sound before the first click, but never a silent video.
      video.play().catch(() => { if (media === video && !video.error) { video.muted = true; video.play().catch(() => {}); } });
    } else {
      const image = h('img', { class: 'private', alt: item.name, draggable: false, on: { error: failed }, src: source.url });
      element = image;
      media = image;
      looking = new AbortController();
      const { signal } = looking;
      const loaded = new Promise(resolve => image.addEventListener('load', resolve));
      if (!CAN_MOVE.test(item.name) && !CAN_MOVE.test(source.url)) void loaded.then(ready);
      else {
        image.hidden = true; // It would begin to move before anybody knows whether it may.
        void lookForMotion({ url: source.url, name: item.name, ref: item.ref }, signal).catch(() => null).then(motion => {
          if (signal.aborted) return;
          const still = () => { image.hidden = false; void loaded.then(ready); };
          if (!motion) { still(); return; }
          player = createAnimatedPlayer({ url: source.url, name: item.name, ref: item.ref, motion, ready: () => ready(), changed: () => stir(), failed: () => {
            if (signal.aborted) return;
            player?.element.replaceWith(image);
            fill(playerRow);
            [player, media, element] = [null, image, image];
            still();
          } });
          image.replaceWith(player.element);
          [media, element] = [player.element, player.element];
          fill(playerRow, player.controls);
        });
      }
    }
    fill(area, h('div', { class: 'empty' }, icon('loader-circle', 'spinner')));
    area.append(element);
    if (element instanceof HTMLVideoElement) { area.append(subtitles.element); void openSubtitles(element, item.ref); }
    if (source.kind === 'audio') area.prepend(h('div', { class: 'stage-sound' }, icon('file-music')));
  };

  const prepareNext = () => {
    const source = index + 1 < list.count() ? list.item(index + 1).sources[0] : null;
    if (source?.kind === 'image') new Image().src = source.url;
  };

  /** @param {number} step */
  const go = step => {
    const next = index + step;
    if (next >= 0 && next < list.count()) show(next);
    else if (sliding && list.count()) show(0);
    else { stir(); toast(step > 0 ? t('This is the last one.') : t('This is the first one.')); }
  };

  // --- Video ---

  const applyVideo = () => {
    loopButton.setAttribute('aria-pressed', String(prefs.loop));
    fill(muteButton, icon(prefs.muted || !prefs.volume ? 'volume-x' : 'volume-2'));
    muteButton.setAttribute('aria-pressed', String(prefs.muted));
    if (media instanceof HTMLVideoElement) { media.loop = prefs.loop && !sliding; media.volume = prefs.volume; media.muted = prefs.muted; view.pace(); }
  };
  const mute = () => { setPrefs({ muted: !prefs.muted }); applyVideo(); };
  const showPlaying = () => {
    if (media instanceof HTMLVideoElement) fill(playButton, icon(media.paused ? 'play' : 'pause', 'icon-filled'));
    stir();
  };
  const showTime = () => {
    if (!(media instanceof HTMLVideoElement)) return;
    time.textContent = `${clock(media.currentTime)} / ${clock(media.duration)}`;
    if (media.duration) seek.value = String((media.currentTime / media.duration) * 1000);
  };
  const togglePlay = () => {
    if (player) { player.toggle(); return; }
    if (!(media instanceof HTMLVideoElement)) return;
    if (media.paused) media.play().catch(() => {}); else media.pause();
  };
  /** @param {number} seconds */
  const skip = seconds => { if (media instanceof HTMLVideoElement && media.duration) { media.currentTime = Math.max(0, Math.min(media.duration, media.currentTime + seconds)); stir(); } };

  const subtitles = createSubtitles({ changed: () => {
    fill(subtitleButton, icon(subtitles.isOn() ? 'captions' : 'captions-off'));
    subtitleButton.setAttribute('aria-pressed', String(subtitles.isOn()));
    if (shownPanel === 'subtitles') drawPanel();
  } });

  /** @type {import('../components/spoken.js').Player} */
  const listener = { offer: (track, now) => subtitles.offer(track, now), withdraw: id => subtitles.withdraw(id), seek: at => { if (media instanceof HTMLVideoElement) media.currentTime = subtitles.place(at); } };
  /** @param {HTMLVideoElement} element @param {string} [ref] */
  const openSubtitles = async (element, ref) => {
    watching = new AbortController();
    const { signal } = watching;
    const mine = index;
    await subtitles.open(element, ref);
    if (list.speech && ref && !signal.aborted && !subtitles.any()) setTimeout(() => { if (!signal.aborted) list.speech?.opened(mine, listener, signal); }, REST);
  };
  const subtitleControls = () => {
    if (list.speech && list.item(index).ref && media instanceof HTMLVideoElement) speechPanel ||= list.speech.panel(index, listener, watching.signal);
    return subtitles.controls(speechPanel && h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('Made by Veil')), speechPanel));
  };

  // --- Buttons ---

  const save = async () => {
    const mine = index;
    if (!list.save) return;
    // Somebody may be quicker than the list. Then this waits, too.
    try { await list.ready?.(mine); await list.save(mine); } catch (error) { toast(explain(error), { problem: true }); return; }
    const { saved } = list.item(mine);
    if (mine === index) showSaved(!!saved);
    toast(saved ? t('Saved.') : t('Removed from saved.'));
  };
  /** @param {boolean} on */
  const slide = on => {
    sliding = on;
    slideButton.setAttribute('aria-pressed', String(on));
    clearTimeout(slideTimer);
    applyVideo();
    if (on) { toast(media instanceof HTMLVideoElement ? t('Slideshow: the next one comes when this video ends.') : t`Slideshow: every ${prefs.slideSeconds} seconds.`); if (!(media instanceof HTMLVideoElement)) slideTimer = setTimeout(() => go(1), prefs.slideSeconds * 1000); }
  };
  const blur = () => { setPrefs({ blur: !prefs.blur }); };
  const showBlur = () => blurButton.setAttribute('aria-pressed', String(prefs.blur)); // A gamepad and other pages can change it, too.
  document.addEventListener('veil:prefs', showBlur);
  const toggleFullScreen = async () => {
    try { if (document.fullscreenElement) await document.exitFullscreen(); else await stage.requestFullscreen(); } catch { /* Refused by the browser. */ }
  };

  /** @typedef {'details' | 'subtitles' | 'size' | 'speed'} Panel */
  /** @type {'' | Panel} */
  let shownPanel = '';
  const panel = h('aside', { class: 'stage-panel', data: { column: '' } });
  const drawPanel = () => {
    if (!panel.isConnected) return;
    const active = document.activeElement;
    const place = panel.contains(active) ? focusables(panel).findIndex(item => item === active) : -1;
    const details = shownPanel === 'details';
    const name = { details: t('Details'), subtitles: t('Subtitles'), size: t('Size on the screen'), speed: t('Speed'), '': '' }[shownPanel];
    panel.setAttribute('aria-label', name);
    panel.classList.toggle('see-video', !details);
    fill(panel, h('div', { class: 'dialog-head' }, h('h2', {}, name), button({ label: details ? t('Close details') : shownPanel === 'subtitles' ? t('Close subtitles') : t('Close'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => togglePanel() })),
      h('div', { class: 'dialog-body' }, details ? [h('p', { class: 'grow' }, list.item(index).name), ...list.details?.(index, () => dialog.close(), redraw, () => (media instanceof HTMLMediaElement ? media : null)) || [], slideChoice()] : shownPanel === 'size' ? view.fitControls() : shownPanel === 'speed' ? view.speedControls() : subtitleControls()));
    if (place >= 0) { const items = focusables(panel); (details ? items[0] : items[Math.min(place, items.length - 1)])?.focus(); }
  };
  /** The name or something else in the details has changed. */
  const redraw = () => { title.textContent = list.item(index).name; drawPanel(); };
  const slideChoice = () => {
    if (media instanceof HTMLVideoElement) return h('div', { class: 'field' }, h('span', { class: 'label' }, t('Slideshow')), h('span', { class: 'soft small' }, t('The next one comes when this video ends.')));
    const range = h('input', { type: 'range', class: 'range', min: 2, max: 30, value: prefs.slideSeconds, on: { input: () => { setPrefs({ slideSeconds: Number(range.value) }); label.textContent = text(); } } });
    const text = () => t`Slideshow: ${prefs.slideSeconds} seconds for each picture`;
    const label = h('span', { class: 'label' }, text());
    return h('label', { class: 'field' }, label, range);
  };
  /** Open one of the panels, or close it if it is open. @param {Panel} [which] */
  const togglePanel = which => {
    if (which === 'details' && !list.details) return;
    if (which) putAway(false);
    const next = !which || shownPanel === which ? '' : which;
    shownPanel = next;
    detailsButton.setAttribute('aria-pressed', String(next === 'details'));
    subtitleButton.setAttribute('aria-expanded', String(next === 'subtitles'));
    sizeButton.setAttribute('aria-expanded', String(next === 'size'));
    view.speedButton.setAttribute('aria-expanded', String(next === 'speed'));
    if (next) { stage.append(panel); drawPanel(); panel.querySelector('button')?.focus(); } else { panel.remove(); area.focus(); }
    wake();
  };

  // --- Zoom and gestures ---

  let lastTap = 0;
  let wasQuiet = false;
  const hide = () => { clearTimeout(hideTimer); stage.classList.add('quiet'); };
  /** @param {PointerEvent} event @param {import('./zoom.js').Gesture} gesture */
  const lifted = (event, { dx, dy, time: length, moved }) => {
    if (moved) {
      if (movable() || length > 800) return;
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1);
      else if (dy > 110 && dy > Math.abs(dx) * 1.5) dialog.close();
      return;
    }
    if (event.timeStamp - lastTap < 300) {
      lastTap = 0;
      if (scale() > 1) zoom(0); else zoom(2.5, event.clientX, event.clientY);
      if (wasQuiet) hide(); // Two taps only zoom. The controls are as they were before.
      return;
    }
    lastTap = event.timeStamp;
    wasQuiet = stage.classList.contains('quiet');
    if (away) putAway(false);
    else if (event.pointerType === 'mouse' && (player || media instanceof HTMLVideoElement)) { togglePlay(); wake(); }
    else if (wasQuiet) wake();
    else hide();
  };
  const resized = new ResizeObserver(() => { view.place(); pan(0, 0); });
  resized.observe(area);
  // The mouse finds hidden controls where they are. A video that changes below it is no reason to show them.
  stage.addEventListener('pointermove', event => { if (event.pointerType === 'mouse') { if (near(event)) wake(); else stir(); point(); } });
  let pointTimer = 0;
  const point = () => { stage.classList.add('pointing'); clearTimeout(pointTimer); pointTimer = setTimeout(() => stage.classList.remove('pointing'), HIDE_AFTER); };
  // A finger that is lifted leaves the stage, too. That is no reason to show what it has just hidden.
  stage.addEventListener('pointerleave', event => { if (event.pointerType === 'mouse') stir(); });
  for (const bar of bars) bar.addEventListener('pointerdown', () => { held = true; wake(); });
  for (const end of ['pointerup', 'pointercancel']) stage.addEventListener(end, () => { if (held) { held = false; wake(); } });

  // --- Keys and gamepad ---

  /** @param {number} step */
  const slower = step => { if (!videoRow.hidden) toast(t`Speed ${view.faster(step)}`); };

  /** A hidden button must not keep the focus, for then the arrows would go along the buttons instead of the pictures. */
  const unseen = () => { if ((away || stage.classList.contains('quiet')) && bars.some(bar => bar.contains(document.activeElement))) area.focus(); };
  onAction(dialog, ({ action, x, y, repeated }) => {
    stir();
    unseen();
    const onStage = document.activeElement === area || document.activeElement === dialog;
    const isVideo = media instanceof HTMLVideoElement;
    if (action === 'back') { if (panel.isConnected) { togglePanel(); return true; } return false; }
    if (action === 'extra') { void save(); return true; }
    if (action === 'menu') { if (!repeated) turn(); return true; }
    if (action === 'search') { togglePanel('details'); return true; }
    if (action === 'zoomIn' || action === 'zoomOut') { if (isVideo) skip(action === 'zoomIn' ? SKIP_SECONDS : -SKIP_SECONDS); else zoom(action === 'zoomIn' ? 1.25 : 0.8); return true; }
    if (action === 'pan') { pan(x * -18, y * -18); return true; }
    if (action === 'prevTab' || action === 'nextTab') { if (!repeated) go(action === 'nextTab' ? 1 : -1); return true; }
    if (!onStage) {
      if (action !== 'up' || panel.contains(document.activeElement)) return false;
      const active = document.activeElement;
      if (active === seek || (videoRow.hidden && !player)) { area.focus(); return true; }
      if (videoRow.contains(active) || playerRow.contains(active)) { area.focus(); return true; }
      return false;
    }
    if (action === 'confirm') { if (isVideo || player) togglePlay(); else if (scale() > 1) zoom(0); else zoom(2.5); return true; }
    if (action === 'left' || action === 'right') { go(action === 'right' ? 1 : -1); return true; }
    if (action === 'down' || action === 'up') {
      if (action === 'down') { putAway(false); wake(); }
      const target = panel.isConnected ? focusables(panel)[0] : action === 'down' ? (player ? playerRow.querySelectorAll('button')[1] : isVideo ? playButton : list.save ? saveButton : downloadLink) : null;
      if (target) focusElement(target);
      return true;
    }
    return false;
  });
  dialog.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const target = /** @type {HTMLElement} */ (event.target);
    if (target.matches('textarea, select, [contenteditable], input:not([type=range], [type=checkbox])')) return; // Somebody writes.
    const key = event.key.toLowerCase();
    const actions = /** @type {Record<string, () => void>} */ ({ s: () => { void save(); }, i: () => togglePanel('details'), c: () => { if (!videoRow.hidden) subtitles.toggle(); }, b: blur, f: () => { void toggleFullScreen(); }, m: mute, h: turn, r: rotate, z: () => toast(view.nextFit()), '0': () => reset(), '<': () => slower(-1), '>': () => slower(1) });
    const more = (list.actions || []).find(action => action.key === key);
    if (actions[key] && !event.repeat) actions[key]();
    else if (more && !event.repeat) void more.run(index);
    else if (player && (key === ',' || key === '.')) player.step(key === ',' ? -1 : 1);
    else if (target !== area) return;
    else if (key === ' ' || key === 'enter') { if (player || media instanceof HTMLVideoElement) togglePlay(); else if (key === ' ') slide(!sliding); else zoom(scale() > 1 ? 0 : 2.5); }
    else if (key === 'home') show(0);
    else return;
    event.preventDefault();
    stir();
  });
  dialog.addEventListener('focusin', event => { if (event.target !== area) wake(); }); // A tap on the picture gives it the focus.
  dialog.addEventListener('cancel', event => { if (panel.isConnected) { event.preventDefault(); togglePanel(); } });

  const closed = showModal(dialog);
  show(start);
  await closed;
  document.removeEventListener('veil:prefs', showBlur);
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  drop();
  resized.disconnect();
  clearTimeout(hideTimer);
  clearTimeout(pointTimer);
  clearTimeout(slideTimer);
  return index;
}
