/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
(() => {
'use strict';

const API = (window.VEIL_MEDIA_API_BASE || '').replace(/\/$/, '');
const $ = id => document.getElementById(id);
const tagsInput = $('tag-entry');
const tagChips = $('tag-chips');
const savedEmptyState = $('saved-empty-state');
const avoidInput = $('avoid-tags');
const avoidChips = $('avoid-chips');
const viewer = $('viewer');
const stage = $('media-stage');
const frames = [$('image-a'), $('image-b')];
const videos = [$('video-a'), $('video-b')];
const videoHud = $('video-hud');
const videoTapToggle = $('video-tap-toggle');
const videoPlay = $('video-play-toggle');
const videoMute = $('video-mute-toggle');
const videoLoop = $('video-loop-toggle');
const videoCurrent = $('video-current-time');
const videoDuration = $('video-duration');
const videoVolume = $('video-volume');
const videoSeek = $('video-seek');
const videoFullscreen = $('video-fullscreen-toggle');
const blurOverlay = $('blur-overlay');
const landing = $('landing');
const sourceSelector = $('source-selector');
const sourceEntry = $('source-entry');
const sourceOptions = $('source-options');
const sourceError = $('source-error');
const sourceClear = $('source-clear');
const sourceSwitch = $('source-switch');

const GLOBAL_SETTINGS_KEY = 'app_global_settings';
const GLOBAL_SETTINGS_DEFAULTS = Object.freeze({ volume: 1, blur: 8 });
const GLOBAL_KEYS = { volume: 'veil.volume.v1' };
const FAVICON_NORMAL_HREF = './favicon.svg';
const FAVICON_BG = '#0b0c10';
let faviconBusy = false;
let faviconSpinnerFrame = 0;
let faviconSpinnerTimer = null;
function faviconHref(angleDeg = 0) {
  const a = Number.isFinite(angleDeg) ? angleDeg : 0;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="${FAVICON_BG}"/><circle cx="32" cy="32" r="17" fill="none" stroke="#30343b" stroke-width="6"/><path d="M32 15a17 17 0 0 1 14.7 8.5" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" transform="rotate(${a} 32 32)"/></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}
function stopFaviconSpinner() {
  if (faviconSpinnerTimer) { clearInterval(faviconSpinnerTimer); faviconSpinnerTimer = null; }
  faviconSpinnerFrame = 0;
}
function startFaviconSpinner(link) {
  if (faviconSpinnerTimer) return;
  const tick = () => {
    faviconSpinnerFrame = (faviconSpinnerFrame + 32) % 360;
    link.href = faviconHref(faviconSpinnerFrame);
  };
  link.href = faviconHref(0);
  faviconSpinnerTimer = setInterval(tick, 80);
}
function setFaviconBusy(busy) {
  const link = document.getElementById('app-favicon');
  const next = !!busy;
  if (!link) return;
  if (next) {
    if (!faviconBusy) faviconBusy = true;
    startFaviconSpinner(link);
    return;
  }
  faviconBusy = false;
  stopFaviconSpinner();
  link.href = FAVICON_NORMAL_HREF;
}
const STORAGE_PREFIX = 'veil';
const SOURCE_PINS_KEY = 'veil.source-pins.v1';
const SOURCE_PIN_LIMIT = 100;
const REMOTE_SOURCES = new Map();
let LOCAL_SOURCE = { id: 'local', name: 'Local', aliases: ['local'], source_url: '', enabled: false, password_required: true };
let bootstrapPromise = null;
let sourceMutationBusy = false;
let sourceAddPollTimer = null;
let sourceAddJobId = null;
let sourceToRemove = null;
let removeSourceHoldRaf = 0, removeSourceHoldStart = 0, removeSourcePointerId = null, removeSourceStartX = 0, removeSourceStartY = 0;

const state = {
  token: '', items: [], index: -1, generation: 0, source: null,
  loading: false, localIndexing: false, localHasMore: false, mediaLoadTimer: null, exhausted: false, error: null, estimatedTotal: null, savedMode: false, savedReturn: null, savedMasterItems: [],
  searchBusy: false, externalBusy: false, activeFrame: 0, activeVideo: -1, refreshBusy: false, statusText: '', statusType: '', statusUntil: 0, statusTimer: null,
  searchTags: [], avoidTags: [], editingTagOriginal: null, lastOnlineTags: [], touchTimer: null, longPress: false, uiTimer: null,
  zoom: 1, panX: 0, panY: 0, fit: new WeakMap(),
  drag: false, dragGrabX: 0, dragGrabY: 0, swipeX: 0, swipeY: 0, cursorTimer: null,
  slideshow: false, slideshowTimer: null, slideshowIntervalMs: 5000,
  blurMode: false, blurLevel: 8,
  suppressSearchToastUntil: 0,
  prefetchPosition: -1, prefetchPromise: null, renderSeq: 0,
  saveHoldTimer: null, saveHoldActive: false, rightDownAt: 0, savedRightHoldTimer: null, savedRightHoldActive: false, searchPostHoldTimer: null, searchPostHoldActive: false, searchPostHoldTriggered: false, searchPostHoldPointerId: null, searchPostHoldX: 0, searchPostHoldY: 0
};

const mediaCache = new Map();
const cacheOrder = [];
const MAX_CACHE = 8;
const IMAGE_PREFETCH_COUNT = 1;
const IMAGE_PREFETCH_DELAY_MS = 650;
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 5;
const FIT_FRACTION_X = 1;
const FIT_FRACTION_Y = 1;
const MAX_UPSCALE = 8;
const UI_HIDE_MS = 3000;
const MOBILE_UI_HIDE_MS = 3200;
const MOBILE_LANDSCAPE_UI_HIDE_MS = 1800;
const MOBILE_ORIENTATION_REVEAL_MS = 1200;
const TOP_REVEAL_BASE = 84;
const TOP_REVEAL_VH = 0.10;
const CURSOR_HIDE_MS = UI_HIDE_MS;
const EDGE_REVEAL_PX = 92;
const TOAST_GAP_PX = 12;
let localIndexPollTimer = null;
let remoteIndexPollTimer = null;
let batchPollTimer = null;
let localFilenameResizeObserver = null;
const imagePrefetchRequests = new Map();
const imageReadyRequests = new Map();
const progressiveLoadTimers = new Set();
const transientUiTimers = new Set();
function trackUiTimeout(callback, delay) {
  let timer = null;
  timer = setTimeout(() => { transientUiTimers.delete(timer); callback(); }, delay);
  transientUiTimers.add(timer);
  return timer;
}
let activeMediaCacheKey = "";
let scheduledPrefetch = null;
const MOBILE_TOUCH_MEDIA = window.matchMedia('(hover: none) and (pointer: coarse) and ((max-width: 1100px) or (max-height: 820px))');
const SEARCH_POST_HOLD_MS = 500;
const SEARCH_POST_HOLD_MOVE_PX = 18;

let removeFullscreenSync = null;

function getFullscreenElement() {
  return document.fullscreenElement || document.webkitFullscreenElement || document.mozFullScreenElement || null;
}
function isViewerFullscreen() {
  const fs = getFullscreenElement();
  return fs === viewer || fs === document.documentElement;
}
function isVideoNativeFullscreen() {
  const v = activeVideo?.();
  return !!(v && v.webkitDisplayingFullscreen);
}
function syncMobileFullscreenState() {
  const fs = getFullscreenElement();
  const active = fs === viewer || fs === document.documentElement || isVideoNativeFullscreen();
  document.body.classList.toggle('mobile-fullscreen', !!active && isMobileTouchUI());
  viewer.classList.toggle('mobile-fullscreen', !!active && isMobileTouchUI());
  const on = !!active;
  if (videoFullscreen) {
    videoFullscreen.textContent = on ? '⛶' : '⛶';
    videoFullscreen.setAttribute('aria-label', on ? 'Exit fullscreen' : 'Enter fullscreen');
    videoFullscreen.title = on ? 'Exit fullscreen' : 'Fullscreen';
    videoFullscreen.classList.toggle('active', on);
  }
  refitActive();
  if (isMobileTouchUI()) setMobileUIVisible(true, { schedule: true });
}
function bindFullscreenSync() {
  const events = ['fullscreenchange', 'webkitfullscreenchange', 'mozfullscreenchange'];
  const onFullscreenChange = () => syncMobileFullscreenState();
  const onFullscreenError = () => {
    if (!isMobileTouchUI()) return;
    setMobileUIVisible(true);
    setStatus('Browser fullscreen was denied; staying in immersive view.', 'error', 3200);
  };
  for (const eventName of events) document.addEventListener(eventName, onFullscreenChange, { passive: true });
  document.addEventListener('fullscreenerror', onFullscreenError, { passive: true });
  document.addEventListener('webkitfullscreenerror', onFullscreenError, { passive: true });
  for (const v of videos) {
    v.addEventListener('webkitbeginfullscreen', onFullscreenChange, { passive: true });
    v.addEventListener('webkitendfullscreen', onFullscreenChange, { passive: true });
  }
  removeFullscreenSync = () => {
    for (const eventName of events) document.removeEventListener(eventName, onFullscreenChange);
    document.removeEventListener('fullscreenerror', onFullscreenError);
    document.removeEventListener('webkitfullscreenerror', onFullscreenError);
    for (const v of videos) {
      v.removeEventListener('webkitbeginfullscreen', onFullscreenChange);
      v.removeEventListener('webkitendfullscreen', onFullscreenChange);
    }
    removeFullscreenSync = null;
  };
  return removeFullscreenSync;
}

function api(path) { return `${API}${path}`; }
function localUrl(path) { return path ? api(path) : ''; }
function decorateLocalItems(items) {
  return (Array.isArray(items) ? items : []).map(item => {
    const out = { ...item };
    if (out.source === 'local') {
      if (typeof out.url === 'string') out.url = localUrl(out.url);
      if (typeof out.download_url === 'string') out.download_url = localUrl(out.download_url);
    }
    return out;
  });
}
function normTags(raw) {
  return raw.split(/[,;\n]+/).map(x => x.trim().toLowerCase().replace(/-/g, '_').replace(/\s+/g, '_'))
    .filter(Boolean).filter((x, i, a) => a.indexOf(x) === i);
}
function searchTags() { return [...state.searchTags]; }
function searchString() { return searchTags().join(','); }
function createTagPill(tag, { mode = 'search', onRemove, onEdit } = {}) {
  const pill = document.createElement('span');
  pill.className = `tag-pill ${mode}-tag-pill`;
  pill.dataset.tag = tag;
  const label = document.createElement('button');
  label.type = 'button';
  label.className = 'tag-pill-edit';
  label.textContent = tag;
  label.title = mode === 'search' ? `Edit ${tag}` : `Avoiding ${tag}`;
  label.setAttribute('aria-label', mode === 'search' ? `Edit ${tag}` : `Remove ${tag} from Avoid`);
  if (onEdit) label.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); onEdit(tag); });
  else label.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); });
  const x = document.createElement('button');
  x.type = 'button';
  x.className = 'tag-pill-remove';
  x.textContent = '×';
  x.setAttribute('aria-label', mode === 'search' ? `Remove ${tag}` : `Remove ${tag} from Avoid`);
  if (onRemove) x.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); onRemove(tag); });
  pill.append(label, x);
  return pill;
}
function renderSearchChips() {
  tagChips.replaceChildren();
  $('search-main')?.setAttribute('data-count', String(state.searchTags.length));
  for (const tag of state.searchTags) tagChips.appendChild(createTagPill(tag, { mode: 'search', onEdit: editSearchTag, onRemove: removeSearchTag }));
}
function currentAvoidTags(includePending = false) {
  const committed = Array.isArray(state.avoidTags) ? state.avoidTags : [];
  if (!includePending) return [...committed];
  const pending = normTags(avoidInput?.value || '');
  return normTags([...committed, ...pending].join(','));
}
function renderAvoidChips() {
  if (!avoidChips) return;
  const tags = currentAvoidTags(false);
  $('avoid-wrap')?.setAttribute('data-count', String(tags.length));
  avoidChips.replaceChildren();
  for (const tag of tags) {
    avoidChips.appendChild(createTagPill(tag, { mode: 'avoid', onRemove: removeAvoidTag }));
  }
}
function removeAvoidTag(tag) {
  state.avoidTags = currentAvoidTags(false).filter(value => value !== tag);
  renderAvoidChips();
  persistAvoid();
  updateChrome();
  void sendAvoid(true);
}
function editSearchTag(tag) {
  const index = state.searchTags.indexOf(tag);
  if (index < 0) return;
  state.searchTags.splice(index, 1);
  state.editingTagOriginal = tag;
  tagsInput.value = tag;
  renderSearchChips();
  tagsInput.focus({ preventScroll: true });
  try { tagsInput.setSelectionRange(0, tagsInput.value.length); } catch {}
  setUIVisible();
  updateChrome();
}
function addSearchTag(tag) {
  const clean = normTags(tag)[0]; if (!clean || clean === 'local') return false;
  if (!state.searchTags.includes(clean)) state.searchTags.push(clean);
  renderSearchChips(); return true;
}
function removeSearchTag(tag) { state.searchTags = state.searchTags.filter(x => x !== tag); renderSearchChips(); setUIVisible(); updateChrome(); }
function commitTagEntry() {
  const raw = tagsInput.value;
  const parts = raw.split(/[,;\n]+/);
  const trailingSeparator = /[,;\n]\s*$/.test(raw);
  const pending = trailingSeparator ? '' : (parts.pop() || '');
  for (const part of parts) addSearchTag(part);
  if (pending) { const maybe = normTags(pending)[0]; if (maybe) addSearchTag(maybe); tagsInput.value = ''; }
  else if (trailingSeparator) tagsInput.value = '';
  state.editingTagOriginal = null;
  renderSearchChips();
}

function setSearchTags(tags) { state.searchTags = normTags(Array.isArray(tags) ? tags.join(',') : String(tags || '')).slice(0, 64); tagsInput.value = ''; renderSearchChips(); }
function getSearchInputString(commit = true) { if (commit) commitTagEntry(); return searchString(); }
function commitAvoidEntry() {
  const pending = normTags(avoidInput?.value || '');
  if (pending.length) state.avoidTags = normTags([...currentAvoidTags(false), ...pending].join(','));
  avoidInput.value = '';
  renderAvoidChips();
  persistAvoid();
}
function storageRead(key, fallback) { try { const x = JSON.parse(localStorage.getItem(key)); return x ?? fallback; } catch { return fallback; } }
function storageHas(key) { try { return localStorage.getItem(key) !== null; } catch { return false; } }
// Saved media and pinned searches persist in browser localStorage. Startup never clears them.
function storageWrite(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch {} }
function current() { return state.index >= 0 && state.index < state.items.length ? state.items[state.index] : null; }
function isTyping(event = null) {
  const active = document.activeElement;
  const target = event?.target instanceof Element ? event.target : null;
  const isEditable = element => !!element && (element.matches?.('input, textarea, select, [contenteditable="true"]') || element.isContentEditable === true);
  return isEditable(active) || isEditable(target);
}
function clearChromeFocus() {
  const active = document.activeElement;
  if (active && active !== document.body && active.closest?.('#topbar, #viewer-actions, #hint, #video-hud, .modal-backdrop')) active.blur?.();
}

function isMobileTouchUI() { return MOBILE_TOUCH_MEDIA.matches; }
function mobileViewportLandscape() {
  const vv = window.visualViewport;
  const w = Number.isFinite(vv?.width) && vv.width > 0 ? vv.width : window.innerWidth;
  const h = Number.isFinite(vv?.height) && vv.height > 0 ? vv.height : window.innerHeight;
  return w > h;
}
function mobileLandscapeVideoActive() {
  return isMobileTouchUI() && mobileViewportLandscape() && !!activeVideo?.();
}
function mobileAutoHideDelay() {
  return mobileLandscapeVideoActive() ? MOBILE_LANDSCAPE_UI_HIDE_MS : MOBILE_UI_HIDE_MS;
}
function scheduleMobileAutoHide() {
  clearTimeout(state.uiTimer);
  state.uiTimer = null;
  if (!isMobileTouchUI() || !current()) return;
  if (document.body.classList.contains('panel-open') || document.querySelector('.modal-backdrop:not([hidden])')) return;
  state.uiTimer = setTimeout(() => {
    if (!isMobileTouchUI() || !current() || document.body.classList.contains('panel-open') || document.querySelector('.modal-backdrop:not([hidden])')) return;
    setMobileUIVisible(false, { schedule: false });
  }, mobileAutoHideDelay());
}
function setMobileUIVisible(visible, { schedule = true } = {}) {
  const next = !!visible;
  document.body.classList.toggle('ui-visible', next);
  document.body.classList.toggle('ui-idle', !next);
  document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
  document.body.classList.remove('top-near', 'bottom-near', 'side-near', 'cursor-hidden');
  viewer.classList.toggle('ui-visible', next);
  viewer.classList.toggle('ui-idle', !next);
  clearTimeout(state.uiTimer);
  state.uiTimer = null;
  clearTimeout(state.cursorTimer);
  state.cursorTimer = null;
  if (next && schedule) scheduleMobileAutoHide();
  syncToastOffset();
}
function toggleMobileUI() {
  if (!isMobileTouchUI() || !current()) return;
  setMobileUIVisible(!document.body.classList.contains('ui-visible'));
}
function enterIdle() {
  if (isMobileTouchUI()) {
    setMobileUIVisible(false, { schedule: false });
    return;
  }
  if (isTyping() || document.querySelector('.modal-backdrop:not([hidden])')) {
    state.uiTimer = setTimeout(enterIdle, UI_HIDE_MS);
    return;
  }
  clearChromeFocus();
  document.body.classList.remove('ui-visible', 'top-near', 'bottom-near', 'side-near');
  document.body.classList.add('ui-idle', 'cursor-hidden');
  viewer.classList.remove('ui-visible');
  viewer.classList.add('ui-idle');
  syncToastOffset();
}
function setUIVisible() {
  if (isMobileTouchUI()) {
    setMobileUIVisible(true);
    return;
  }
  viewer.classList.remove('ui-idle');
  document.body.classList.add('ui-visible');
  document.body.classList.remove('ui-idle', 'cursor-hidden');
  clearTimeout(state.uiTimer);
  clearTimeout(state.cursorTimer);
  state.uiTimer = setTimeout(enterIdle, UI_HIDE_MS);
  if (!isTyping()) state.cursorTimer = setTimeout(() => document.body.classList.add('cursor-hidden'), CURSOR_HIDE_MS);
}
function syncMobileTouchMode() {
  if (isMobileTouchUI()) {
    document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
    setMobileUIVisible(!!current());
    refitActive();
    return;
  }
  document.body.classList.remove('mobile-landscape-video', 'mobile-fullscreen');
  viewer.classList.remove('mobile-fullscreen');
  viewer.classList.remove('ui-visible', 'ui-idle');
  setUIVisible();
}
MOBILE_TOUCH_MEDIA.addEventListener?.('change', syncMobileTouchMode);
bindFullscreenSync();

function syncToastOffset() {
  const filename = $('local-filename');
  const visible = filename && !filename.hidden && getComputedStyle(filename).display !== 'none';
  const height = visible ? Math.ceil(filename.getBoundingClientRect().height) : 0;
  document.documentElement.style.setProperty('--toast-bottom-offset', `${height + TOAST_GAP_PX}px`);
}

function counterText() {
  if (state.index < 0) return '';
  if (state.savedMode) return state.items.length ? `${state.index + 1} / ${state.items.length}` : '';
  if (state.source === 'local') {
    const total = Number.isFinite(state.estimatedTotal) ? state.estimatedTotal : null;
    return total != null ? `${state.index + 1} / ${total}${state.localHasMore ? '+' : ''}` : '';
  }
  const total = Number.isFinite(state.estimatedTotal) ? state.estimatedTotal : null;
  if (total != null) return `${state.index + 1} / ${total}`;
  return state.items.length ? `${state.index + 1} / ~${state.items.length}${state.loading ? '+' : ''}` : '';
}

function updateProximity(clientX, clientY) {
  const top = Number.isFinite(clientY) && clientY <= Math.max(TOP_REVEAL_BASE, Math.round(window.innerHeight * TOP_REVEAL_VH));
  const bottom = Number.isFinite(clientY) && clientY >= window.innerHeight - EDGE_REVEAL_PX;
  const left = Number.isFinite(clientX) && clientX <= EDGE_REVEAL_PX;
  const right = Number.isFinite(clientX) && clientX >= window.innerWidth - EDGE_REVEAL_PX;
  document.body.classList.toggle('top-near', top);
  document.body.classList.toggle('bottom-near', bottom);
  document.body.classList.toggle('side-near', left || right);
  // Proximity controls which chrome is eligible to reveal. Any pointer movement
  // is still activity and must always restore the cursor immediately.
  setUIVisible();
}
function sourceDefinition(sourceId = state.source) {
  if (sourceId === 'local') return LOCAL_SOURCE;
  return REMOTE_SOURCES.get(sourceId) || null;
}
function sourceName(sourceId = state.source) {
  return sourceDefinition(sourceId)?.alias || sourceDefinition(sourceId)?.name || sourceId || 'Veil';
}
function sourceStorageKey(kind, sourceId = state.source) {
  const safeSource = String(sourceId || '').trim().toLowerCase().replace(/[^a-z0-9_-]/g, '_');
  return `${STORAGE_PREFIX}.${kind}.${safeSource}.v1`;
}
function pinnedSourceIds() {
  const value = storageRead(SOURCE_PINS_KEY, []);
  return new Set(Array.isArray(value) ? value.map(v => String(v || '').trim().toLowerCase()).filter(Boolean) : []);
}
function isSourcePinned(sourceId) {
  return pinnedSourceIds().has(String(sourceId || '').trim().toLowerCase());
}
function persistPinnedSourceIds(ids) {
  const ordered = [...new Set([...ids].map(v => String(v || '').trim().toLowerCase()).filter(Boolean))].slice(0, SOURCE_PIN_LIMIT);
  try {
    localStorage.setItem(SOURCE_PINS_KEY, JSON.stringify(ordered));
    const saved = JSON.parse(localStorage.getItem(SOURCE_PINS_KEY) || '[]');
    return Array.isArray(saved) && saved.length === ordered.length && saved.every((value, index) => value === ordered[index]);
  } catch {
    return false;
  }
}
function toggleSourcePinned(sourceId) {
  const id = String(sourceId || '').trim().toLowerCase();
  if (!id || id === 'local') return;
  const ids = pinnedSourceIds();
  const pinning = !ids.has(id);
  if (pinning) ids.add(id); else ids.delete(id);
  if (!persistPinnedSourceIds(ids)) {
    setSourceError('Could not save source pins in this browser.');
    return;
  }
  setSourceError('');
  renderSourceOptions(sourceEntry.value);
}
function prunePinnedSourceIds() {
  const ids = pinnedSourceIds();
  const valid = new Set([...REMOTE_SOURCES.keys()].map(v => String(v).toLowerCase()));
  const next = new Set([...ids].filter(id => valid.has(id)));
  if (next.size !== ids.size) persistPinnedSourceIds(next);
}
// Very old releases stored data as "<source>-browser.<name>.v<n>". Move it once to
// the current per-source keys. An old key is removed only after its copy is stored.
const STORAGE_MIGRATION_KEY = 'veil.storage-migrated.v1';
function legacyStorageTarget(sourceId, name) {
  const perSource = {
    'saved.online': 'saved', 'pinned-searches': 'pinned', searches: 'pinned', avoid: 'avoid',
    slideshow: 'slideshow', beta: 'blurMode', 'blur-level': 'blurLevel', 'recent-searches.online': 'recent'
  };
  if (name === 'volume') return GLOBAL_KEYS.volume;
  if (name === 'saved.local') return sourceStorageKey('saved', 'local');
  if (name === 'recent-searches.local') return sourceStorageKey('recent', 'local');
  return Object.hasOwn(perSource, name) ? sourceStorageKey(perSource[name], sourceId) : null;
}
function migrateLegacyStorage() {
  if (storageHas(STORAGE_MIGRATION_KEY)) return;
  try {
    // Sorting puts "pinned-searches" before the older "searches" key, so newer data wins.
    for (const key of Object.keys(localStorage).sort()) {
      const match = /^([a-z0-9_]+)-browser\.([a-z.-]+)\.v\d+$/.exec(key);
      const target = match && legacyStorageTarget(match[1], match[2]);
      if (!target) continue;
      if (!storageHas(target)) localStorage.setItem(target, localStorage.getItem(key));
      if (storageHas(target)) localStorage.removeItem(key);
    }
    localStorage.setItem(STORAGE_MIGRATION_KEY, 'true');
  } catch {}
}
migrateLegacyStorage();
function resolveSourceToken(value) {
  const token = String(value || '').trim().toLowerCase();
  if (!token) return null;
  if (token === 'local' || token === LOCAL_SOURCE.name.toLowerCase() || (LOCAL_SOURCE.aliases || []).includes(token)) return 'local';
  for (const definition of REMOTE_SOURCES.values()) {
    if (definition.id === token || definition.name.toLowerCase() === token || (definition.aliases || []).includes(token)) return definition.id;
  }
  return null;
}
function setSourceError(text = '') {
  sourceError.textContent = text;
  sourceError.hidden = !text;
}
function renderSourceOptions(filter = '') {
  const needle = String(filter || '').trim().toLowerCase();
  sourceOptions.replaceChildren();
  prunePinnedSourceIds();

  const addButton = document.createElement('button');
  addButton.type = 'button';
  addButton.className = 'source-option source-option-add';
  addButton.setAttribute('aria-label', 'Add a booru source');
  addButton.innerHTML = '<span class="source-option-add-icon" aria-hidden="true">＋</span><span class="source-option-copy"><span class="source-option-name">Add Booru</span><span class="source-option-meta">Validate and add a source</span></span>';
  addButton.addEventListener('click', openAddBooruDialog);
  sourceOptions.appendChild(addButton);

  const pinned = pinnedSourceIds();
  const remoteEntries = [...REMOTE_SOURCES.values()]
    .filter(item => item.enabled !== false)
    .sort((a, b) => {
      const ap = pinned.has(String(a.id).toLowerCase()) ? 0 : 1;
      const bp = pinned.has(String(b.id).toLowerCase()) ? 0 : 1;
      if (ap !== bp) return ap - bp;
      return String(a.alias || a.name || a.id).localeCompare(String(b.alias || b.name || b.id), undefined, { sensitivity: 'base' });
    });
  const pinnedEntries = remoteEntries.filter(item => pinned.has(String(item.id).toLowerCase()));
  const unpinnedEntries = remoteEntries.filter(item => !pinned.has(String(item.id).toLowerCase()));
  const entries = [...pinnedEntries, LOCAL_SOURCE, ...unpinnedEntries];
  let visibleCount = 0;
  let visiblePinned = 0;

  for (const item of entries) {
    const haystack = `${item.alias || item.name || item.id} ${item.id}`.toLowerCase();
    if (needle && !haystack.includes(needle)) continue;
    visibleCount++;
    const isLocal = item.id === 'local';
    const pinnedNow = !isLocal && pinned.has(String(item.id).toLowerCase());

    const shell = document.createElement('div');
    shell.className = `source-option-shell${pinnedNow ? ' is-pinned' : ''}`;
    shell.dataset.sourceId = item.id;

    const button = document.createElement('button');
    button.type = 'button';
    button.className = `source-option${isLocal && item.enabled === false ? ' source-option-disabled' : ''}`;
    button.dataset.sourceId = item.id;
    if (isLocal && item.enabled === false) button.dataset.disabled = 'true';

    const copy = document.createElement('span'); copy.className = 'source-option-copy';
    const title = document.createElement('span'); title.className = 'source-option-name'; title.textContent = item.alias || item.name || item.id;
    const meta = document.createElement('span'); meta.className = 'source-option-meta'; meta.textContent = isLocal && item.enabled === false ? 'Not configured' : item.id;
    copy.append(title, meta);
    button.append(copy);
    button.setAttribute('aria-disabled', isLocal && item.enabled === false ? 'true' : 'false');

    button.addEventListener('click', () => {
      if (button.dataset.longPressed === 'true') { button.dataset.longPressed = ''; return; }
      sourceEntry.value = item.id; void selectSource(item.id);
    });

    const openSource = () => {
      const target = String(item.source_url || '').trim();
      if (!/^https:\/\//i.test(target)) { setSourceError('Source does not expose a safe web URL.'); return; }
      const opened = window.open(target, '_blank', 'noopener,noreferrer');
      if (!opened) setSourceError('Browser blocked the new tab.');
    };

    button.addEventListener('contextmenu', event => {
      event.preventDefault(); event.stopPropagation();
      if (isLocal) { setSourceError('Local files cannot be opened in the browser as a filesystem tab.'); return; }
      if (isMobileTouchUI()) return;
      openSource();
    });

    if (!isLocal) {
      let holdTimer = null;
      let holdPointerId = null;
      let holdTriggered = false;
      let holdStartX = 0, holdStartY = 0;
      const cancelCardHold = () => { if (holdTimer) clearTimeout(holdTimer); holdTimer = null; holdPointerId = null; };
      button.addEventListener('pointerdown', event => {
        if (!event.isPrimary || (event.pointerType === 'mouse' && event.button !== 0)) return;
        holdTriggered = false; holdPointerId = event.pointerId; holdStartX = event.clientX; holdStartY = event.clientY;
        button.dataset.longPressed = '';
        try { event.preventDefault(); button.setPointerCapture(event.pointerId); } catch {}
        holdTimer = setTimeout(() => {
          holdTimer = null; holdTriggered = true; button.dataset.longPressed = 'true';
          openRemoveSourceDialog(item);
        }, 650);
      });
      button.addEventListener('pointermove', event => {
        if (event.pointerId !== holdPointerId) return;
        if (Math.hypot(event.clientX - holdStartX, event.clientY - holdStartY) > 20) cancelCardHold();
      }, {passive:true});
      ['pointerup','pointercancel'].forEach(type => button.addEventListener(type, event => {
        if (event.pointerId !== holdPointerId) return;
        const triggered = holdTriggered; cancelCardHold();
        if (triggered && event.cancelable) event.preventDefault();
      }));

      const pinButton = document.createElement('button');
      pinButton.type = 'button';
      pinButton.className = 'source-pin-button';
      pinButton.setAttribute('aria-pressed', pinnedNow ? 'true' : 'false');
      pinButton.setAttribute('aria-label', pinnedNow ? `Unpin ${item.alias || item.name || item.id}` : `Pin ${item.alias || item.name || item.id}`);
      pinButton.title = pinnedNow ? 'Unpin source' : 'Pin source';
      pinButton.innerHTML = '<svg class="lucide" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.12 2.12 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.12 2.12 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.12 2.12 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.12 2.12 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.12 2.12 0 0 0 1.597-1.16z"/></svg>';
      pinButton.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); toggleSourcePinned(item.id); });
      shell.append(button, pinButton);
      if (pinnedNow) visiblePinned++;
    } else {
      shell.append(button);
    }
    sourceOptions.appendChild(shell);
  }

  if (!visibleCount) {
    const empty = document.createElement('div'); empty.className = 'source-options-empty'; empty.textContent = 'No matching sources'; sourceOptions.appendChild(empty);
  }
  const hint = document.querySelector('.landing-hint');
  if (hint) {
    if (needle) hint.textContent = `${visibleCount} matching source${visibleCount === 1 ? '' : 's'}`;
    else if (!REMOTE_SOURCES.size) hint.textContent = LOCAL_SOURCE.enabled ? 'No online sources yet. Choose Add Booru to add one.' : 'Nothing here yet. Choose Add Booru, or set up Local Files in sources.json.';
    else if (visiblePinned) hint.textContent = `${visibleCount} sources · ${visiblePinned} pinned · hold to remove`;
    else hint.textContent = `${visibleCount} sources · ☆ pin · hold to remove`;
  }
}

function showSourceMutationResults(results) {
  const box = $('add-booru-results'); if (!box) return;
  box.replaceChildren();
  for (const result of results) {
    const row = document.createElement('div'); row.className = `source-result source-result-${result.status}`;
    const label = document.createElement('strong'); label.textContent = result.alias || result.url || result.id || 'Source';
    const message = document.createElement('span'); message.textContent = result.status === 'valid' ? `Added as ${result.id}` : (result.message || result.status);
    row.append(label, message); box.appendChild(row);
  }
  box.hidden = !results.length;
}

function openAddBooruDialog() {
  closePanels();
  $('add-booru-input').value = '';
  $('add-booru-results').hidden = true;
  $('add-booru-dialog').hidden = false;
  setTimeout(() => $('add-booru-input').focus({preventScroll:true}), 0);
}
function closeAddBooruDialog() { $('add-booru-dialog').hidden = true; }

function parseBooruInput(raw) {
  const lines = String(raw || '').replace(/\r/g, '').split(/[\n;]+/).map(x => x.trim()).filter(Boolean);
  const seen = new Set();
  const valid = [];
  const results = [];
  for (const value of lines) {
    let url;
    try {
      url = new URL(/^https?:\/\//i.test(value) ? value : `https://${value}`);
    } catch {
      results.push({status:'failed', url:value, message:'Invalid URL.'});
      continue;
    }
    const host = url.hostname.toLowerCase();
    const acceptable = url.protocol === 'https:' && !!host && !url.username && !url.password && !host.includes('..') && host.includes('.');
    if (!acceptable) {
      results.push({status:'failed', url:value, message:'Enter a public HTTPS URL such as https://example.booru.org/.'});
      continue;
    }
    url.hash = '';
    const normalized = url.href.replace(/\/$/, '');
    const key = normalized.toLowerCase();
    if (seen.has(key)) {
      results.push({status:'skipped', url:value, message:'Duplicate URL in this request.'});
      continue;
    }
    seen.add(key);
    valid.push(normalized);
  }
  return {valid, results};
}

function stopSourceAddPolling() {
  if (sourceAddPollTimer) clearTimeout(sourceAddPollTimer);
  sourceAddPollTimer = null; sourceAddJobId = null;
  if (!sourceMutationBusy) return;
}
function mergeSourceMutationResults(localResults, remoteResults) {
  const byUrl = new Map((localResults || []).map(item => [String(item.url || '').trim(), item]));
  for (const item of (remoteResults || [])) byUrl.set(String(item.url || '').trim(), item);
  return [...byUrl.values()];
}
function applySourceList(definitions) {
  if (!Array.isArray(definitions)) return;
  REMOTE_SOURCES.clear();
  for (const def of definitions) if (def?.id && def.enabled !== false) REMOTE_SOURCES.set(def.id, def);
  renderSourceOptions(sourceEntry.value);
}
async function pollSourceAddJob(initialResults = []) {
  if (!sourceAddJobId) return;
  try {
    const response = await fetch(api(`/api/sources/add/status?id=${encodeURIComponent(sourceAddJobId)}`), {credentials:'same-origin', headers:{'X-Veil-Media-Token':state.token}, cache:'no-store'});
    const data = await response.json().catch(()=>({}));
    if (!response.ok) throw new Error(data.error || `Could not read source-add progress (${response.status}).`);
    showSourceMutationResults(mergeSourceMutationResults(initialResults, data.results));
    applySourceList(data.sources);
    const button = $('add-booru-submit');
    const total = Number(data.total || 0), completed = Number(data.completed || 0);
    if (button) button.textContent = data.done ? (Number(data.added || 0) ? `Added ${data.added}` : 'Finished') : `Adding… ${completed}/${total}`;
    if (data.done) {
      const failures = (data.results || []).filter(item => item.status === 'failed').length;
      setSourceError(failures ? `${failures} source${failures === 1 ? '' : 's'} could not be added.` : '');
      sourceMutationBusy = false;
      button.disabled = false;
      button.textContent = Number(data.added || 0) ? 'Validate & add again' : 'Validate & add';
      stopSourceAddPolling();
      return;
    }
    sourceAddPollTimer = setTimeout(() => void pollSourceAddJob(initialResults), 500);
  } catch (err) {
    showSourceMutationResults([...initialResults, {status:'failed', url:'Source manager', message:err.message || 'Could not read add progress.'}]);
    sourceMutationBusy = false;
    const button = $('add-booru-submit');
    if (button) { button.disabled = false; button.textContent = 'Validate & add'; }
    stopSourceAddPolling();
  }
}

async function submitAddBooru() {
  if (sourceMutationBusy) return;
  stopSourceAddPolling();
  const input = $('add-booru-input').value.trim();
  if (!input) { showSourceMutationResults([{status:'failed', url:'Booru', message:'Enter at least one HTTPS booru URL.'}]); return; }
  const parsed = parseBooruInput(input);
  if (!parsed.valid.length) { showSourceMutationResults(parsed.results); return; }
  sourceMutationBusy = true;
  const button = $('add-booru-submit');
  button.disabled = true; button.textContent = `Starting… ${parsed.valid.length}`;
  showSourceMutationResults([...parsed.results, ...parsed.valid.map(url => ({status:'queued', url, message:'Queued for validation…'}))]);
  try {
    await ensureBootstrapToken();
    const response = await fetch(api('/api/sources/add'), {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json','X-Veil-Media-Token':state.token}, body:JSON.stringify({urls:parsed.valid}), cache:'no-store'});
    const data = await response.json().catch(()=>({}));
    if (!response.ok) throw new Error(data.error || `Could not start booru validation (${response.status}).`);
    showSourceMutationResults(mergeSourceMutationResults(parsed.results, data.results));
    applySourceList(data.sources);
    sourceAddJobId = data.job_id || null;
    if (!sourceAddJobId) throw new Error('Server did not return a source-add job.');
    void pollSourceAddJob(parsed.results);
  } catch (err) {
    showSourceMutationResults([...parsed.results, {status:'failed', url:'Source manager', message:err.message || 'Could not start source validation.'}]);
    button.disabled = false; button.textContent = 'Validate & add';
    sourceMutationBusy = false;
  }
}

function resetRemoveSourceHold() {
  if (removeSourceHoldRaf) cancelAnimationFrame(removeSourceHoldRaf);
  removeSourceHoldRaf = 0; removeSourceHoldStart = 0; removeSourcePointerId = null;
  const p = $('remove-source-progress'); if (p) p.style.width = '0%'; $('remove-source-hold')?.classList.remove('armed');
}
function closeRemoveSourceDialog() { resetRemoveSourceHold(); sourceToRemove = null; $('remove-source-dialog').hidden = true; }
function openRemoveSourceDialog(item) {
  if (!item || item.id === 'local') return setSourceError('This source cannot be removed.');
  sourceToRemove = {id:item.id, alias:item.alias || item.name || item.id};
  $('remove-source-name').textContent = sourceToRemove.alias;
  $('remove-source-dialog').hidden = false; resetRemoveSourceHold();
  $('remove-source-hold').textContent = 'Hold to remove · 5s';
}
function beginRemoveSourceHold(event) {
  resetRemoveSourceHold(); const btn=$('remove-source-hold'); if (!btn || !sourceToRemove) return;
  removeSourcePointerId = event?.pointerId ?? null; removeSourceStartX = event?.clientX ?? 0; removeSourceStartY = event?.clientY ?? 0; removeSourceHoldStart = performance.now(); btn.classList.add('armed'); btn.textContent = 'Keep holding · 5s';
  try { if (removeSourcePointerId !== null) btn.setPointerCapture?.(removeSourcePointerId); } catch {}
  const tick=()=>{
    if(!removeSourceHoldStart)return;
    const elapsed = performance.now() - removeSourceHoldStart;
    const pct=Math.min(100,(elapsed/5000)*100);
    const remaining = Math.max(0, Math.ceil((5000-elapsed)/1000));
    const p=$('remove-source-progress'); if(p)p.style.width=`${pct}%`;
    if (btn) btn.textContent = pct >= 100 ? 'Removing…' : `Keep holding · ${remaining}s`;
    if(pct>=100){ void confirmRemoveSource(); return; }
    removeSourceHoldRaf=requestAnimationFrame(tick);
  };
  removeSourceHoldRaf=requestAnimationFrame(tick);
}
function cancelRemoveSourceHold(){ const btn=$('remove-source-hold'); resetRemoveSourceHold(); if(btn) btn.textContent='Hold to remove · 5s'; }
async function confirmRemoveSource() {
  const target = sourceToRemove; resetRemoveSourceHold();
  if (!target || sourceMutationBusy) return;
  sourceMutationBusy = true; $('remove-source-hold').disabled = true;
  try {
    await ensureBootstrapToken();
    const response = await fetch(api('/api/sources/remove'), {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json','X-Veil-Media-Token':state.token}, body:JSON.stringify({id:target.id}), cache:'no-store'});
    const data = await response.json().catch(()=>({}));
    if (!response.ok || !data.ok) throw new Error(data.error || `Could not remove source (${response.status}).`);
    REMOTE_SOURCES.clear(); for (const def of Array.isArray(data.sources)?data.sources:[]) if (def?.id && def.enabled !== false) REMOTE_SOURCES.set(def.id, def);
    closeRemoveSourceDialog(); renderSourceOptions(sourceEntry.value); setSourceError(`Removed ${target.alias}.`);
  } catch(err) { setSourceError(err.message || 'Could not remove source.'); $('remove-source-hold').disabled=false; }
  finally { sourceMutationBusy=false; }
}

function showLanding() {
  teardownViewerMedia();
  stopSlideshow();
  closePanels();
  stopLocalIndexPolling();
  state.savedMode = false;
  state.savedReturn = null;
  state.savedMasterItems = [];
  state.source = null;
  state.items = [];
  state.index = -1;
  state.generation = 0;
  state.loading = false;
  state.localIndexing = false;
  state.localHasMore = false;
  state.exhausted = false;
  state.error = null;
  state.searchTags = [];
  state.lastOnlineTags = [];
  state.avoidTags = [];
  state.localQuery = '';
  tagsInput.value = '';
  avoidInput.value = '';
  renderSearchChips();
  document.body.classList.add('landing-mode');
  landing.hidden = false;
  $('topbar').hidden = true;
  viewer.hidden = true;
  setSourceError('');
  sourceEntry.focus({ preventScroll: true });
  setMobileUIVisible(true);
}
function enterSourceView(sourceId) {
  document.body.classList.remove('landing-mode');
  landing.hidden = true;
  $('topbar').hidden = false;
  viewer.hidden = false;
  sourceSwitch.hidden = false;
  sourceSwitch.textContent = 'Veil';
  sourceSwitch.title = 'Explore other sources';
  sourceSwitch.setAttribute('aria-label', 'Explore other sources');
}
function loadSourcePreferences(sourceId) {
  loadPersistentAvoid(sourceId);
  loadPersistentSlideshow(sourceId);
  loadPersistentBlur(sourceId);
  renderSearchChips();
  updateChrome();
}
async function selectSource(value) {
  const sourceId = resolveSourceToken(value);
  if (!sourceId) {
    setSourceError('Unknown source. Choose a supported source.');
    renderSourceOptions(sourceEntry.value);
    return false;
  }
  setSourceError('');
  if (sourceId === 'local') {
    if (!LOCAL_SOURCE.enabled) {
      setSourceError('Local Files is not configured. Set local_path and local_password in sources.json (or migrate the legacy files).');
      sourceEntry.focus({ preventScroll: true });
      return false;
    }
    try {
      await ensureBootstrapToken();
      const unlocked = await authenticateLocal();
      if (!unlocked) return false;
      state.source = 'local';
      enterSourceView('local');
      loadSourcePreferences('local');
      const data = await startLocalRequest();
      state.generation = data.generation;
      state.items = decorateLocalItems(data.items);
      state.index = state.items.length ? 0 : -1;
      state.loading = !!data.loading;
      state.localIndexing = !!data.indexing;
      state.localHasMore = !!data.local_has_more;
      state.externalBusy = !!data.external_busy;
      state.exhausted = !!data.exhausted;
      state.error = data.error || null;
      state.estimatedTotal = data.estimated_total ?? null;
      recordRecentSearch('local', '');
      if (state.loading) startLocalIndexPolling(); else stopLocalIndexPolling();
      setMessage(state.items.length ? '' : (state.error || 'No local media found.'), state.items.length ? '' : 'error');
      await renderCurrent();
      updateChrome();
      return true;
    } catch (err) {
      state.source = null;
      setSourceError(err.message || 'Could not enter Local mode.');
      showLanding();
      return false;
    }
  }
  state.source = sourceId;
  enterSourceView(sourceId);
  loadSourcePreferences(sourceId);
  try {
    await startSearch('', { remember: false });
    return true;
  } catch (err) {
    showLanding();
    sourceEntry.value = sourceId;
    setSourceError(err.message || 'Could not open source.');
    return false;
  }
}
function loadPersistentAvoid(sourceId = state.source) {
  if (!sourceId) { avoidInput.value = ''; return; }
  const value = storageRead(sourceStorageKey('avoid', sourceId), null);
  state.avoidTags = Array.isArray(value) ? normTags(value.join(',')) : normTags(String(value || ''));
  avoidInput.value = '';
  renderAvoidChips();
}
function persistAvoid() {
  if (!state.source) return;
  storageWrite(sourceStorageKey('avoid', state.source), currentAvoidTags(false));
  renderAvoidChips();
}
function clampBlurLevel(value) {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, Math.min(25, Math.round(number))) : GLOBAL_SETTINGS_DEFAULTS.blur;
}
function normalizeGlobalSettings(raw) {
  const out = { ...GLOBAL_SETTINGS_DEFAULTS };
  if (!raw || typeof raw !== 'object') return out;
  const volume = Number(raw.volume);
  if (Number.isFinite(volume)) out.volume = Math.max(0, Math.min(1, volume));
  if (raw.blur !== undefined) out.blur = clampBlurLevel(raw.blur);
  return out;
}
function findLegacyBlurLevel() {
  const candidates = [];
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (typeof key === 'string' && key.startsWith(`${STORAGE_PREFIX}.blurLevel.`)) candidates.push(key);
    }
  } catch {}
  for (const key of [...new Set(candidates)]) {
    const value = storageRead(key, null);
    if (value !== null && Number.isFinite(Number(value))) return clampBlurLevel(value);
  }
  return GLOBAL_SETTINGS_DEFAULTS.blur;
}
function findLegacyVolume() {
  const candidates = [GLOBAL_KEYS.volume];
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (typeof key === 'string' && key.startsWith(`${STORAGE_PREFIX}.volume.`)) candidates.push(key);
    }
  } catch {}
  for (const key of [...new Set(candidates)]) {
    const stored = storageRead(key, null);
    const value = Number(stored);
    if (stored !== null && Number.isFinite(value)) return Math.max(0, Math.min(1, value));
  }
  return GLOBAL_SETTINGS_DEFAULTS.volume;
}
function migrateGlobalSettings() {
  let current = null;
  try { current = storageRead(GLOBAL_SETTINGS_KEY, null); } catch {}
  const source = current && typeof current === 'object' ? current : {};
  const next = { ...GLOBAL_SETTINGS_DEFAULTS };
  const volume = Number(source.volume);
  if (Number.isFinite(volume)) next.volume = Math.max(0, Math.min(1, volume));
  else {
    next.volume = findLegacyVolume();
  }
  if (source.blur !== undefined) next.blur = clampBlurLevel(source.blur);
  else next.blur = findLegacyBlurLevel();
  storageWrite(GLOBAL_SETTINGS_KEY, next);
  return next;
}
const GLOBAL_SETTINGS = migrateGlobalSettings();
state.blurLevel = GLOBAL_SETTINGS.blur;
function loadPersistentBlur(sourceId = state.source) {
  state.blurMode = !!sourceId && storageRead(sourceStorageKey('blurMode', sourceId), false) === true;
  state.blurLevel = clampBlurLevel(GLOBAL_SETTINGS.blur);
  updateBlurOverlay();
}
function persistGlobalSettings(patch) {
  const current = normalizeGlobalSettings(storageRead(GLOBAL_SETTINGS_KEY, GLOBAL_SETTINGS_DEFAULTS));
  const next = normalizeGlobalSettings({ ...current, ...patch });
  storageWrite(GLOBAL_SETTINGS_KEY, next);
  return next;
}
function persistBlur() {
  state.blurLevel = clampBlurLevel(state.blurLevel);
  persistGlobalSettings({ blur: state.blurLevel });
}
function updateBlurOverlay() {
  document.body.classList.toggle('blur-mode', state.blurMode);
  blurOverlay?.classList.toggle('active', state.blurMode);
  if (blurOverlay) {
    blurOverlay.setAttribute('aria-hidden', String(!state.blurMode));
    blurOverlay.style.setProperty('--blur-level', `${state.blurLevel}px`);
  }
  const button = $('blur-mode');
  if (button) updateToggleVisual(button, state.blurMode);
}
function toggleBlur() {
  state.blurMode = !state.blurMode;
  // Mode is source-scoped for backwards compatibility; blur intensity is global.
  if (state.source) storageWrite(sourceStorageKey('blurMode', state.source), state.blurMode);
  persistBlur();
  updateBlurOverlay();
  setStatus(state.blurMode ? 'Blur mode' : 'Blur off', 'done');
}
function openBlurDialog() {
  if (state.savedMode) return;
  if (!state.blurMode) { state.blurMode = true; if (state.source) storageWrite(sourceStorageKey('blurMode', state.source), true); updateBlurOverlay(); }
  $('blur-level').value = String(state.blurLevel);
  $('blur-level-value').textContent = `${state.blurLevel}px`;
  $('blur-dialog').hidden = false;
  setUIVisible();
}
function closeBlurDialog() { $('blur-dialog').hidden = true; }
function applyBlurSettings() {
  state.blurLevel = clampBlurLevel($('blur-level').value);
  persistBlur(); updateBlurOverlay(); closeBlurDialog(); setStatus(`Blur ${state.blurLevel}px`, 'done');
}
function bindBlurButton(button) {
  let timer = null; let fired = false;
  const clear = () => { clearTimeout(timer); timer = null; };
  button.addEventListener('click', event => { if (fired) { fired = false; event.preventDefault(); return; } toggleBlur(); });
  button.addEventListener('contextmenu', event => { event.preventDefault(); event.stopPropagation(); clear(); openBlurDialog(); });
  button.addEventListener('pointerdown', event => {
    if (event.pointerType !== 'touch') return;
    clear(); fired = false;
    timer = setTimeout(() => { fired = true; timer = null; openBlurDialog(); }, 650);
  });
  ['pointerup','pointercancel','pointerleave','pointermove'].forEach(name => button.addEventListener(name, event => { if (name === 'pointermove' && event.pointerType !== 'touch') return; clear(); }));
}
function loadPersistentSlideshow(sourceId = state.source) {
  const prefs = storageRead(sourceStorageKey('slideshow', sourceId), null);
  const min = sourceId === 'local' ? 0.5 : 3;
  state.slideshow = false;
  state.slideshowIntervalMs = 5000;
  if (prefs && typeof prefs === 'object') {
    const seconds = Number(prefs.intervalMs) / 1000;
    if (Number.isFinite(seconds)) state.slideshowIntervalMs = Math.max(min, Math.min(30, seconds)) * 1000;
    state.slideshow = prefs.active === true;
  }
}
function persistSlideshow() {
  if (!state.source) return;
  storageWrite(sourceStorageKey('slideshow', state.source), { intervalMs: state.slideshowIntervalMs, active: state.slideshow });
}
let globalVideoVolume = GLOBAL_SETTINGS.volume;
function persistVolume(value) {
  globalVideoVolume = Math.max(0, Math.min(1, Number(value) || 0));
  persistGlobalSettings({ volume: globalVideoVolume });
  for (const v of videos) { v.volume = globalVideoVolume; v.muted = globalVideoVolume === 0; }
}

class ToastManager {
  constructor(root) {
    this.root = root;
    this.items = new Map();
    this.seq = 0;
    this.removalTimers = new Set();
  }
  show(message, { type = '', persistent = false, ttl = 1800, key = null } = {}) {
    const text = String(message || '').trim();
    if (!this.root || !text) return null;
    const id = key ? `key:${key}` : `toast:${++this.seq}`;
    if (key && this.items.has(id)) {
      const existing = this.items.get(id);
      clearTimeout(existing.timer);
      existing.node.className = `toast ${type}`.trim();
      existing.node.firstElementChild.textContent = text;
      existing.timer = persistent ? null : setTimeout(() => this.dismiss(id), ttl);
      return id;
    }
    const node = document.createElement('div');
    node.className = `toast ${type}`.trim();
    node.setAttribute('role', type === 'error' ? 'alert' : 'status');
    const textNode = document.createElement('span');
    textNode.textContent = text;
    node.appendChild(textNode);
    this.root.appendChild(node);
    requestAnimationFrame(() => node.classList.add('visible'));
    const timer = persistent ? null : setTimeout(() => this.dismiss(id), Math.max(250, ttl));
    this.items.set(id, { node, timer });
    return id;
  }
  dismiss(id) {
    const entry = this.items.get(id);
    if (!entry) return;
    clearTimeout(entry.timer);
    entry.node.classList.remove('visible');
    const removalTimer = setTimeout(() => { entry.node.remove(); this.removalTimers.delete(removalTimer); }, 180);
    this.removalTimers.add(removalTimer);
    this.items.delete(id);
  }
  dismissKey(key) { this.dismiss(`key:${key}`); }
  clear() { for (const id of [...this.items.keys()]) this.dismiss(id); }
  dispose() { this.clear(); for (const timer of this.removalTimers) clearTimeout(timer); this.removalTimers.clear(); this.root?.replaceChildren(); }
}
const toast = new ToastManager($('toast-root'));
let searchToastId = null;
function showSearchLoadingToast() {
  searchToastId = toast.show('Searching / indexing items…', { type: 'busy', persistent: true, key: 'search-loading' });
  return searchToastId;
}
function dismissSearchLoadingToast() {
  if (searchToastId) toast.dismiss(searchToastId);
  toast.dismissKey('search-loading');
  searchToastId = null;
}

class DownloadStatusToastManager {
  constructor(root) {
    this.root = root;
    this.node = null;
    this.textNode = null;
    this.iconNode = null;
    this.removalTimer = null;
  }
  show(message, { type = 'busy', spinner = type === 'busy' } = {}) {
    if (!this.root) return;
    if (!this.node) {
      const node = document.createElement('div');
      node.className = 'download-toast';
      node.setAttribute('role', 'status');
      const icon = document.createElement('span');
      icon.className = 'download-toast-icon';
      const text = document.createElement('span');
      text.className = 'download-toast-text';
      node.append(icon, text);
      this.root.appendChild(node);
      this.node = node; this.textNode = text; this.iconNode = icon;
      requestAnimationFrame(() => node.classList.add('visible'));
    }
    this.node.className = `download-toast ${type} visible`.trim();
    this.textNode.textContent = String(message || '');
    this.iconNode.className = `download-toast-icon${spinner ? ' spinner' : ''}`;
  }
  dismiss() {
    if (!this.node) return;
    const node = this.node;
    node.classList.remove('visible');
    this.node = null; this.textNode = null; this.iconNode = null;
    this.removalTimer = setTimeout(() => { node.remove(); this.removalTimer = null; }, 180);
  }
  clear() { this.dismiss(); }
  dispose() { if (this.removalTimer) clearTimeout(this.removalTimer); this.removalTimer = null; this.node?.remove(); this.node = null; this.textNode = null; this.iconNode = null; }
}
const downloadToast = new DownloadStatusToastManager($('download-toast-root'));

function setStatus(text, type = '', ttl = 2400, notify = true) {
  const value = String(text || '').trim();
  if (state.statusTimer) clearTimeout(state.statusTimer);
  state.statusText = value;
  state.statusType = type || '';
  state.statusUntil = ttl === 0 ? Infinity : (value ? Date.now() + ttl : 0);
  if (notify) {
    if (value && value !== 'Online' && value !== 'Local' && type !== 'busy') {
      toast.show(value, { type, persistent: ttl === 0, ttl: ttl > 0 ? ttl : 0 });
    }
  }
  if (value && ttl > 0) state.statusTimer = setTimeout(() => { state.statusText = ''; state.statusType = ''; state.statusUntil = 0; updateChrome(); }, ttl + 25);
  updateChrome();
}

function setMessage(text, type = '') { const el = $('message'); el.textContent = text || ''; el.className = `message${type ? ` ${type}` : ''}`; el.hidden = !text; }
function openPanel(panel) {
  for (const id of ['tag-panel', 'search-panel']) { const p = $(id); if (p !== panel) { p.classList.remove('open'); p.setAttribute('aria-hidden', 'true'); } }
  panel.classList.add('open'); panel.setAttribute('aria-hidden', 'false');
  document.body.classList.toggle('panel-open', isMobileTouchUI());
  const backdrop = $('mobile-panel-backdrop');
  if (backdrop) backdrop.hidden = !isMobileTouchUI();
  setUIVisible();
}
function closePanels() {
  for (const id of ['tag-panel', 'search-panel']) { const p = $(id); p.classList.remove('open'); p.setAttribute('aria-hidden', 'true'); }
  document.body.classList.remove('panel-open');
  const backdrop = $('mobile-panel-backdrop');
  if (backdrop) backdrop.hidden = true;
}
function savedList(source = state.source) {
  if (!source) return [];
  const value = storageRead(sourceStorageKey('saved', source), null);
  return Array.isArray(value) ? value : [];
}
function recentSearches(source = state.source) {
  if (!source) return [];
  const value = storageRead(sourceStorageKey('recent', source), null);
  return Array.isArray(value) ? value.filter(x => x && typeof x.query === 'string').slice(0, 3) : [];
}
function recordRecentSearch(source, query) {
  if (!source) return;
  const normalized = String(query || '').trim();
  if (source === 'local' && !normalized) return;
  const next = [{ query: normalized, savedAt: Date.now() }, ...recentSearches(source)]
    .filter((x, i, a) => i === a.findIndex(y => y.query === x.query)).slice(0, 3);
  storageWrite(sourceStorageKey('recent', source), next);
}
function pinnedSearches(source = state.source) {
  if (!source || source === 'local') return [];
  const value = storageRead(sourceStorageKey('pinned', source), null);
  return Array.isArray(value) ? value : [];
}
function isSaved(item) {
  const source = item?.source || state.source;
  if (!source) return false;
  const data = savedList(source);
  if (source === 'local') return !!item?.relative && data.some(x => x.relative === item.relative);
  return !!item?.url && data.some(x => x.url === item.url || (Array.isArray(x.url_candidates) && x.url_candidates.includes(item.url)));
}

function disposeMediaCacheEntry(entry) {
  if (!entry) return;
  try { entry.el?.pause?.(); } catch {}
  try { entry.el?.removeAttribute?.('src'); } catch {}
  if (entry.revokeUrl) {
    try { URL.revokeObjectURL(entry.revokeUrl); } catch {}
    entry.revokeUrl = '';
  }
}

function cachePut(url, entry) {
  const old = mediaCache.get(url);
  if (old && old !== entry) disposeMediaCacheEntry(old);
  mediaCache.set(url, entry);
  const i = cacheOrder.indexOf(url); if (i >= 0) cacheOrder.splice(i, 1);
  cacheOrder.push(url);
  while (cacheOrder.length > MAX_CACHE) {
    const expiredIndex = cacheOrder.findIndex(key => {
      const item = mediaCache.get(key);
      return key !== activeMediaCacheKey && !item?.inUse;
    });
    if (expiredIndex < 0) break;
    const [expired] = cacheOrder.splice(expiredIndex, 1);
    const item = mediaCache.get(expired);
    mediaCache.delete(expired);
    disposeMediaCacheEntry(item);
  }
}

function markActiveMediaCache(url) {
  if (activeMediaCacheKey && activeMediaCacheKey !== url) {
    const previous = mediaCache.get(activeMediaCacheKey);
    if (previous) previous.inUse = false;
  }
  activeMediaCacheKey = url || '';
  if (url) {
    const currentEntry = mediaCache.get(url);
    if (currentEntry) currentEntry.inUse = true;
  }
}

const SAVED_MEDIA_CACHE_NAME = 'veil-saved-media-v2';
const SAVED_MEDIA_DB_NAME = 'veil-storage-v2';
const SAVED_MEDIA_DB_VERSION = 1;
const SAVED_MEDIA_STORE = 'saved_media';
const SAVED_MEDIA_MAX_BYTES = 256 * 1024 * 1024;
const SAVED_MEDIA_MAX_ENTRIES = 64;
const SAVED_MEDIA_MAX_ITEM_BYTES = 48 * 1024 * 1024;
let savedMediaDbPromise = null;
let savedMediaCacheWrites = new Map();
let savedMediaPersistenceRequested = false;

function requestPersistentSavedMediaStorage() {
  if (savedMediaPersistenceRequested) return;
  savedMediaPersistenceRequested = true;
  if (navigator.storage?.persist) void navigator.storage.persist().catch(() => {});
}


function savedMediaKey(item) {
  return `${String(item?.source || state.source || '')}\0${String(item?.url || '')}`;
}
function savedMediaProxyUrl(item) {
  if (!item?.url || !state.token || !item.source || item.source === 'local') return '';
  return api(`/api/media?source=${encodeURIComponent(item.source)}&url=${encodeURIComponent(item.url)}`);
}
function canUseCacheStorage() {
  return window.isSecureContext === true && 'caches' in window;
}
function openSavedMediaDb() {
  if (!('indexedDB' in window)) return Promise.resolve(null);
  if (savedMediaDbPromise) return savedMediaDbPromise;
  savedMediaDbPromise = new Promise(resolve => {
    let request;
    try { request = indexedDB.open(SAVED_MEDIA_DB_NAME, SAVED_MEDIA_DB_VERSION); } catch { resolve(null); return; }
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(SAVED_MEDIA_STORE)) {
        const store = db.createObjectStore(SAVED_MEDIA_STORE, { keyPath: 'key' });
        store.createIndex('lastAccessAt', 'lastAccessAt', { unique: false });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => resolve(null);
    request.onblocked = () => resolve(null);
  });
  return savedMediaDbPromise;
}
function idbRequest(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error || new Error('IndexedDB request failed.'));
  });
}
async function idbGetSaved(key) {
  const db = await openSavedMediaDb(); if (!db) return null;
  try { const tx=db.transaction(SAVED_MEDIA_STORE,'readonly'); return await idbRequest(tx.objectStore(SAVED_MEDIA_STORE).get(key)); } catch { return null; }
}
async function idbPutSaved(record) {
  const db = await openSavedMediaDb(); if (!db) return false;
  try {
    const tx=db.transaction(SAVED_MEDIA_STORE,'readwrite');
    tx.objectStore(SAVED_MEDIA_STORE).put(record);
    await new Promise((resolve,reject)=>{ tx.oncomplete=resolve; tx.onerror=()=>reject(tx.error||new Error('IndexedDB write failed.')); tx.onabort=()=>reject(tx.error||new Error('IndexedDB write aborted.')); });
    return true;
  } catch { return false; }
}
async function idbDeleteSaved(key) {
  const db=await openSavedMediaDb(); if(!db) return;
  try { const tx=db.transaction(SAVED_MEDIA_STORE,'readwrite'); tx.objectStore(SAVED_MEDIA_STORE).delete(key); await new Promise(resolve=>{tx.oncomplete=resolve;tx.onerror=resolve;tx.onabort=resolve;}); } catch {}
}
async function idbListSaved() {
  const db=await openSavedMediaDb(); if(!db) return [];
  try { const tx=db.transaction(SAVED_MEDIA_STORE,'readonly'); return await idbRequest(tx.objectStore(SAVED_MEDIA_STORE).getAll()); } catch { return []; }
}
async function deleteSavedMediaRecord(record) {
  if (!record?.key) return;
  if (canUseCacheStorage()) {
    try { const cache=await caches.open(SAVED_MEDIA_CACHE_NAME); const key=record.cacheUrl || savedMediaProxyUrl(record); if(key) await cache.delete(key); } catch {}
  }
  await idbDeleteSaved(record.key);
}
async function clearSavedMediaForSource(source) {
  const target = String(source || '').toLowerCase();
  if (!target) return;
  const records = (await idbListSaved()).filter(record => String(record?.source || '').toLowerCase() === target);
  for (const record of records) await deleteSavedMediaRecord(record);
}
async function pruneSavedMediaStorage() {
  const records=await idbListSaved(); if(!records.length) return;
  let total=records.reduce((sum,x)=>sum+Number(x.size||0),0);
  const victims=records.slice().sort((a,b)=>Number(a.lastAccessAt||0)-Number(b.lastAccessAt||0));
  while(victims.length>SAVED_MEDIA_MAX_ENTRIES || total>SAVED_MEDIA_MAX_BYTES){
    const victim=victims.shift(); if(!victim) break;
    total-=Number(victim.size||0); await deleteSavedMediaRecord(victim);
  }
}
async function getSavedMediaResponse(item) {
  const key=savedMediaKey(item); if(!key || !item?.url) return null;
  const record=await idbGetSaved(key); if(!record) return null;
  const now=Date.now();
  if(record.storage==='cache' && canUseCacheStorage()) {
    try {
      const cache=await caches.open(SAVED_MEDIA_CACHE_NAME);
      const response=await cache.match(record.cacheUrl || savedMediaProxyUrl(item));
      if(response){ void idbPutSaved({...record,lastAccessAt:now}); return response; }
      void idbDeleteSaved(key);
    } catch {}
  }
  if(record.storage==='idb' && record.blob) {
    void idbPutSaved({...record,lastAccessAt:now});
    return new Response(record.blob,{headers:{'Content-Type':record.mime||'application/octet-stream','Content-Length':String(record.size||record.blob.size||0)}});
  }
  return null;
}
async function cacheSavedMedia(item) {
  if(!item?.url || item.source==='local' || !isSaved(item)) return;
  const mime=String(item.mime||inferMimeFromUrl(item.url)||''); if(!mime.startsWith('image/')) return;
  const knownSize=Number(item.file_size); if(Number.isFinite(knownSize)&&knownSize>SAVED_MEDIA_MAX_ITEM_BYTES) return;
  const key=savedMediaKey(item); if(!key) return;
  if(savedMediaCacheWrites.has(key)) return savedMediaCacheWrites.get(key);
  const promise=(async()=>{
    try {
      const existing=await idbGetSaved(key); if(existing) return;
      requestPersistentSavedMediaStorage();
      const loaded = mediaCache.get(item.url);
      let response = null;
      if (loaded?.kind === 'image' && loaded.ready && loaded.el?.src?.startsWith('blob:')) {
        try {
          const blobResponse = await fetch(loaded.el.src, { cache: 'no-store' });
          if (blobResponse.ok) response = blobResponse;
        } catch {}
      }
      const endpoint=savedMediaProxyUrl(item); if(!endpoint && !response) return;
      if (!response) {
        response=await fetch(endpoint,{headers:{'X-Veil-Media-Token':state.token},credentials:'same-origin',cache:'no-store'});
        if(!response.ok) return;
      }
      const length=Number(response.headers.get('Content-Length')||knownSize||0); if(length>SAVED_MEDIA_MAX_ITEM_BYTES) return;
      const now=Date.now();
      if(canUseCacheStorage()) {
        const cache=await caches.open(SAVED_MEDIA_CACHE_NAME);
        const cacheUrl=endpoint || `${location.origin}/__veil_saved__/${encodeURIComponent(key)}`;
        await cache.put(cacheUrl,response.clone());
        await idbPutSaved({key,storage:'cache',cacheUrl,size:length,mime,createdAt:now,lastAccessAt:now,source:item.source,url:item.url});
      } else {
        const blob=await response.blob();
        if(!blob.size||blob.size>SAVED_MEDIA_MAX_ITEM_BYTES) return;
        await idbPutSaved({key,storage:'idb',blob,size:blob.size,mime:blob.type||mime,createdAt:now,lastAccessAt:now,source:item.source,url:item.url});
      }
      void pruneSavedMediaStorage();
    } catch {}
  })();
  savedMediaCacheWrites.set(key,promise);
  try { await promise; } finally { if(savedMediaCacheWrites.get(key)===promise) savedMediaCacheWrites.delete(key); }
}

function mediaCandidates(item) {
  const values = [item?.url, ...(Array.isArray(item?.url_candidates) ? item.url_candidates : [])];
  return [...new Set(values.filter(url => typeof url === 'string' && url))];
}
function inferMimeFromUrl(url) {
  try {
    const ext = new URL(url, window.location.href).pathname.split('.').pop().toLowerCase();
    return ({ png:'image/png', jpg:'image/jpeg', jpeg:'image/jpeg', webp:'image/webp', gif:'image/gif', avif:'image/avif', webm:'video/webm', mp4:'video/mp4', m4v:'video/mp4', mov:'video/quicktime' })[ext] || '';
  } catch { return ''; }
}
function isBrowserVideoTypeSupported(mime, url) {
  const type = String(mime || inferMimeFromUrl(url) || '').toLowerCase();
  if (!type.startsWith('video/')) return true;
  try {
    const probe = document.createElement('video');
    return probe.canPlayType(type) !== '';
  } catch { return true; }
}
async function warm(item, explicitUrl = item?.url) {
  if (!explicitUrl) throw new Error('Missing media URL.');
  const kind = ((item?.mime && !item.mime.startsWith('image/') ? item.mime : '') || inferMimeFromUrl(explicitUrl)).startsWith('video/') ? 'video' : 'image';
  if (kind !== 'video') return { kind: 'image', ready: true, el: null, promise: null, url: explicitUrl };
  const cached = mediaCache.get(explicitUrl);
  if (cached?.ready) { cachePut(explicitUrl, cached); return cached; }
  if (cached?.promise) return cached.promise;
  const entry = { kind: 'video', ready: false, el: null, promise: null, url: explicitUrl };
  const promise = (async () => {
    const v = document.createElement('video');
    v.preload = 'metadata'; v.volume = globalVideoVolume; v.muted = globalVideoVolume === 0; v.playsInline = true; v.src = explicitUrl;
    entry.el = v;
    await new Promise((resolve, reject) => {
      v.addEventListener('loadedmetadata', resolve, { once: true });
      v.addEventListener('error', () => reject(new Error('Media could not be loaded.')), { once: true });
    });
    entry.ready = true; entry.promise = null; return entry;
  })();
  entry.promise = promise;
  cachePut(explicitUrl, entry);
  return promise;
}
async function ensureMediaReady(item) {
  let lastError = null;
  for (const url of mediaCandidates(item)) {
    const inferred = inferMimeFromUrl(url);
    const itemMime = String(item?.mime || '');
    const kind = inferred.startsWith('video/') ? 'video' : (itemMime.startsWith('video/') ? 'video' : 'image');
    try {
      if (kind === 'image') {
        const entry = await ensureImageReady(url);
        item.url = url;
        item.mime = inferMimeFromUrl(url) || itemMime || 'image/*';
        return { kind: 'image', ...entry, url };
      }
      if (!isBrowserVideoTypeSupported(inferred || itemMime, url)) {
        throw new Error(`Browser cannot play this video format (${item.mime || inferred || 'unknown format'}).`);
      }
      if (item?.source === 'local') {
        item.url = url;
        item.mime = inferMimeFromUrl(url) || itemMime || 'video/*';
        return { kind: 'video', el: null, ready: true, promise: null, url };
      }
      const entry = await warm(item, url);
      item.url = url;
      item.mime = inferMimeFromUrl(url) || itemMime || 'video/*';
      return { kind: 'video', ...entry, url };
    } catch (err) { lastError = err; }
  }
  throw lastError || new Error('Media could not be loaded.');
}

function pruneImagePrefetch(keepUrls) {
  for (const [url, pending] of [...imagePrefetchRequests]) {
    if (keepUrls.has(url)) continue;
    imagePrefetchRequests.delete(url);
    try { pending.image.src = ''; } catch {}
    const entry = mediaCache.get(url);
    if (entry?.kind === 'image' && !entry.inUse) {
      mediaCache.delete(url);
      disposeMediaCacheEntry(entry);
      const idx = cacheOrder.indexOf(url);
      if (idx >= 0) cacheOrder.splice(idx, 1);
    }
  }
}

function prefetchImage(url) {
  if (!url) return Promise.resolve(null);
  const cached = mediaCache.get(url);
  if (cached?.kind === 'image' && cached.ready && cached.el?.complete && cached.el.naturalWidth > 0) {
    cachePut(url, cached);
    return Promise.resolve(cached);
  }
  const pending = imagePrefetchRequests.get(url);
  if (pending) return pending.promise;
  const image = new Image();
  image.decoding = 'async';
  image.fetchPriority = 'low';
  const entry = { kind: 'image', ready: false, inUse: false, el: image, promise: null, revokeUrl: '' };
  const promise = new Promise((resolve, reject) => {
    const cleanup = () => { image.removeEventListener('load', done); image.removeEventListener('error', fail); };
    const done = async () => {
      cleanup();
      entry.ready = true; entry.promise = null;
      imagePrefetchRequests.delete(url);
      try { await image.decode?.(); } catch {}
      cachePut(url, entry);
      resolve(entry);
    };
    const fail = () => {
      cleanup(); imagePrefetchRequests.delete(url);
      if (mediaCache.get(url) === entry) mediaCache.delete(url);
      disposeMediaCacheEntry(entry);
      reject(new Error('Image could not be loaded.'));
    };
    image.addEventListener('load', done, { once: true });
    image.addEventListener('error', fail, { once: true });
    image.src = url;
  });
  entry.promise = promise;
  imagePrefetchRequests.set(url, { image, promise });
  mediaCache.set(url, entry);
  return promise;
}

function cancelScheduledPrefetch() {
  if (!scheduledPrefetch) return;
  const pending = scheduledPrefetch;
  scheduledPrefetch = null;
  if (pending.kind === 'idle' && 'cancelIdleCallback' in window) window.cancelIdleCallback(pending.id);
  else clearTimeout(pending.id);
}

function shouldPrefetchItem(item) {
  if (!item?.url) return false;
  const mime = item.mime || inferMimeFromUrl(item.url);
  if (mime.startsWith('video/')) return false;
  if (navigator.connection?.saveData) return false;
  const size = Number(item.file_size);
  if (Number.isFinite(size) && size > 8 * 1024 * 1024) return false;
  const width = Number(item.width), height = Number(item.height);
  if (Number.isFinite(width) && Number.isFinite(height) && width * height > 20_000_000) return false;
  return true;
}

function scheduleImagePrefetch() {
  cancelScheduledPrefetch();
  if (!state.source || state.source === 'local' || state.savedMode || state.index < 0 || !state.items.length) return;
  const wantedItems = state.items.slice(state.index + 1, state.index + 1 + IMAGE_PREFETCH_COUNT).filter(shouldPrefetchItem);
  if (!wantedItems.length) { pruneImagePrefetch(new Set()); return; }
  const wanted = wantedItems.map(item => item.url);
  const keep = new Set(wanted);
  pruneImagePrefetch(keep);
  const capturedIndex = state.index;
  const capturedGeneration = state.generation;
  const run = () => {
    scheduledPrefetch = null;
    if (state.index !== capturedIndex || state.generation !== capturedGeneration) return;
    for (const item of wantedItems) void ensureImageReady(item).catch(() => {});
  };
  if ('requestIdleCallback' in window) {
    const id = window.requestIdleCallback(run, { timeout: IMAGE_PREFETCH_DELAY_MS });
    scheduledPrefetch = { kind: 'idle', id };
  } else {
    const id = setTimeout(run, IMAGE_PREFETCH_DELAY_MS);
    scheduledPrefetch = { kind: 'timeout', id };
  }
}

async function fetchProxyImage(url) {
  if (!state.token || !state.source || state.source === 'local') return null;
  const endpoint = api(`/api/media?source=${encodeURIComponent(state.source)}&url=${encodeURIComponent(url)}`);
  const response = await fetch(endpoint, { headers: { 'X-Veil-Media-Token': state.token }, credentials: 'same-origin', cache: 'no-store' });
  if (!response.ok) throw new Error(`Media proxy failed (${response.status}).`);
  const blob = await response.blob();
  if (!blob.size) throw new Error('Media proxy returned an empty object.');
  return URL.createObjectURL(blob);
}

function loadImageSource(sourceUrl, cacheKey = sourceUrl, revokeUrl = '') {
  const image = new Image();
  image.decoding = 'async';
  image.fetchPriority = 'low';
  const entry = { kind: 'image', ready: false, inUse: false, el: image, promise: null, revokeUrl };
  const promise = new Promise((resolve, reject) => {
    const cleanup = () => { image.removeEventListener('load', done); image.removeEventListener('error', fail); };
    const done = async () => {
      cleanup(); entry.ready = true; entry.promise = null;
      try { await image.decode?.(); } catch {}
      cachePut(cacheKey, entry); resolve(entry);
    };
    const fail = () => { cleanup(); if (mediaCache.get(cacheKey) === entry) mediaCache.delete(cacheKey); disposeMediaCacheEntry(entry); reject(new Error('Image could not be loaded.')); };
    image.addEventListener('load', done, { once: true });
    image.addEventListener('error', fail, { once: true });
    image.src = sourceUrl;
  });
  entry.promise = promise;
  mediaCache.set(cacheKey, entry);
  return promise;
}

async function ensureImageReady(itemOrUrl) {
  const item = typeof itemOrUrl === 'string' ? null : itemOrUrl;
  const url = typeof itemOrUrl === 'string' ? itemOrUrl : item?.url;
  if (!url) throw new Error('Missing media URL.');
  if (item && item.source !== 'local' && isSaved(item)) {
    try {
      const response = await getSavedMediaResponse(item);
      if (response) {
        const blob = await response.blob();
        const blobUrl = URL.createObjectURL(blob);
        return await loadImageSource(blobUrl, url, blobUrl);
      }
    } catch {}
  }
  const cached = mediaCache.get(url);
  if (cached?.kind === 'image' && cached.ready && cached.el?.complete && cached.el.naturalWidth > 0) {
    cachePut(url, cached); return cached;
  }
  const pending = imageReadyRequests.get(url);
  if (pending) return pending;
  const promise = (async () => {
    try {
      const entry = await prefetchImage(url);
      return entry;
    } catch (directError) {
      const blobUrl = await fetchProxyImage(url);
      try {
        return await loadImageSource(blobUrl, url, blobUrl);
      } catch (proxyError) {
        throw new Error(`${directError.message || 'Image could not be loaded.'} Proxy fallback failed: ${proxyError.message || proxyError}`);
      }
    }
  })();
  imageReadyRequests.set(url, promise);
  try { return await promise; }
  finally { if (imageReadyRequests.get(url) === promise) imageReadyRequests.delete(url); }
}

function sortedTags(tags, searchSet = new Set()) {
  return [...new Set(Array.isArray(tags) ? tags : [])].sort((a, b) => {
    const aa = /\(artist\)/i.test(a), bb = /\(artist\)/i.test(b);
    if (aa !== bb) return aa ? -1 : 1;
    const as = !aa && searchSet.has(a), bs = !bb && searchSet.has(b);
    if (as !== bs) return as ? -1 : 1;
    return a.localeCompare(b);
  });
}

function renderTags() {
  const list = $('tag-list'); list.replaceChildren();
  const item = current();
  if (state.source === 'local' || item?.source === 'local') {
    $('tag-count').textContent = '';
    const empty = document.createElement('div'); empty.className = 'empty-panel'; empty.textContent = 'Tags unavailable in local mode.';
    list.appendChild(empty);
    return;
  }
  const avoid = new Set(currentAvoidTags(true));
  const search = new Set(searchTags());
  const tags = sortedTags(item?.tags || [], search);
  $('tag-count').textContent = tags.length ? ` ${tags.length}` : '';
  for (const tag of tags) {
    const row = document.createElement('div'); row.className = 'tag-row';
    const label = document.createElement('div');
    label.className = `tag-label${/\(artist\)/i.test(tag) ? ' artist' : ''}${avoid.has(tag) ? ' avoid' : ''}${search.has(tag) ? ' search' : ''}`;
    label.textContent = tag; row.appendChild(label);
    const minus = document.createElement('button');
    minus.type = 'button'; minus.className = `tag-action minus${avoid.has(tag) ? ' active' : ''}`;
    minus.textContent = '−'; minus.title = avoid.has(tag) ? 'Remove from Avoid' : 'Add to Avoid';
    minus.addEventListener('click', async event => {
      event.preventDefault(); event.stopPropagation();
      const wasAdding = !avoid.has(tag); const set = new Set(currentAvoidTags(false));
      wasAdding ? set.add(tag) : set.delete(tag); state.avoidTags = [...set]; avoidInput.value = '';
      renderAvoidChips(); persistAvoid();
      renderTags(); setUIVisible();
      if (wasAdding && state.index > 0) state.index -= 1;
      updateChrome();
      await sendAvoid(true);
      if (wasAdding) await showCurrent();
    });
    row.appendChild(minus);
    const plus = document.createElement('button');
    plus.type = 'button'; plus.className = `tag-action plus${search.has(tag) ? ' active' : ''}`;
    plus.textContent = '+'; plus.title = search.has(tag) ? 'Remove from Search input' : 'Add to Search input';
    plus.addEventListener('click', event => {
      event.preventDefault(); event.stopPropagation();
      if (searchTags().includes(tag)) removeSearchTag(tag); else addSearchTag(tag);
      renderTags(); updateChrome(); setUIVisible(); tagsInput.focus();
    });
    row.appendChild(plus); list.appendChild(row);
  }
}

function pinnedSearchSaved() {
  const tags = searchString();
  return !!tags && pinnedSearches().some(x => (x.tags || []).join(',') === tags);
}
function renderPinnedSearches() {
  const list = $('pinned-search-list'); list.replaceChildren(); const source = state.source; const data = pinnedSearches(source);
  const recent = recentSearches(source).filter(entry => !data.some(item => (item.tags || []).join(',') === String(entry.query || '')));
  $('pinned-search-count').textContent = data.length ? ` ${data.length}` : '';
  if (recent.length) {
    const title = document.createElement('div'); title.className = 'search-section-title'; title.textContent = 'Recent searches'; list.appendChild(title);
    for (const entry of recent) {
      const row = document.createElement('div'); row.className = 'recent-search';
      const open = document.createElement('button'); open.type = 'button'; open.className = 'saved-search-main recent-search-main'; open.textContent = entry.query || 'All posts';
      open.addEventListener('click', () => { closePanels(); setSearchTags(entry.query ? entry.query.split(',') : []); void startSearch(entry.query || ''); });
      const pin = document.createElement('button'); pin.type = 'button'; pin.className = 'recent-search-pin'; pin.title = 'Pin this search'; pin.setAttribute('aria-label', 'Pin this search'); pin.innerHTML = '<svg class="lucide" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>';
      pin.addEventListener('click', event => {
        event.stopPropagation();
        const query = String(entry.query || '');
        const next = pinnedSearches(source).filter(item => (item.tags || []).join(',') !== query);
        next.push({ tags: query ? normTags(query) : [], savedAt: Date.now() });
        storageWrite(sourceStorageKey('pinned', source), next.slice(-50));
        const filtered = recentSearches(source).filter(item => String(item.query || '') !== query);
        storageWrite(sourceStorageKey('recent', source), filtered);
        renderPinnedSearches(); updateChrome();
        setStatus('Search pinned', 'done');
      });
      row.append(open, pin); list.appendChild(row);
    }
  }
  const pinnedTitle = document.createElement('div'); pinnedTitle.className = 'search-section-title'; pinnedTitle.textContent = 'Pinned searches'; list.appendChild(pinnedTitle);
  if (!data.length) { const e = document.createElement('div'); e.className = 'empty-panel'; e.textContent = 'No pinned searches yet.'; list.appendChild(e); return; }
  for (const entry of [...data].reverse()) {
    const row = document.createElement('div'); row.className = 'saved-search';
    const open = document.createElement('button'); open.type = 'button'; open.className = 'saved-search-main'; open.textContent = entry.tags.join(' · ');
    open.addEventListener('click', () => { closePanels(); setSearchTags(entry.tags); startSearch(searchString()); });
    const del = document.createElement('button'); del.type = 'button'; del.className = 'saved-search-delete'; del.textContent = '×'; del.title = 'Remove pinned search';
    del.addEventListener('click', () => { storageWrite(sourceStorageKey('pinned', state.source), pinnedSearches(state.source).filter(x => (x.tags || []).join(',') !== entry.tags.join(','))); renderPinnedSearches(); updateChrome(); });
    row.append(open, del); list.appendChild(row);
  }
}
function saveOrTogglePinnedSearch() {
  const tags = searchTags(); if (!tags.length || state.source === 'local') return;
  const existing = pinnedSearchSaved();
  const next = pinnedSearches(state.source).filter(x => (x.tags || []).join(',') !== tags.join(','));
  if (!existing) next.push({ tags: [...tags], savedAt: Date.now() });
  storageWrite(sourceStorageKey('pinned', state.source), next.slice(-50)); renderPinnedSearches(); updateChrome();
  setStatus(existing ? 'Search removed' : 'Search saved', 'done'); setUIVisible();
}
function toggleSaved(forceRemove = false) {
  const item = current(); if (!item?.url) return;
  const source = item.source || state.source;
  if (!source) return;
  const data = savedList(source);
  const match = source === 'local' ? data.findIndex(x => x.relative === item.relative) : data.findIndex(x => x.url === item.url);
  const savedNow = match < 0;
  if (!savedNow && state.savedMode && !forceRemove) { beginSaveHold(); return; }
  if (!savedNow) data.splice(match, 1);
  else if (source === 'local') data.push({ relative: item.relative, name: item.name, mime: item.mime, search_query: state.localQuery || '', savedAt: Date.now() });
  else data.push({ ...item, search_tags: [...state.searchTags], search_query: searchString(), savedAt: Date.now() });
  storageWrite(sourceStorageKey('saved', source), data.slice(-1000));
  state.suppressSearchToastUntil = Date.now() + 2600;
  dismissSearchLoadingToast();
  updateChrome();
  setStatus(savedNow ? 'Saved media' : 'Removed from saved', 'done');
  savedNow ? showSaveHeart() : showBreakHeart();
  if (savedNow && source !== 'local') void cacheSavedMedia({ ...item });
  if (!savedNow && source !== 'local') void deleteSavedMediaRecord({ key: savedMediaKey(item), cacheUrl: savedMediaProxyUrl(item), source, url: item.url });
  if (state.savedMode && !savedNow) { state.items.splice(state.index, 1); state.index = Math.min(state.index, state.items.length - 1); void renderCurrent(); }
}
function beginSaveHold() {
  clearTimeout(state.saveHoldTimer);
  state.saveHoldActive = true;
  $('favorite').classList.add('hold-active');
  state.saveHoldTimer = setTimeout(() => {
    if (!state.saveHoldActive || !state.savedMode) return;
    state.saveHoldActive = false;
    $('favorite').classList.remove('hold-active');
    toggleSaved(true);
  }, 800);
}
function cancelSaveHold() {
  const wasActive = state.saveHoldActive;
  state.saveHoldActive = false;
  clearTimeout(state.saveHoldTimer); state.saveHoldTimer = null;
  $('favorite')?.classList.remove('hold-active');
  if (wasActive && state.savedMode && isSaved(current())) setStatus('Click and hold to remove', 'done', 1500);
}
function handleSaveAction() {
  if (state.savedMode && isSaved(current())) { beginSaveHold(); return; }
  toggleSaved();
}

function animateFavoriteButton(kind) {
  const button = $('favorite');
  if (!button) return;
  button.classList.remove('favorite-animate-like', 'favorite-animate-unlike');
  void button.offsetWidth;
  button.classList.add(kind === 'like' ? 'favorite-animate-like' : 'favorite-animate-unlike');
  trackUiTimeout(() => button.classList.remove('favorite-animate-like', 'favorite-animate-unlike'), 760);
}
function spawnFavoriteParticles(kind) {
  const button = $('favorite');
  if (!button) return;
  const cx = window.innerWidth / 2;
  const cy = window.innerHeight / 2;
  const count = kind === 'like' ? 8 : 6;
  for (let i = 0; i < count; i++) {
    const node = document.createElement('span');
    const angle = (-Math.PI / 2) + (i / count) * Math.PI * 2;
    const distance = (kind === 'like' ? 24 : 20) + ((i * 11) % 18);
    node.className = `favorite-particle${kind === 'unlike' ? ' unlike' : ''}`;
    node.style.left = `${cx - 3}px`;
    node.style.top = `${cy - 3}px`;
    node.style.setProperty('--dx', `${Math.cos(angle) * distance}px`);
    node.style.setProperty('--dy', `${Math.sin(angle) * distance}px`);
    node.style.setProperty('--rot', `${(i % 2 ? 1 : -1) * (35 + i * 9)}deg`);
    document.body.appendChild(node);
    trackUiTimeout(() => node.remove(), 760);
  }
}
function favoriteAnimationOrigin() {
  return { x: window.innerWidth / 2, y: window.innerHeight / 2 };
}
function positionFavoriteEffect(node) {
  const { x, y } = favoriteAnimationOrigin();
  node.style.setProperty('--fx', `${x}px`);
  node.style.setProperty('--fy', `${y}px`);
}
function showSaveHeart() {
  animateFavoriteButton('like');
  spawnFavoriteParticles('like');
  const heart = document.createElement('div');
  heart.className = 'save-heart-pop';
  heart.textContent = '♥';
  heart.setAttribute('aria-hidden', 'true');
  positionFavoriteEffect(heart);
  document.body.appendChild(heart);
  requestAnimationFrame(() => heart.classList.add('show'));
  trackUiTimeout(() => heart.classList.add('fade'), 420);
  trackUiTimeout(() => heart.remove(), 820);
}
function showBreakHeart() {
  animateFavoriteButton('unlike');
  spawnFavoriteParticles('unlike');
  const heart = document.createElement('div');
  heart.className = 'save-heart-break';
  heart.setAttribute('aria-hidden', 'true');
  positionFavoriteEffect(heart);
  const left = document.createElement('span');
  const right = document.createElement('span');
  left.className = 'heart-half heart-half-left';
  right.className = 'heart-half heart-half-right';
  left.textContent = '♥'; right.textContent = '♥';
  heart.append(left, right);
  document.body.appendChild(heart);
  requestAnimationFrame(() => heart.classList.add('show'));
  trackUiTimeout(() => heart.remove(), 760);
}
async function resolveLocalSaved(records) {
  if (!state.token || !records.length) return [];
  const response = await fetch(api('/api/local/resolve-saved'), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token }, body: JSON.stringify({ paths: records.map(x => x.relative).filter(Boolean) }), cache: 'no-store' });
  if (!response.ok) throw new Error('Could not load saved local media.');
  const data = await response.json(); return decorateLocalItems(data.items);
}
async function enterSaved() {
  if (state.savedMode) return;
  teardownViewerMedia();
  stopSlideshow();
  const source = state.source;
  const records = savedList(source);
  state.savedReturn = {
    source: state.source,
    items: state.items.slice(),
    index: state.index,
    generation: state.generation,
    loading: state.loading,
    exhausted: state.exhausted,
    error: state.error,
    estimatedTotal: state.estimatedTotal,
    lastOnlineTags: state.lastOnlineTags.slice(),
    searchTags: state.searchTags.slice(),
    localQuery: state.localQuery || ''
  };
  state.savedMode = true;
  state.loading = false;
  state.error = null;
  state.zoom = 1;
  state.panX = 0;
  state.panY = 0;
  state.searchTags = [];
  renderSearchChips();
  closePanels();
  if (source === 'local') {
    try {
      state.items = (await resolveLocalSaved(records)).reverse();
    } catch (err) {
      if (String(err.message).includes('Could not load saved local media')) {
        try { if (await authenticateLocal()) state.items = (await resolveLocalSaved(records)).reverse(); else state.items = []; } catch { state.items = []; }
      } else { state.items = []; state.error = err.message; }
    }
  } else {
    state.items = [...records].reverse();
  }
  state.savedMasterItems = state.items.slice();
  state.index = state.items.length ? 0 : -1;
  state.exhausted = true;
  await renderCurrent();
  updateChrome();
  setUIVisible();
}

function leaveSaved() {
  if (!state.savedMode) return;
  teardownViewerMedia();
  stopSlideshow();
  const restore = state.savedReturn;
  state.savedMode = false;
  state.savedReturn = null;
  state.savedMasterItems = [];
  if (!restore) {
    updateChrome();
    return;
  }
  state.source = restore.source;
  state.items = restore.items;
  state.index = Math.max(-1, Math.min(restore.index, state.items.length - 1));
  state.generation = restore.generation;
  state.loading = restore.loading;
  state.exhausted = restore.exhausted;
  state.error = restore.error;
  state.estimatedTotal = restore.estimatedTotal;
  state.lastOnlineTags = restore.lastOnlineTags;
  state.searchTags = restore.searchTags;
  state.localQuery = restore.localQuery;
  renderSearchChips();
  tagsInput.value = '';
  closePanels();
  void renderCurrent();
  updateChrome();
  setUIVisible();
}

function applySavedOnlineFilter() {
  if (!state.savedMode || state.source === 'local' || !state.source) return;
  const query = new Set(searchTags());
  const avoid = new Set(currentAvoidTags(true));
  const base = Array.isArray(state.savedMasterItems) ? state.savedMasterItems : [];
  state.items = base.filter(item => {
    const tags = new Set(Array.isArray(item.tags) ? item.tags : []);
    for (const required of query) if (!tags.has(required)) return false;
    for (const blocked of avoid) if (tags.has(blocked)) return false;
    return true;
  });
  state.index = state.items.length ? 0 : -1;
  state.exhausted = true;
  state.loading = false;
  state.error = state.items.length ? null : 'No saved media matches these tags.';
  closePanels();
  void renderCurrent();
  updateChrome();
}

function updateChrome() {
  const item = current(), saved = isSaved(item), local = state.source === 'local';
  setFaviconBusy(!!(state.loading || state.searchBusy || state.externalBusy));
  document.body.classList.toggle('no-media', !item);
  document.body.classList.toggle('blur-mode', state.blurMode);
  blurOverlay?.classList.toggle('active', state.blurMode);
  if (blurOverlay) blurOverlay.setAttribute('aria-hidden', String(!state.blurMode));
  $('blur-mode').setAttribute('aria-pressed', String(state.blurMode));
  const indexing = !!state.loading && !state.searchBusy;
  $('status-spinner').hidden = !state.externalBusy;
  $('favorite').disabled = !item; updateToggleVisual($('favorite'), saved);
  $('favorite').querySelector('.favorite-icon').textContent = saved ? '♥' : '♡';
  $('favorite').querySelector('.favorite-label').textContent = saved ? 'Saved' : 'Save';
  $('favorite').title = saved ? 'Remove from saved' : 'Save current media';
  $('save-pinned-search').classList.toggle('active', !local && !state.savedMode && pinnedSearchSaved());
  $('favorites-mode').classList.toggle('active', state.savedMode); $('favorites-mode').setAttribute('aria-pressed', String(state.savedMode));
  const bundle = $('saved-bundle-download'); if (bundle) bundle.hidden = !state.savedMode;
  $('favorites-mode').textContent = state.savedMode ? '♥' : '♡';
  $('favorites-mode').title = local ? 'Saved local media' : 'Saved online media';
  const savedOnline = state.savedMode && !local;
  $('avoid-tags').disabled = local; $('view-tags').hidden = local;
  $('save-pinned-search').hidden = local || state.savedMode; $('pinned-searches').hidden = local || state.savedMode;
  $('avoid-wrap').hidden = local || state.savedMode; sourceSwitch.hidden = false;
  $('saved-bundle-download').hidden = !state.savedMode;
  $('saved-delete-all').hidden = !(state.savedMode && savedList(state.source).length);
  $('saved-transfer').hidden = !state.savedMode;
  if (savedEmptyState) savedEmptyState.hidden = !(state.savedMode && !state.items.length);
  $('random-mode').disabled = !state.items.length; $('random-mode').textContent = 'Random';
  $('slideshow').disabled = !item; updateToggleVisual($('slideshow'), state.slideshow);
  document.body.classList.toggle('local-mode', local);
  $('search-main').classList.toggle('local-mode', local);
  sourceSwitch.textContent = 'Veil';
  tagsInput.placeholder = local ? 'Search local filenames…' : 'Search tags…';
  tagChips.hidden = local; avoidChips.hidden = local; avoidInput.hidden = local;
  $('counter').textContent = counterText();
  if (local) {
    const localName = item?.relative || item?.name || '';
    $('local-filename').textContent = localName;
    $('local-filename').hidden = !localName;
  } else {
    $('local-filename').hidden = true;
    $('local-filename').textContent = '';
  }
  syncToastOffset();
  $('progress-bar').style.width = state.items.length && state.index >= 0 ? `${((state.index + 1) / state.items.length) * 100}%` : '0%';
  $('zoom-level').textContent = `${Math.round(state.zoom * 100)}%`;
  if (!state.statusText || Date.now() >= state.statusUntil) {
    $('status-text').textContent = local ? 'Local' : sourceName(state.source);
    $('status-dot').className = `status-dot ${local ? 'local' : 'online'}`;
  } else {
    $('status-text').textContent = state.statusText;
    $('status-dot').className = `status-dot ${local ? 'local' : 'online'}${state.statusType ? ` ${state.statusType}` : ''}`;
  }
}

function resetZoom() { state.zoom = 1; state.panX = 0; state.panY = 0; applyZoom(); }
function setZoom(value) {
  state.zoom = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, value)); if (state.zoom <= 1) { state.panX = 0; state.panY = 0; } applyZoom(); if (!isMobileTouchUI()) setUIVisible();
  setStatus(`Zoom ${Math.round(state.zoom * 100)}%`, 'done');
}
function applyZoom() {
  for (const el of [...frames, ...videos]) el.style.transform = `translate3d(${state.panX}px, ${state.panY}px, 0) scale(${state.zoom})`; stage.classList.toggle('pan-zoom', state.zoom > 1); stage.classList.toggle('dragging', state.drag); document.body.classList.toggle('zoomed', state.zoom > 1); stage.setAttribute('aria-label', state.zoom > 1 ? 'Zoomed media viewer' : 'Image viewer');
  $('zoom-reset').classList.toggle('active', Math.abs(state.zoom - 1) > 0.001);
  updateChrome();
}
function mobileViewportSize() {
  const rect = stage?.getBoundingClientRect?.();
  if (rect?.width > 0 && rect?.height > 0) return { width: rect.width, height: rect.height };
  const vv = window.visualViewport;
  return {
    width: Number.isFinite(vv?.width) && vv.width > 0 ? vv.width : window.innerWidth,
    height: Number.isFinite(vv?.height) && vv.height > 0 ? vv.height : window.innerHeight
  };
}
function fitElement(el, naturalW, naturalH) {
  if (!naturalW || !naturalH) return;
  const mobile = isMobileTouchUI();
  if (mobile) {
    const { width, height } = mobileViewportSize();
    // The media element itself fills the touch canvas. object-fit:contain then
    // preserves the source aspect ratio without making the clickable surface
    // shrink to the natural media rectangle.
    el.style.width = `${Math.max(1, Math.round(width))}px`;
    el.style.height = `${Math.max(1, Math.round(height))}px`;
    el.style.maxWidth = 'none';
    el.style.maxHeight = 'none';
    el.style.objectFit = 'contain';
    state.fit.set(el, { naturalW, naturalH });
    return;
  }
  const maxW = Math.max(120, window.innerWidth * FIT_FRACTION_X);
  const maxH = Math.max(120, window.innerHeight * FIT_FRACTION_Y);
  const scale = Math.min(maxW / naturalW, maxH / naturalH, MAX_UPSCALE);
  const width = Math.max(1, Math.round(naturalW * scale));
  const height = Math.max(1, Math.round(naturalH * scale));
  el.style.width = `${width}px`;
  el.style.height = `${height}px`;
  el.style.maxWidth = 'none';
  el.style.maxHeight = 'none';
  state.fit.set(el, { naturalW, naturalH });
}
function refitActive() {
  for (const el of [...frames, ...videos]) { const fit = state.fit.get(el); if (fit) fitElement(el, fit.naturalW, fit.naturalH); }
  document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
}

function activeVideo() { return state.activeVideo >= 0 ? videos[state.activeVideo] : null; }
function formatTime(value) {
  if (!Number.isFinite(value) || value < 0) return '0:00';
  const total = Math.floor(value); const m = Math.floor(total / 60); const sec = String(total % 60).padStart(2, '0');
  return `${m}:${sec}`;
}
function updateVideoHud() {
  const v = activeVideo();
  document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
  if (!v || !v.classList.contains('active')) {
    videoHud.hidden = true;
    if (videoTapToggle) videoTapToggle.hidden = true;
    if (videoFullscreen) videoFullscreen.hidden = true;
    return;
  }
  videoHud.hidden = false;
  videoPlay.textContent = v.paused ? '▶' : '❚❚';
  videoPlay.setAttribute('aria-label', v.paused ? 'Play video' : 'Pause video');
  if (videoTapToggle) {
    videoTapToggle.hidden = !v.paused;
    videoTapToggle.setAttribute('aria-label', v.paused ? 'Play video' : 'Pause video');
    videoTapToggle.querySelector('span')?.replaceChildren(document.createTextNode(v.paused ? '▶' : '❚❚'));
  }
  videoMute.textContent = v.muted ? '🔇' : '🔊';
  videoMute.setAttribute('aria-label', v.muted ? 'Unmute video' : 'Mute video');
  videoMute.classList.toggle('active', v.muted);
  updateToggleVisual(videoLoop, !!v.loop);
  videoLoop.querySelector('.loop-dot')?.classList.toggle('active', !!v.loop);
  videoLoop.setAttribute('aria-label', v.loop ? 'Loop on' : 'Loop off');
  videoVolume.value = String(v.muted ? 0 : v.volume);
  videoCurrent.textContent = formatTime(v.currentTime); videoDuration.textContent = formatTime(v.duration);
  videoSeek.value = v.duration > 0 ? String(Math.round((v.currentTime / v.duration) * 1000)) : '0';
  if (videoFullscreen) {
    videoFullscreen.hidden = false;
    const fs = isViewerFullscreen() || isVideoNativeFullscreen();
    videoFullscreen.setAttribute('aria-label', fs ? 'Exit fullscreen' : 'Enter fullscreen');
    videoFullscreen.title = fs ? 'Exit fullscreen' : 'Fullscreen';
    videoFullscreen.classList.toggle('active', fs);
  }
}
async function toggleMobileVideoFullscreen() {
  if (!isMobileTouchUI()) return false;
  const v = activeVideo();
  if (!v) return false;

  // iOS WebKit exposes a video-native fullscreen mode. Exit that mode through
  // the video element itself before considering the standards API.
  if (isVideoNativeFullscreen()) {
    try { v.webkitExitFullscreen?.(); } catch {}
    try { screen.orientation?.unlock?.(); } catch {}
    syncMobileFullscreenState();
    return true;
  }

  const fs = getFullscreenElement();
  if (fs) {
    try {
      if (document.exitFullscreen) await document.exitFullscreen();
      else if (document.webkitExitFullscreen) document.webkitExitFullscreen();
      else throw new Error('fullscreen-exit-unavailable');
      try { screen.orientation?.unlock?.(); } catch {}
    } catch (err) {
      setStatus('Could not exit browser fullscreen.', 'error', 2600);
    }
    syncMobileFullscreenState();
    return true;
  }

  const requestStandardFullscreen = async target => {
    if (!target) return false;
    if (typeof target.requestFullscreen === 'function') {
      try {
        await target.requestFullscreen({ navigationUI: 'hide' });
      } catch (firstError) {
        try { await target.requestFullscreen(); } catch { return false; }
      }
      return true;
    }
    if (typeof target.webkitRequestFullscreen === 'function') {
      try { target.webkitRequestFullscreen(); return true; } catch {}
    }
    return false;
  };

  // Fullscreen must originate from this user gesture. Prefer the viewer so the
  // custom controls remain available. Some mobile engines are happier with the
  // document root, so use that as a second standards-API path before falling
  // back to WebKit's video-native fullscreen.
  try {
    if (document.fullscreenEnabled === false) throw new Error('fullscreen-unavailable');
    let entered = await requestStandardFullscreen(viewer);
    if (!entered) entered = await requestStandardFullscreen(document.documentElement);
    if (!entered) throw new Error('fullscreen-request-failed');

    // Give the browser a frame to promote the fullscreen element before locking
    // orientation; this is more reliable on Android than issuing both requests
    // back-to-back.
    if (!mobileViewportLandscape()) {
      try { await screen.orientation?.lock?.('landscape'); } catch {}
    }
    syncMobileFullscreenState();
    if (getFullscreenElement() || isVideoNativeFullscreen()) {
      document.body.classList.add('mobile-fullscreen');
      viewer.classList.add('mobile-fullscreen');
      setMobileUIVisible(false, { schedule: false });
      refitActive();
      return true;
    }
    throw new Error('fullscreen-not-entered');
  } catch (err) {
    // iOS fallback for browsers without Element.requestFullscreen().
    try {
      if (v.webkitEnterFullscreen) {
        v.webkitEnterFullscreen();
        syncMobileFullscreenState();
        return true;
      }
    } catch {}
    // Keep the application itself immersive even when the browser denies its
    // native fullscreen API. The error is surfaced rather than silently ignored.
    document.body.classList.add('mobile-fullscreen');
    viewer.classList.add('mobile-fullscreen');
    setMobileUIVisible(false, { schedule: false });
    refitActive();
    setStatus('Browser fullscreen is unavailable here; immersive view enabled.', 'error', 3200);
    return false;
  }
}
function toggleVideoPlayback() { const v = activeVideo(); if (!v) return; if (v.paused) void v.play().catch(() => {}); else v.pause(); updateVideoHud(); setUIVisible(); }
function toggleVideoMute() { const v = activeVideo(); if (!v) return; v.muted = !v.muted; if (!v.muted && v.volume === 0) v.volume = 0.6; updateVideoHud(); setUIVisible(); }
function setVideoVolume(value) { const volume = Math.max(0, Math.min(1, Number(value) || 0)); persistVolume(volume); const v = activeVideo(); if (!v) return; v.volume = volume; v.muted = volume === 0; updateVideoHud(); setUIVisible(); }
function toggleVideoLoop() { const v = activeVideo(); if (!v) return; v.loop = !v.loop; updateVideoHud(); setUIVisible(); }
function seekVideo(value) { const v = activeVideo(); if (!v || !Number.isFinite(v.duration) || v.duration <= 0) return; const ratio = Math.max(0, Math.min(1, Number(value) / 1000)); v.currentTime = ratio * v.duration; updateVideoHud(); setUIVisible(); }

function teardownVideoElement(video) {
  if (!video) return;
  try { video.pause(); } catch {}
  try { video.removeAttribute('src'); } catch {}
  try { video.load(); } catch {}
  video.classList.remove('active');
}
function teardownViewerMedia() {
  if (state.mediaLoadTimer) { clearTimeout(state.mediaLoadTimer); state.mediaLoadTimer = null; }
  for (const video of videos) teardownVideoElement(video);
  state.activeVideo = -1;
  if (activeMediaCacheKey) {
    const entry = mediaCache.get(activeMediaCacheKey);
    if (entry) entry.inUse = false;
  }
  activeMediaCacheKey = '';
  cancelScheduledPrefetch();
}

async function renderProgressiveImage(item, img, renderSeq) {
  const highResPromise = ensureImageReady(item);
  const thumbnailUrl = typeof item?.thumb_url === 'string' && item.thumb_url ? item.thumb_url : '';
  let thumbnailShown = false;
  let settled = false;
  let revealTimer = null;
  const showThumbnail = () => {
    if (settled || thumbnailShown || !thumbnailUrl) return;
    if (renderSeq !== state.renderSeq || current() !== item) return;
    thumbnailShown = true;
    img.src = thumbnailUrl;
    img.alt = (item.tags || []).join(' ');
    img.classList.add('progressive-thumbnail');
  };
  if (thumbnailUrl) {
    revealTimer = setTimeout(() => { progressiveLoadTimers.delete(revealTimer); showThumbnail(); }, 300);
    progressiveLoadTimers.add(revealTimer);
  }
  try {
    const cached = await highResPromise;
    settled = true;
    if (revealTimer) { clearTimeout(revealTimer); progressiveLoadTimers.delete(revealTimer); revealTimer = null; }
    if (renderSeq !== state.renderSeq || current() !== item || !cached?.el) return false;
    img.classList.remove('progressive-thumbnail');
    img.src = cached.el.src;
    img.alt = (item.tags || []).join(' ');
    fitElement(img, cached.el.naturalWidth, cached.el.naturalHeight);
    return true;
  } catch (error) {
    settled = true;
    if (revealTimer) { clearTimeout(revealTimer); progressiveLoadTimers.delete(revealTimer); revealTimer = null; }
    if (!thumbnailShown || !thumbnailUrl) throw error;
    if (renderSeq !== state.renderSeq || current() !== item) return false;
    fitElement(img, img.naturalWidth || item.width, img.naturalHeight || item.height);
    return true;
  } finally {
    if (revealTimer) { clearTimeout(revealTimer); progressiveLoadTimers.delete(revealTimer); revealTimer = null; }
  }
}

async function renderCurrent() {
  const item = current();
  if (!item) {
    const savedEmpty = state.savedMode && !state.items.length;
    setMessage(savedEmpty ? '' : (state.error || (!state.loading ? 'No images found.' : '')));
    teardownViewerMedia();
    frames.forEach(frame => { frame.classList.remove('active'); frame.removeAttribute('src'); });
    stage.classList.toggle('saved-empty', savedEmpty);
    if (savedEmptyState) savedEmptyState.hidden = !savedEmpty;
    updateChrome();
    return;
  }
  stage.classList.remove('saved-empty');
  if (savedEmptyState) savedEmptyState.hidden = true;
  const renderSeq = ++state.renderSeq;
  const requestedItem = item;
  const renderClass = 'viewer-switching';
  teardownViewerMedia();
  stage.classList.add(renderClass, 'media-loading');
  stage.setAttribute('aria-busy', 'true');
  $('media-loading-spinner').setAttribute('aria-hidden', 'false');
  setMessage('');
  try {
    const entry = await ensureMediaReady(requestedItem);
    if (current() !== requestedItem || renderSeq !== state.renderSeq) return;
    const requestedUrl = entry.url;
    if (entry.kind === 'video') {
      const slot = state.activeVideo === 1 ? 0 : 1;
      const v = videos[slot];
      v.pause();
      v.removeAttribute('src');
      v.src = requestedUrl;
      v.volume = globalVideoVolume;
      v.muted = globalVideoVolume === 0;
      v.load();
      await new Promise((resolve, reject) => {
        const finishTimer = () => { if (state.mediaLoadTimer === timer) state.mediaLoadTimer = null; clearTimeout(timer); };
        const timer = setTimeout(() => { cleanup(); reject(new Error('Video is taking too long to start.')); }, 20000);
        state.mediaLoadTimer = timer;
        const ok = () => { cleanup(); resolve(); };
        const fail = () => { cleanup(); reject(new Error('Video could not be loaded.')); };
        const cleanup = () => { finishTimer(); v.removeEventListener('loadeddata', ok); v.removeEventListener('error', fail); };
        v.addEventListener('loadeddata', ok, { once: true });
        v.addEventListener('error', fail, { once: true });
      });
      if (current() !== requestedItem || renderSeq !== state.renderSeq) return;
      fitElement(v, v.videoWidth, v.videoHeight);
      videos.forEach(x => x.classList.remove('active'));
      frames.forEach(x => { x.classList.remove('active'); x.style.transform = 'translate3d(0,0,0) scale(1)'; });
      v.classList.add('active');
      stage.classList.add('video-active');
      videoHud.hidden = false;
      state.activeVideo = slot;
      markActiveMediaCache(requestedUrl);
      try { v.currentTime = 0; await v.play(); } catch {}
      updateVideoHud();
    } else {
      const slot = state.activeFrame ^ 1;
      const img = frames[slot];
      const rendered = await renderProgressiveImage(requestedItem, img, renderSeq);
      if (!rendered || current() !== requestedItem || renderSeq !== state.renderSeq) return;
      img.style.transform = 'translate3d(0,0,0) scale(1)';
      frames.forEach(x => { if (x !== img) x.classList.remove('active'); });
      videos.forEach(x => { teardownVideoElement(x); x.style.transform = 'translate3d(0,0,0) scale(1)'; });
      stage.classList.remove('video-active', 'pan-zoom', 'dragging');
      videoHud.hidden = true;
      state.zoom = 1; state.panX = 0; state.panY = 0;
      document.body.classList.remove('zoomed');
      $('zoom-reset').classList.remove('active'); $('zoom-level').textContent = '100%';
      img.classList.add('active');
      state.activeFrame = slot;
      state.activeVideo = -1;
      markActiveMediaCache(requestedUrl);
    }
    if (current() !== requestedItem || renderSeq !== state.renderSeq) return;
    updateChrome();
    renderTags();
    if (state.slideshow) scheduleSlideshowTick();
    scheduleImagePrefetch();
    scheduleEdgeRefresh();
  } catch (err) {
    if (current() === requestedItem && renderSeq === state.renderSeq) {
      setMessage(err.message || 'Media failed to load.', 'error');
      setStatus(err.message || 'Media failed to load.', 'error');
    }
  } finally {
    if (renderSeq === state.renderSeq) {
      stage.classList.remove(renderClass, 'media-loading');
      stage.removeAttribute('aria-busy');
      $('media-loading-spinner').setAttribute('aria-hidden', 'true');
    }
  }
}
async function showCurrent() { await renderCurrent(); updateChrome(); }

let localAuthPromise = null;
async function localSessionActive() {
  await ensureBootstrapToken();
  const response = await fetch(api('/api/local/status'), { credentials: 'same-origin', headers: { 'X-Veil-Media-Token': state.token }, cache: 'no-store' });
  if (response.ok) { const data = await response.json().catch(() => ({})); return !!data.authenticated; }
  if (response.status === 404) return false;
  if (response.status === 401 || response.status === 403) return false;
  throw new Error(`Local status failed (${response.status}).`);
}
async function authenticateLocal() {
  if (await localSessionActive()) return true;
  if (localAuthPromise) return localAuthPromise;
  localAuthPromise = new Promise(resolve => {
    const backdrop = $('password-dialog');
    const form = $('password-form');
    const input = $('local-password');
    const error = $('password-error');
    const close = $('password-close');
    const submit = form.querySelector('button[type="submit"]');
    let done = false;
    backdrop.hidden = false;
    error.hidden = true;
    error.textContent = '';
    input.value = '';
    setUIVisible();
    requestAnimationFrame(() => { input.focus(); });
    const finish = ok => {
      if (done) return;
      done = true;
      input.value = '';
      backdrop.hidden = true;
      resolve(ok);
    };
    close.onclick = () => finish(false);
    backdrop.onclick = event => { if (event.target === backdrop) finish(false); };
    form.onsubmit = async event => {
      event.preventDefault();
      if (done || submit.disabled) return;
      submit.disabled = true;
      error.hidden = true;
      try {
        const response = await fetch(api('/api/local/auth'), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type':'application/json', 'X-Veil-Media-Token': state.token }, body: JSON.stringify({ password: input.value }), cache: 'no-store' });
        const data = await response.json().catch(() => ({}));
        if (response.ok && data.ok) { finish(true); return; }
        error.textContent = data.error || 'Incorrect password.';
        error.hidden = false;
        input.select();
      } catch {
        error.textContent = 'Could not reach the local app.';
        error.hidden = false;
      } finally { submit.disabled = false; }
    };
  }).finally(() => { localAuthPromise = null; });
  return localAuthPromise;
}
async function startLocalRequest() {
  const response = await fetch(api('/api/search'), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token }, body: JSON.stringify({ source: 'local', tags: '', local_query: '', avoid_tags: '', random_mode: false }), cache: 'no-store' });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ok) throw new Error(data.error || `Local search failed (${response.status}).`);
  return data;
}

function stopLocalIndexPolling() { if (localIndexPollTimer) { clearTimeout(localIndexPollTimer); localIndexPollTimer = null; } }
function startLocalIndexPolling() {
  stopLocalIndexPolling();
  showSearchLoadingToast();
  const tick = async () => {
    if (state.source !== 'local' || state.savedMode || !state.localIndexing) {
      stopLocalIndexPolling();
      dismissSearchLoadingToast();
      return;
    }
    const data = await refreshState();
    state.localIndexing = !!data?.loading;
    state.localHasMore = !!data?.local_has_more;
    if (data?.loading) localIndexPollTimer = setTimeout(tick, 650);
    else {
      stopLocalIndexPolling();
      dismissSearchLoadingToast();
      setStatus('', '');
    }
  };
  localIndexPollTimer = setTimeout(tick, 120);
}

function stopRemoteIndexPolling(){if(remoteIndexPollTimer){clearTimeout(remoteIndexPollTimer);remoteIndexPollTimer=null;}}
function startRemoteIndexPolling(){stopRemoteIndexPolling();const tick=async()=>{if(state.savedMode||state.source==='local'||!state.token||!state.loading){remoteIndexPollTimer=null;return;}await refreshState();if(state.loading){remoteIndexPollTimer=setTimeout(tick,700);}else{remoteIndexPollTimer=null;updateChrome();}};remoteIndexPollTimer=setTimeout(tick,250);}

async function searchLocalFilename(query) {
  stopSlideshow();
  if (state.searchBusy || state.source !== 'local') return;
  await ensureBootstrapToken();
  stopSlideshow(); state.searchBusy = true; state.savedMode = false; state.loading = true; showSearchLoadingToast(); state.index = -1; setMessage(''); setStatus('Indexing results', 'busy'); setUIVisible(); closePanels();
  try {
    const response = await fetch(api('/api/local/query'), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token }, body: JSON.stringify({ query: String(query || '') }), cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw new Error(data.error || `Local search failed (${response.status}).`);
    state.items = decorateLocalItems(data.items); state.index = state.items.length ? 0 : -1; state.source = 'local'; state.generation = data.generation; state.loading = !!data.loading; state.localIndexing = !!data.indexing; state.localHasMore = !!data.local_has_more; state.externalBusy = !!data.external_busy; state.exhausted = !!data.exhausted; state.error = data.error || null; state.estimatedTotal = data.estimated_total ?? null;
    recordRecentSearch('local', String(query || ''));
    if (!state.items.length && data.exhausted) throw new Error(data.error || 'No matching local media files.');
    if (state.loading) startLocalIndexPolling(); else stopLocalIndexPolling();
    await renderCurrent(); updateChrome();
  } catch (err) { state.loading = false; state.error = err.message; setMessage(err.message, 'error'); setStatus(err.message, 'error'); updateChrome(); }
  finally { if (!state.loading) dismissSearchLoadingToast(); state.searchBusy = false; }
}

function normalizeSavedExportRecords(source, records) {
  const out=[]; const seen=new Set();
  for(const raw of Array.isArray(records)?records:[]) {
    if(!raw||typeof raw!=='object') continue;
    if(source==='local') { const relative=String(raw.relative||'').trim(); if(!relative||relative.length>4096||seen.has(`r:${relative}`)) continue; seen.add(`r:${relative}`); out.push({relative,name:String(raw.name||''),mime:String(raw.mime||''),search_query:String(raw.search_query||'')}); }
    else { const url=String(raw.url||'').trim(); if(!url||url.length>8192||seen.has(`u:${url}`)) continue; try{const u=new URL(url);if(u.protocol!=='https:')continue;}catch{continue;} seen.add(`u:${url}`); out.push({url,name:String(raw.name||''),search_tags:Array.isArray(raw.search_tags)?normTags(raw.search_tags.join(',')).slice(0,12):[],search_query:String(raw.search_query||''),source}); }
    if(out.length>=1000)break;
  } return out;
}
function bytesToBase64(bytes){let binary='';const chunk=0x8000;for(let i=0;i<bytes.length;i+=chunk)binary+=String.fromCharCode(...bytes.subarray(i,Math.min(i+chunk,bytes.length)));return btoa(binary);}
function base64ToBytes(text){const binary=atob(String(text||'').trim());const bytes=new Uint8Array(binary.length);for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);return bytes;}
async function encodeSavedExport(source,records){const payload={schema:'veil-saved-v1',app:'veil-media',source:String(source||''),exportedAt:new Date().toISOString(),items:normalizeSavedExportRecords(source,records)};const json=JSON.stringify(payload);if(typeof CompressionStream==='function'){const compressed=await new Response(new Blob([new TextEncoder().encode(json)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();return `VEIL1.GZ.${bytesToBase64(new Uint8Array(compressed))}`;}return `VEIL1.JSON.${bytesToBase64(new TextEncoder().encode(json))}`;}
async function decodeSavedExport(text){const raw=String(text||'').trim();if(!raw)throw new Error('Nothing to import.');const dot=raw.indexOf('.',6);if(!raw.startsWith('VEIL1.')||dot<0)throw new Error('Invalid Veil saved-items export format.');const kind=raw.slice(6,dot);const bytes=base64ToBytes(raw.slice(dot+1));let json='';if(kind==='GZ'){if(typeof DecompressionStream!=='function')throw new Error('This browser cannot decompress Veil exports.');json=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text();}else if(kind==='JSON')json=new TextDecoder().decode(bytes);else throw new Error('Unsupported Veil saved-items export format.');let payload;try{payload=JSON.parse(json);}catch{throw new Error('The saved-items export is corrupted or invalid.');}if(payload?.schema!=='veil-saved-v1'||payload?.app!=='veil-media')throw new Error('This is not a valid Veil saved-items export.');const source=String(payload.source||'').trim().toLowerCase();if(!source)throw new Error('Export does not specify a source.');if(source!==String(state.source||'').toLowerCase())throw new Error(`Wrong source: this export belongs to “${source}”, while the current source is “${state.source}”.`);const items=normalizeSavedExportRecords(source,payload.items);if(!items.length)throw new Error('The export contains no valid saved items.');return{source,items};}
async function copyTextRobust(text){
  try{if(navigator.clipboard?.writeText){await navigator.clipboard.writeText(text);return true;}}catch{}
  const area=document.createElement('textarea');area.value=text;area.setAttribute('readonly','');area.style.position='fixed';area.style.left='-9999px';area.style.opacity='0';document.body.appendChild(area);area.focus();area.select();let ok=false;try{ok=document.execCommand('copy');}catch{}area.remove();return ok;
}
async function exportSavedItems(){if(!state.savedMode||!state.source)return;const records=savedList(state.source);if(!records.length){setStatus('No saved items to export','done');return;}try{const text=await encodeSavedExport(state.source,records);if(!await copyTextRobust(text))throw new Error('Clipboard access was blocked by the browser.');setStatus(`Copied ${records.length} saved items`,'done',1800);}catch(err){setStatus(err.message||'Could not copy saved items.','error',2400);}}
function openSavedImportDialog(){if(!state.savedMode||!state.source)return;const d=$('saved-import-dialog'),i=$('saved-import-input'),s=$('saved-import-status');i.value='';s.hidden=true;s.textContent='';d.hidden=false;setUIVisible();requestAnimationFrame(()=>i.focus());}
function closeSavedImportDialog(){ $('saved-import-dialog').hidden=true; }
async function verifyAndImportSavedItems(){
  const s=$('saved-import-status');s.hidden=false;s.textContent='Verifying export…';
  try{
    const b=await decodeSavedExport($('saved-import-input').value);
    const existingRaw=savedList(b.source);
    const keyFor=(item)=>b.source==='local' ? `r:${String(item?.relative||'').replaceAll('\\','/').replace(/^\.\//,'').trim()}` : `u:${String(item?.url||'').trim().replace(/\/$/,'')}`;
    const merged=[];const keys=new Set();
    for(const item of existingRaw){const key=keyFor(item);if(!key.endsWith(':')&&!keys.has(key)){keys.add(key);merged.push(item);}}
    const addedItems=[];
    for(const item of b.items){const key=keyFor(item);if(!key.endsWith(':')&&!keys.has(key)){const next={...item,savedAt:Date.now()};keys.add(key);merged.push(next);addedItems.push(next);}}
    const added=addedItems.length;
    s.textContent=`Verified ${b.items.length} valid items. ${added} new items are ready to import.`;
    if(!added){closeSavedImportDialog();setStatus('All exported items are already saved','done',2200);return;}
    if(!window.confirm(`Import ${added} new saved items?\n\nCurrent source: ${b.source}\nVerified items: ${b.items.length}`))return;
    storageWrite(sourceStorageKey('saved',b.source),merged);
    closeSavedImportDialog();
    if(state.savedMode){state.items=savedList(b.source).slice().reverse();state.savedMasterItems=state.items.slice();state.index=state.items.length?0:-1;if(b.source!=='local'&&state.source===b.source)applySavedOnlineFilter();else{await renderCurrent();updateChrome();}}
    if(b.source!=='local')for(const item of addedItems)void cacheSavedMedia(item);
    setStatus(`Imported ${added} new saved items`,'done',2200);
  }catch(err){s.textContent=err.message||'Import verification failed.';}
}

const SAVED_DELETE_HOLD_MS = 4000;
let savedDeleteHoldRaf=0,savedDeleteHoldStart=0,savedDeletePointerId=null,savedDeleteStartX=0,savedDeleteStartY=0;
function resetSavedDeleteHold(){if(savedDeleteHoldRaf)cancelAnimationFrame(savedDeleteHoldRaf);savedDeleteHoldRaf=0;savedDeleteHoldStart=0;savedDeletePointerId=null;const p=$('saved-delete-progress');if(p)p.style.width='0%';$('saved-delete-hold')?.classList.remove('armed');}
function cancelSavedDeleteHold(){resetSavedDeleteHold();}
function openSavedDeleteDialog(){if(!state.savedMode||!state.source||!savedList(state.source).length)return;$('saved-delete-dialog').hidden=false;resetSavedDeleteHold();setUIVisible();}
function closeSavedDeleteDialog(){resetSavedDeleteHold();$('saved-delete-dialog').hidden=true;}
function finishSavedDelete(){resetSavedDeleteHold();const source=state.source,count=savedList(source).length;storageWrite(sourceStorageKey('saved',source),[]);void clearSavedMediaForSource(source);state.items=[];state.savedMasterItems=[];state.index=-1;state.exhausted=true;state.error=null;closeSavedDeleteDialog();void renderCurrent().then(updateChrome);setStatus(`Deleted ${count} saved items`,'done',2200);}
function beginSavedDeleteHold(event){resetSavedDeleteHold();const button=$('saved-delete-hold');if(!button)return;savedDeletePointerId=event?.pointerId??null;savedDeleteStartX=event?.clientX??0;savedDeleteStartY=event?.clientY??0;savedDeleteHoldStart=performance.now();button.classList.add('armed');try{if(savedDeletePointerId!==null)button.setPointerCapture?.(savedDeletePointerId);}catch{}const tick=()=>{if(!savedDeleteHoldStart)return;const elapsed=performance.now()-savedDeleteHoldStart;const pct=Math.min(100,(elapsed/SAVED_DELETE_HOLD_MS)*100);const p=$('saved-delete-progress');if(p)p.style.width=`${pct}%`;if(pct>=100){finishSavedDelete();return;}savedDeleteHoldRaf=requestAnimationFrame(tick);};savedDeleteHoldRaf=requestAnimationFrame(tick);}
async function downloadSavedBundle() {
  if (!state.savedMode || !state.token || state.searchBusy) return;
  const source = state.source;
  const records = savedList(source);
  if (!records.length) { setStatus('No saved media', 'done'); return; }
  const payload = records.map(item => source === 'local'
    ? { relative: String(item.relative || ''), name: String(item.name || ''), mime: String(item.mime || '') }
    : { url: String(item.url || ''), name: String(item.name || ''), search_tags: Array.isArray(item.search_tags) ? item.search_tags.slice(0, 12) : [], source });
  stopBatchPoll();
  try {
    downloadToast.show(`Preparing batch… 0 / ${records.length}`, { type: 'busy', spinner: true });
    const response = await fetch(api('/api/batch/create'), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token },
      body: JSON.stringify({ mode: source, records: payload }), cache: 'no-store'
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw new Error(data.error || `Batch download failed (${response.status}).`);
    await monitorBatch(data.job_id);
  } catch (err) {
    downloadToast.show(err.message || 'Batch download failed.', { type: 'error', spinner: false });
    setTimeout(() => downloadToast.dismiss(), 3200);
  }
}

async function monitorBatch(jobId) {
  stopBatchPoll();
  const tick = async () => {
    try {
      const response = await fetch(api(`/api/batch/status?job=${encodeURIComponent(jobId)}`), { credentials: 'same-origin', headers: { 'X-Veil-Media-Token': state.token }, cache: 'no-store' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.error || `Batch status failed (${response.status}).`);
      if (data.phase === 'downloading') {
        downloadToast.show(`Downloading items… ${data.completed} / ${data.total}`, { type:'busy', spinner:true });
      } else if (data.phase === 'zipping') {
        downloadToast.show('Zipping file…', { type:'busy', spinner:true });
      } else if (data.phase === 'error') {
        throw new Error(data.error || 'Batch download failed.');
      } else if (data.phase === 'complete') {
        downloadToast.show('Batch download complete', { type:'done', spinner:false });
        const a = document.createElement('a');
        a.href = api(`/api/batch/download?job=${encodeURIComponent(jobId)}`);
        a.download = data.filename || 'saved-media.zip';
        a.rel = 'noopener'; a.style.display = 'none';
        document.body.appendChild(a); a.click(); a.remove();
        stopBatchPoll();
        setTimeout(() => downloadToast.dismiss(), 2200);
        return;
      }
      batchPollTimer = setTimeout(tick, 1250);
    } catch (err) {
      stopBatchPoll();
      downloadToast.show(err.message || 'Batch download failed.', { type:'error', spinner:false });
      setTimeout(() => downloadToast.dismiss(), 3200);
    }
  };
  await tick();
}

function stopBatchPoll() { if (batchPollTimer) { clearTimeout(batchPollTimer); batchPollTimer = null; } }

async function randomize() {
  stopSlideshow();
  if (state.searchBusy) return;
  if (state.savedMode) {
    if (!state.items.length) { setStatus('No saved media', 'done'); return; }
    const next = Math.floor(Math.random() * state.items.length);
    if (next === state.index && state.items.length > 1) {
      state.index = (next + 1 + Math.floor(Math.random() * (state.items.length - 1))) % state.items.length;
    } else {
      state.index = next;
    }
    await showCurrent();
    return;
  }
  if (state.source === 'local') {
    if (!state.token) return; state.searchBusy = true;
    try { const r = await fetch(api('/api/local/random'), { method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json','X-Veil-Media-Token':state.token}, body:'{}', cache:'no-store' }); const d=await r.json().catch(()=>({})); if(!r.ok||!d.ok) throw new Error(d.error||'Random local media failed.'); state.items=decorateLocalItems(d.items); state.index=d.position ?? 0; state.externalBusy=!!d.external_busy; state.estimatedTotal=d.estimated_total ?? state.estimatedTotal; state.loading=!!d.loading; state.localIndexing=!!d.indexing; state.localHasMore=!!d.local_has_more; state.exhausted=!!d.exhausted; if (state.loading) startLocalIndexPolling(); else stopLocalIndexPolling(); await renderCurrent(); updateChrome(); } catch(err){ setStatus(err.message,'error'); } finally { state.searchBusy=false; }
    return;
  }
  const tags = searchString(); await startSearch(tags, { remember: true, randomPage: true });
}

async function ensureBootstrapToken() {
  if (state.token) return true;
  if (!bootstrapPromise) bootstrapPromise = bootstrap();
  const ok = await bootstrapPromise;
  if (!ok || !state.token) throw new Error('Could not connect to the local app.');
  return true;
}

async function startSearch(raw, { remember = true, randomPage = false } = {}) {
  stopSlideshow();
  const input = String(raw ?? '').trim();
  if (state.searchBusy || !state.source || state.source === 'local') return;
  await ensureBootstrapToken();
  state.searchBusy = true;
  showSearchLoadingToast();
  setUIVisible(); closePanels(); state.savedMode = false; state.items = []; state.index = -1; state.loading = true; state.externalBusy = false; state.error = null; state.zoom = 1;
  updateChrome(); setMessage(''); setStatus('', '');
  state.lastOnlineTags = normTags(input);
  setSearchTags(normTags(input));
  if (remember) recordRecentSearch(state.source, input);
  try {
    const response = await fetch(api('/api/search'), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token },
      body: JSON.stringify({ source: state.source, tags: input, local_query: '', avoid_tags: currentAvoidTags(true).join(','), random_mode: !!randomPage }),
      cache: 'no-store'
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw new Error(data.error || `Search failed (${response.status}).`);
    state.generation = data.generation; state.items = Array.isArray(data.items) ? data.items : []; state.index = state.items.length ? 0 : -1;
    state.source = data.source || state.source; state.loading = !!data.loading; state.externalBusy = !!data.external_busy; state.exhausted = !!data.exhausted; state.error = data.error || null; state.estimatedTotal = data.estimated_total ?? null;
    if (!state.items.length) throw new Error(state.error || 'No images found.');
    if (state.loading) startRemoteIndexPolling(); else stopRemoteIndexPolling();
    setStatus(data.loading ? 'Searching' : '', data.loading ? 'busy' : '');
    state.searchBusy = false;
    await renderCurrent(); updateChrome();
  } catch (err) {
    state.loading = false; state.error = err.message; setMessage(err.message, 'error'); setStatus(err.message, 'error'); updateChrome();
    throw err;
  } finally { dismissSearchLoadingToast(); state.searchBusy = false; }
}

async function refreshState() {
  if (state.refreshBusy || state.savedMode || !state.token) return null; state.refreshBusy = true;
  try {
    const response = await fetch(api(`/api/state?position=${encodeURIComponent(state.index)}`), { headers: { 'X-Veil-Media-Token': state.token }, credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) throw new Error(`State request failed (${response.status}).`); const data = await response.json();
    if (data.generation !== state.generation || data.source !== state.source) return null;
    state.items = data.source === 'local' ? decorateLocalItems(data.items) : (Array.isArray(data.items) ? data.items : state.items); state.exhausted = !!data.exhausted; state.loading = !!data.loading; if (data.source === 'local') { state.localIndexing = !!data.indexing; state.localHasMore = !!data.local_has_more; } state.externalBusy = !!data.external_busy; state.error = data.error || null; state.estimatedTotal = data.estimated_total ?? state.estimatedTotal; if(data.source !== 'local') { if(state.loading) startRemoteIndexPolling(); else stopRemoteIndexPolling(); } updateChrome(); return data;
  } catch (err) { setStatus(err.message, 'error'); return null; } finally { state.refreshBusy = false; }
}

function scheduleEdgeRefresh() {
  if (!state.source || state.savedMode || state.index < 0 || !state.items.length) return;
  const position = state.index;
  const remaining = state.items.length - 1 - position;
  if (remaining > 2 || state.prefetchPosition === position || state.refreshBusy) return;
  state.prefetchPosition = position;
  void refreshState().then(data => {
    if (!data) state.prefetchPosition = -1;
    else if (state.index !== position) state.prefetchPosition = -1;
  });
}

async function move(delta) {
  if (!state.items.length) return;
  const next = state.index + delta; if (next < 0) return;
  if (next >= state.items.length) {
    if (state.savedMode && state.exhausted) { setStatus('End of this list', 'done'); return; }
    const data = await refreshState();
    if (data && state.index + 1 < state.items.length) { state.index++; await showCurrent(); return; }
    if (!data?.loading && !state.exhausted) setStatus('No more images yet.', 'done');
    else if (data?.exhausted) setStatus(state.savedMode ? 'End of this list' : 'End of results', 'done');
    return;
  }
  state.index = next; await showCurrent();
}

async function sendAvoid(refresh = false) {
  persistAvoid();
  if (!state.token) return;
  const before=current(); const beforeKey=before ? String(before.id || before.url || '') : '';
  try {
    const r = await fetch(api('/api/avoid'), { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Veil-Media-Token': state.token }, body: JSON.stringify({ tags: currentAvoidTags(false) }), cache: 'no-store' });
    const data = await r.json().catch(() => ({}));
    if (!r.ok || !data.ok) throw new Error(data.error || `Avoid list sync failed (${r.status}).`);
    const snap = data.state;
    if (snap && !state.savedMode && snap.generation === state.generation && snap.source === state.source) {
      state.items = Array.isArray(snap.items) ? snap.items : state.items;
      state.loading = !!snap.loading; state.exhausted = !!snap.exhausted; state.error = snap.error || null;
      const preserved = beforeKey ? state.items.findIndex(item=>String(item.id || item.url || '')===beforeKey) : -1;
      state.index = state.items.length ? (preserved >= 0 ? preserved : Math.max(0, Math.min(state.index, state.items.length - 1))) : -1;
      await renderCurrent(); updateChrome();
    } else if (refresh) await refreshState();
  } catch (err) { setStatus(err.message || 'Avoid list could not sync.', 'error'); }
}
async function downloadCurrent() {
  const item = current(); if (!item?.url) return;
  let baseName = (item.name || (() => { try { return new URL(item.url, location.href).pathname.split('/').pop(); } catch { return 'download'; } })() || 'download').replace(/[\r\n"]/g, '_');
  if (item.source !== 'local') {
    const prefix = state.searchTags.filter(Boolean).slice(0, 12).join('_').replace(/[^a-zA-Z0-9._-]+/g, '_').replace(/_+/g, '_').replace(/^_+|_+$/g, '');
    if (prefix) baseName = `${prefix}_${baseName}`;
  }
  const name = baseName.slice(0, 220);
  setUIVisible(); setStatus('Preparing download…', 'busy');

  const attemptBlobDownload = async (url, headers = {}) => {
    const response = await fetch(url, { headers, cache: 'no-store' });
    if (!response.ok) throw new Error(`Download request failed (${response.status}).`);
    const blob = await response.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = blobUrl; a.download = name; a.rel = 'noopener'; a.style.display = 'none';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
  };

  // Prefer the persistent saved-media cache for individual saved-image downloads.
  if (item.source !== 'local' && isSaved(item)) {
    try {
      const cachedResponse = await getSavedMediaResponse(item);
      if (cachedResponse) {
        const blob = await cachedResponse.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a'); a.href = blobUrl; a.download = name; a.rel = 'noopener'; a.style.display = 'none';
        document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
        setStatus('Download started', 'done'); return;
      }
    } catch {}
  }

  // When the local app is available, use its narrow allow-listed download endpoint.
  // This gives the browser a real attachment response without putting ordinary viewing through Python.
  if (state.token && item.source !== 'local') {
    try {
      const endpoint = api(`/api/download?source=${encodeURIComponent(item.source || state.source)}&url=${encodeURIComponent(item.url)}`);
      await attemptBlobDownload(endpoint, { 'X-Veil-Media-Token': state.token });
      setStatus('Download started', 'done'); return;
    } catch {}
  }

  // Local files are already same-origin and can use their attachment endpoint.
  if (item.source === 'local' && item.download_url) {
    try {
      await attemptBlobDownload(localUrl(item.download_url)); setStatus('Download started', 'done'); return;
    } catch {}
  }

  // A separately hosted frontend can still download a CDN object directly when the source grants CORS.
  try {
    await attemptBlobDownload(item.url); setStatus('Download started', 'done'); return;
  } catch {}

  // Do not navigate away from the viewer. Cross-origin sources that deny CORS cannot be
  // forced to download by JavaScript; browsers require the source server to allow it.
  setStatus('Source blocked browser download; viewer left unchanged.', 'error');
}


const activePointers = new Map();
const pinch = { active: false, startDistance: 0, startZoom: 1, startMidX: 0, startMidY: 0, startPanX: 0, startPanY: 0 };
let lastTouchTap = { at: 0, x: 0, y: 0 };

function pointerMidpoint() {
  const pts = [...activePointers.values()];
  if (pts.length < 2) return null;
  return { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
}
function pointerDistance() {
  const pts = [...activePointers.values()];
  if (pts.length < 2) return 0;
  return Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
}
function beginPointer(event) {
  if (!isMobileTouchUI()) setUIVisible();
  activePointers.set(event.pointerId, { x: event.clientX, y: event.clientY, type: event.pointerType });
  if (!current()) return;
  if (activePointers.size >= 2) {
    clearTimeout(state.touchTimer);
    state.longPress = false;
    state.drag = false;
    pinch.active = true;
    pinch.startDistance = Math.max(1, pointerDistance());
    pinch.startZoom = state.zoom;
    const mid = pointerMidpoint();
    pinch.startMidX = mid.x; pinch.startMidY = mid.y;
    pinch.startPanX = state.panX; pinch.startPanY = state.panY;
    for (const id of activePointers.keys()) stage.setPointerCapture?.(id);
    return;
  }
  state.swipeX = event.clientX; state.swipeY = event.clientY;
  state.drag = false;
  if (state.zoom > 1) {
    // Pan is stored in CSS pixels before scale is applied. Capture the exact
    // pointer-to-pan offset so the media cannot jump on drag start.
    state.dragGrabX = event.clientX - state.panX;
    state.dragGrabY = event.clientY - state.panY;
    state.drag = true;
    stage.setPointerCapture?.(event.pointerId);
    applyZoom();
  }
  if (event.pointerType === 'touch' && state.zoom <= 1) {
    clearTimeout(state.touchTimer);
    state.longPress = false;
    state.touchTimer = setTimeout(() => { state.longPress = true; setZoom(2); }, 420);
  }
}
function movePointer(event) {
  const point = activePointers.get(event.pointerId);
  if (point) { point.x = event.clientX; point.y = event.clientY; }
  if (!current()) return;
  if (!isMobileTouchUI()) setUIVisible();
  if (pinch.active && activePointers.size >= 2) {
    event.preventDefault();
    const distance = Math.max(1, pointerDistance());
    const mid = pointerMidpoint();
    const nextZoom = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, pinch.startZoom * (distance / pinch.startDistance)));
    const rect = stage.getBoundingClientRect();
    const startLocalX = pinch.startMidX - rect.left - rect.width / 2;
    const startLocalY = pinch.startMidY - rect.top - rect.height / 2;
    const contentX = (startLocalX - pinch.startPanX) / Math.max(0.001, pinch.startZoom);
    const contentY = (startLocalY - pinch.startPanY) / Math.max(0.001, pinch.startZoom);
    const currentLocalX = mid.x - rect.left - rect.width / 2;
    const currentLocalY = mid.y - rect.top - rect.height / 2;
    state.zoom = nextZoom;
    state.panX = currentLocalX - contentX * nextZoom;
    state.panY = currentLocalY - contentY * nextZoom;
    applyZoom();
    return;
  }
  if (state.zoom > 1 && state.drag && activePointers.size === 1 && (event.buttons || event.pointerType === 'touch' || event.pointerType === 'pen')) {
    event.preventDefault();
    clearTimeout(state.touchTimer);
    state.panX = event.clientX - state.dragGrabX;
    state.panY = event.clientY - state.dragGrabY;
    applyZoom();
    return;
  }
  if (event.pointerType === 'touch' && Math.hypot(event.clientX - state.swipeX, event.clientY - state.swipeY) > 8) clearTimeout(state.touchTimer);
}
function endPointer(event) {
  clearTimeout(state.touchTimer);
  const point = activePointers.get(event.pointerId) || { x: event.clientX, y: event.clientY };
  const dx = point.x - state.swipeX; const dy = point.y - state.swipeY;
  const wasPinch = pinch.active;
  activePointers.delete(event.pointerId);
  stage.releasePointerCapture?.(event.pointerId);
  if (activePointers.size < 2) pinch.active = false;
  if (activePointers.size === 1 && state.zoom > 1) {
    const [id, p] = [...activePointers.entries()][0];
    state.dragGrabX = p.x - state.panX; state.dragGrabY = p.y - state.panY; state.drag = true;
    stage.setPointerCapture?.(id);
  }
  const wasDrag = state.drag;
  if (activePointers.size === 0) state.drag = false;
  applyZoom();
  if (wasPinch || wasDrag || state.zoom > 1) return;
  if (state.longPress) { state.longPress = false; lastTouchTap.at = 0; return; }
  if (event.pointerType === 'touch') {
    const now = performance.now();
    const tapDistance = Math.hypot(event.clientX - lastTouchTap.x, event.clientY - lastTouchTap.y);
    if (now - lastTouchTap.at < 340 && tapDistance < 32) {
      setZoom(state.zoom > 1 ? 1 : 2.2);
      lastTouchTap.at = 0;
      return;
    }
    lastTouchTap = { at: now, x: event.clientX, y: event.clientY };
    if (Math.abs(dx) >= 55 && Math.abs(dx) > Math.abs(dy)) move(dx < 0 ? 1 : -1);
  }
}
function cancelPointer(event) {
  clearTimeout(state.touchTimer);
  activePointers.delete(event.pointerId);
  pinch.active = activePointers.size >= 2;
  state.drag = false;
  stage.releasePointerCapture?.(event.pointerId);
  state.dragGrabX = 0; state.dragGrabY = 0;
  state.swipeX = 0;
  applyZoom();
}

function stopSlideshow() {
  state.slideshow = false;
  clearTimeout(state.slideshowTimer);
  state.slideshowTimer = null;
  $('slideshow').textContent = '▶';
  $('slideshow').title = 'Slideshow';
  updateToggleVisual($('slideshow'), false);
  persistSlideshow();
}

function scheduleSlideshowTick() {
  clearTimeout(state.slideshowTimer);
  if (!state.slideshow || !state.items.length) return;
  const minOnlineMs = 250;
  const delay = Math.max(minOnlineMs, state.slideshowIntervalMs, minOnlineMs);
  state.slideshowTimer = setTimeout(async () => {
    if (!state.slideshow) return;
    const before = state.index;
    await move(1);
    if (!state.slideshow) return;
    if (state.index === before && state.exhausted) { stopSlideshow(); setStatus(state.savedMode ? 'End of this list' : 'End of results', 'done'); return; }
    scheduleSlideshowTick();
  }, delay);
}

function updateToggleVisual(button, pressed) {
  if (!button) return;
  const active = !!pressed;
  button.setAttribute('aria-pressed', String(active));
  button.classList.toggle('active', active);
}

function getCurrentPostUrl(item = current()) {
  if (!item || item.source === 'local') return null;
  const definition = sourceDefinition(item.source);
  if (!definition || !definition.source_url) return null;
  if (typeof item.post_url === 'string' && item.post_url.trim()) {
    try {
      const url = new URL(item.post_url, window.location.href);
      const site = new URL(definition.source_url);
      if (url.protocol === 'https:' && url.hostname.toLowerCase() === site.hostname.toLowerCase() && url.pathname === '/index.php' && url.searchParams.get('page') === 'post' && url.searchParams.get('s') === 'view') {
        const id = url.searchParams.get('id');
        if (id && /^\d+$/.test(id)) return url.href;
      }
    } catch {}
  }
  const rawId = String(item.id ?? '').replace(/^p/i, '');
  if (!/^\d+$/.test(rawId)) return null;
  try {
    const post = new URL(definition.source_url);
    post.search = `?page=post&s=view&id=${encodeURIComponent(rawId)}`;
    post.hash = '';
    return post.href;
  } catch { return null; }
}

function openCurrentPostInNewTab() {
  const postUrl = getCurrentPostUrl();
  if (!postUrl) {
    setStatus('Post link unavailable', 'error', 1800);
    return false;
  }
  const opened = window.open(postUrl, '_blank', 'noopener,noreferrer');
  if (!opened) {
    setStatus('Browser blocked the new tab', 'error', 2200);
    return false;
  }
  setStatus('Opened post', 'done', 1200);
  return true;
}

function bindLongPressAction(button, { delay = 600, movePx = 18, action, contextAction = action } = {}) {
  let timer = null;
  let pointerId = null;
  let startX = 0;
  let startY = 0;
  let triggered = false;
  const clear = () => {
    if (timer) clearTimeout(timer);
    timer = null;
    pointerId = null;
  };
  const onPointerDown = event => {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    clear();
    triggered = false;
    pointerId = event.pointerId ?? null;
    startX = Number(event.clientX || 0);
    startY = Number(event.clientY || 0);
    try { button.setPointerCapture?.(event.pointerId); } catch {}
    timer = setTimeout(() => {
      if (pointerId !== (event.pointerId ?? null)) return;
      triggered = true;
      timer = null;
      action?.(event);
    }, delay);
  };
  const onPointerMove = event => {
    if (pointerId !== (event.pointerId ?? null)) return;
    if (Math.hypot(Number(event.clientX || 0) - startX, Number(event.clientY || 0) - startY) > movePx) clear();
  };
  const onPointerUp = event => {
    if (pointerId !== (event.pointerId ?? null)) return;
    const wasTriggered = triggered;
    clear();
    if (wasTriggered && event.cancelable) event.preventDefault();
  };
  const onPointerCancel = event => { if (pointerId === (event.pointerId ?? null)) clear(); };
  const onContextMenu = event => { event.preventDefault(); event.stopPropagation(); clear(); contextAction?.(event); };
  button.addEventListener('pointerdown', onPointerDown);
  button.addEventListener('pointermove', onPointerMove, { passive: true });
  button.addEventListener('pointerup', onPointerUp);
  button.addEventListener('pointercancel', onPointerCancel);
  button.addEventListener('contextmenu', onContextMenu);
  return () => {
    clear();
    button.removeEventListener('pointerdown', onPointerDown);
    button.removeEventListener('pointermove', onPointerMove);
    button.removeEventListener('pointerup', onPointerUp);
    button.removeEventListener('pointercancel', onPointerCancel);
    button.removeEventListener('contextmenu', onContextMenu);
  };
}

let searchPostHoldCleanup = null;
let searchLongPressTriggered = false;

function toggleSlideshowQuick() {
  if (state.slideshow) {
    stopSlideshow();
    setStatus('Slideshow stopped', 'done');
    return;
  }
  if (!current()) return;
  state.slideshow = true;
  persistSlideshow();
  $('slideshow').textContent = '■';
  $('slideshow').title = 'Stop slideshow';
  updateToggleVisual($('slideshow'), true);
  setStatus('Slideshow running', 'done');
  scheduleSlideshowTick();
}

function openSlideshowDialog() {
  if (!current()) return;
  if (state.slideshow) { stopSlideshow(); setStatus('Slideshow stopped', 'done'); setUIVisible(); return; }
  $('slideshow-interval').value = String(Math.max(3, Math.round(state.slideshowIntervalMs / 1000)));
  $('slideshow-dialog').hidden = false;
  setUIVisible();
}

function closeSlideshowDialog() { $('slideshow-dialog').hidden = true; }

function startSlideshow() {
  const seconds = Number.parseFloat($('slideshow-interval').value);
  const min = state.source === 'local' ? 0.5 : 3;
  state.slideshowIntervalMs = Math.max(min, Number.isFinite(seconds) ? seconds : 5) * 1000;
  state.slideshow = true;
  persistSlideshow();
  $('slideshow').textContent = '■';
  $('slideshow').title = 'Stop slideshow';
  updateToggleVisual($('slideshow'), true);
  closeSlideshowDialog();
  setStatus('Slideshow running', 'done');
  setUIVisible();
  scheduleSlideshowTick();
}

async function bootstrap() {
  try {
    const response = await fetch(api('/api/bootstrap'), { cache: 'no-store' });
    if (!response.ok) throw new Error(`Veil bootstrap failed (${response.status}).`);
    const data = await response.json();
    if (!data.token) throw new Error('Veil bootstrap returned no token.');
    state.token = data.token;
    REMOTE_SOURCES.clear();
    for (const definition of Array.isArray(data.sources) ? data.sources : []) {
      if (definition?.id && definition.enabled !== false) REMOTE_SOURCES.set(definition.id, definition);
    }
    LOCAL_SOURCE = {
      id: 'local', alias: data.local?.alias || data.local?.name || 'Local', name: data.local?.alias || data.local?.name || 'Local', aliases: ['local'], source_url: '', enabled: !!data.local?.enabled, password_required: true
    };
    renderSourceOptions();
      return true;
  } catch (err) {
    state.token = '';
    setSourceError(err.message || 'Could not connect to Veil.');
    return false;
  }
}

async function returnToLanding() {
  try { if (getFullscreenElement()) { if (document.exitFullscreen) await document.exitFullscreen(); else if (document.webkitExitFullscreen) document.webkitExitFullscreen(); } } catch {}
  try { screen.orientation?.unlock?.(); } catch {}
  document.body.classList.remove('mobile-fullscreen', 'mobile-landscape-video');
  viewer.classList.remove('mobile-fullscreen');
  const wasLocal = state.source === 'local';
  stopSlideshow();
  stopLocalIndexPolling();
  closePanels();
  if (wasLocal && state.token) {
    try { await fetch(api('/api/local/logout'), { method: 'POST', credentials: 'same-origin', headers: { 'X-Veil-Media-Token': state.token }, keepalive: true }); } catch {}
  }
  showLanding();
}

$('search').addEventListener('submit', e => {
  e.preventDefault();
  if (!state.source) return;
  const raw = tagsInput.value.trim();
  if (state.savedMode && state.source !== 'local') {
    commitTagEntry();
    applySavedOnlineFilter();
    return;
  }
  if (state.source === 'local') { void searchLocalFilename(raw); return; }
  const query = getSearchInputString(true);
  void startSearch(query);
});
const searchSubmitButton = $('search-submit');
searchPostHoldCleanup = bindLongPressAction(searchSubmitButton, {
  delay: 500,
  movePx: 18,
  action: () => { searchLongPressTriggered = true; openCurrentPostInNewTab(); },
  contextAction: () => { searchLongPressTriggered = true; openCurrentPostInNewTab(); }
});
searchSubmitButton.addEventListener('click', event => {
  if (searchLongPressTriggered) { event.preventDefault(); event.stopPropagation(); searchLongPressTriggered = false; }
});
$('clear-search').addEventListener('click', () => { state.searchTags = []; tagsInput.value = ''; renderSearchChips(); tagsInput.focus(); updateChrome(); });
$('clear-avoid')?.addEventListener('click', () => { state.avoidTags = []; avoidInput.value = ''; renderAvoidChips(); persistAvoid(); updateChrome(); void sendAvoid(true); });
$('random-mode').addEventListener('click', () => { void randomize(); });
const KEYBINDS = Object.freeze([
  { key: 'A / ←', action: 'Previous' },
  { key: 'D / →', action: 'Next' },
  { key: 'W / ↑', action: 'Save' },
  { key: 'S / ↓', action: 'Download' },
  { key: 'Space', action: 'Play / Pause' },
  { key: 'L', action: 'Slideshow' },
  { key: 'F', action: 'Fullscreen' },
  { key: '0', action: 'Reset Zoom' },
  { key: 'B', action: 'Blur Mode' },
  { key: 'Q', action: 'Panic Mode' },
  { key: 'H', action: 'Mode Selector' },
  { key: 'Hold Search / Long Press', action: 'Copy Post Link' }
]);
function renderKeybinds() {
  const container = $('keybind-list');
  if (!container) return;
  container.replaceChildren();
  for (const bind of KEYBINDS) {
    const span = document.createElement('span');
    const key = document.createElement('kbd');
    key.textContent = bind.key;
    span.append(key, ` ${bind.action}`);
    container.appendChild(span);
  }
}
renderKeybinds();

bindBlurButton($('blur-mode'));
$('blur-level').addEventListener('input', e => { state.blurLevel = clampBlurLevel(e.target.value); persistBlur(); updateBlurOverlay(); $('blur-level-value').textContent = `${state.blurLevel}px`; });
$('blur-form').addEventListener('submit', e => { e.preventDefault(); applyBlurSettings(); });
$('blur-close').addEventListener('click', closeBlurDialog);
$('blur-dialog').addEventListener('click', e => { if (e.target === $('blur-dialog')) closeBlurDialog(); });
let suppressSlideshowClick = false;
const slideshowLongPressCleanup = bindLongPressAction($('slideshow'), {
  delay: 500,
  movePx: 18,
  action: () => { suppressSlideshowClick = true; openSlideshowDialog(); },
  contextAction: () => { suppressSlideshowClick = true; openSlideshowDialog(); }
});
$('slideshow').addEventListener('click', event => {
  if (suppressSlideshowClick) { suppressSlideshowClick = false; event.preventDefault(); event.stopPropagation(); return; }
  event.preventDefault();
  toggleSlideshowQuick();
});
$('slideshow-cancel').addEventListener('click', closeSlideshowDialog);
$('slideshow-dialog').addEventListener('click', e => { if (e.target === $('slideshow-dialog')) closeSlideshowDialog(); });
$('slideshow-form').addEventListener('submit', e => { e.preventDefault(); startSlideshow(); });
avoidInput.addEventListener('input', () => { if (/[,;\n]/.test(avoidInput.value)) commitAvoidEntry(); updateChrome(); });
avoidInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' || event.key === ',' || event.key === ';') {
    event.preventDefault();
    commitAvoidEntry();
    if (event.key === 'Enter') void sendAvoid(true);
  }
});
avoidInput.addEventListener('change', () => { commitAvoidEntry(); if (state.savedMode && state.source !== 'local') applySavedOnlineFilter(); else void sendAvoid(false); });
$('prev').addEventListener('click', () => move(-1)); $('next').addEventListener('click', () => move(1));
$('view-tags').addEventListener('click', () => { const p = $('tag-panel'); p.classList.contains('open') ? closePanels() : (openPanel(p), renderTags()); }); $('close-tags').addEventListener('click', closePanels);
$('pinned-searches').addEventListener('click', () => { const p = $('search-panel'); p.classList.contains('open') ? closePanels() : (openPanel(p), renderPinnedSearches()); }); $('close-pinned-searches').addEventListener('click', closePanels);
$('mobile-panel-backdrop')?.addEventListener('click', closePanels);
$('save-pinned-search').addEventListener('click', saveOrTogglePinnedSearch);
$('favorites-mode').addEventListener('click', () => state.savedMode ? leaveSaved() : enterSaved());
$('saved-bundle-download')?.addEventListener('click', () => { void downloadSavedBundle(); });
$('saved-delete-all')?.addEventListener('click',openSavedDeleteDialog);
$('saved-delete-cancel')?.addEventListener('click',closeSavedDeleteDialog);
$('saved-delete-hold')?.addEventListener('pointerdown',e=>{if(e.button===undefined||e.button===0){e.preventDefault();beginSavedDeleteHold(e);}});
$('saved-delete-hold')?.addEventListener('pointermove',e=>{if(savedDeletePointerId!==null&&e.pointerId===savedDeletePointerId&&Math.hypot(e.clientX-savedDeleteStartX,e.clientY-savedDeleteStartY)>12)cancelSavedDeleteHold();},{passive:true});
['pointerup','pointercancel','pointerleave'].forEach(n=>$('saved-delete-hold')?.addEventListener(n,cancelSavedDeleteHold));
$('saved-delete-hold')?.addEventListener('contextmenu',e=>{e.preventDefault();e.stopPropagation();cancelSavedDeleteHold();});
$('saved-delete-dialog')?.addEventListener('click',e=>{if(e.target===$('saved-delete-dialog'))closeSavedDeleteDialog();});
$('saved-import-form')?.addEventListener('submit',e=>{e.preventDefault();void verifyAndImportSavedItems();});
$('saved-import-cancel')?.addEventListener('click',closeSavedImportDialog);
$('saved-import-dialog')?.addEventListener('click',e=>{if(e.target===$('saved-import-dialog'))closeSavedImportDialog();});
let savedTransferHoldTriggered=false;
if($('saved-transfer')){const cleanup=bindLongPressAction($('saved-transfer'),{delay:600,movePx:16,action:()=>{savedTransferHoldTriggered=true;openSavedImportDialog();},contextAction:()=>{savedTransferHoldTriggered=true;openSavedImportDialog();}});window.addEventListener('pagehide',cleanup,{once:true});$('saved-transfer').addEventListener('click',e=>{if(savedTransferHoldTriggered){e.preventDefault();e.stopPropagation();savedTransferHoldTriggered=false;return;}void exportSavedItems();});}
sourceSwitch.addEventListener('click', () => { void returnToLanding(); });
sourceClear.addEventListener('click', () => { sourceEntry.value = ''; setSourceError(''); renderSourceOptions(); sourceEntry.focus({ preventScroll: true }); });
$('add-booru-close')?.addEventListener('click', closeAddBooruDialog);
$('add-booru-cancel')?.addEventListener('click', closeAddBooruDialog);
$('add-booru-dialog')?.addEventListener('click', e => { if (e.target === $('add-booru-dialog')) closeAddBooruDialog(); });
$('add-booru-form')?.addEventListener('submit', e => { e.preventDefault(); void submitAddBooru(); });
$('remove-source-cancel')?.addEventListener('click', closeRemoveSourceDialog);
$('remove-source-dialog')?.addEventListener('click', e => { if (e.target === $('remove-source-dialog')) closeRemoveSourceDialog(); });
$('remove-source-hold')?.addEventListener('pointerdown', e => { if (e.button === undefined || e.button === 0) { e.preventDefault(); beginRemoveSourceHold(e); } });
$('remove-source-hold')?.addEventListener('pointermove', e => { if (removeSourcePointerId !== null && e.pointerId === removeSourcePointerId && Math.hypot(e.clientX-removeSourceStartX,e.clientY-removeSourceStartY)>14) cancelRemoveSourceHold(); }, {passive:true});
['pointerup','pointercancel'].forEach(n => $('remove-source-hold')?.addEventListener(n, cancelRemoveSourceHold));
$('remove-source-hold')?.addEventListener('contextmenu', e => { e.preventDefault(); cancelRemoveSourceHold(); });
sourceEntry.addEventListener('input', () => { setSourceError(''); renderSourceOptions(sourceEntry.value); });
sourceEntry.addEventListener('keydown', event => {
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp' && event.key !== 'Enter') return;
  const options = [...sourceOptions.querySelectorAll('.source-option')];
  if (!options.length) return;
  const activeIndex = options.indexOf(document.activeElement);
  if (event.key === 'Enter' && activeIndex >= 0) { event.preventDefault(); options[activeIndex].click(); return; }
  event.preventDefault();
  const startIndex = activeIndex < 0 ? (event.key === 'ArrowUp' ? options.length - 1 : 0) : activeIndex;
  const nextIndex = event.key === 'ArrowDown' ? Math.min(startIndex + 1, options.length - 1) : Math.max(startIndex - 1, 0);
  options[nextIndex].focus({ preventScroll: true });
});
sourceSelector.addEventListener('submit', event => { event.preventDefault(); void selectSource(sourceEntry.value); });

$('fullscreen').addEventListener('click', async () => {
  if (isMobileTouchUI()) {
    if (activeVideo()) { await toggleMobileVideoFullscreen(); return; }
    const fs = getFullscreenElement();
    try {
      if (fs) {
        if (document.exitFullscreen) await document.exitFullscreen();
        else if (document.webkitExitFullscreen) document.webkitExitFullscreen();
        try { screen.orientation?.unlock?.(); } catch {}
      } else if (viewer.requestFullscreen) {
        try { await viewer.requestFullscreen({ navigationUI: 'hide' }); } catch { await viewer.requestFullscreen(); }
      } else if (viewer.webkitRequestFullscreen) {
        viewer.webkitRequestFullscreen();
      } else {
        throw new Error('fullscreen-unavailable');
      }
      syncMobileFullscreenState();
      if (!getFullscreenElement()) throw new Error('fullscreen-not-entered');
    } catch {
      document.body.classList.add('mobile-fullscreen');
      viewer.classList.add('mobile-fullscreen');
      setMobileUIVisible(false, { schedule: false });
      setStatus('Browser fullscreen is unavailable here; immersive view enabled.', 'error', 3200);
    }
    return;
  }
  setUIVisible();
  try {
    getFullscreenElement() ? await (document.exitFullscreen?.() || document.webkitExitFullscreen?.()) : await document.documentElement.requestFullscreen();
  } catch {}
});
$('favorite').addEventListener('click', () => {
  if (!state.savedMode) handleSaveAction();
});
$('favorite').addEventListener('pointerdown', e => {
  if (state.savedMode && isSaved(current())) { e.preventDefault(); beginSaveHold(); } else setUIVisible();
});
$('favorite').addEventListener('pointerup', cancelSaveHold);
$('favorite').addEventListener('pointercancel', cancelSaveHold);
$('favorite').addEventListener('pointerleave', cancelSaveHold);
$('download').addEventListener('click', downloadCurrent);

function handleMobileViewerTap(event) {
  if (!isMobileTouchUI() || !current() || event.defaultPrevented) return;
  const target = event.target;
  if (target instanceof Element && target.closest('button, input, select, textarea, a, [role="button"]')) return;
  if (activeVideo()?.classList.contains('active')) {
    // A media tap always performs the obvious media action. The same gesture
    // also reveals the chrome briefly so the player never feels unresponsive
    // when its controls have auto-hidden.
    toggleVideoPlayback();
    setMobileUIVisible(true);
    return;
  }
  toggleMobileUI();
}
viewer.addEventListener('click', handleMobileViewerTap);
for (const el of viewer.querySelectorAll('button, input, select, textarea, a, [role="button"]')) {
  el.addEventListener('click', event => { if (isMobileTouchUI()) event.stopPropagation(); });
}
for (const el of document.querySelectorAll('.viewer-actions button')) el.addEventListener('focus', setUIVisible);
$('zoom-reset').addEventListener('click', resetZoom);
videoPlay.addEventListener('click', toggleVideoPlayback);
videoTapToggle?.addEventListener('click', toggleVideoPlayback);
videoMute.addEventListener('click', toggleVideoMute);
videoLoop.addEventListener('click', toggleVideoLoop);
videoFullscreen?.addEventListener('click', () => { void toggleMobileVideoFullscreen(); });
videoVolume.addEventListener('input', e => setVideoVolume(e.target.value));
videoSeek.addEventListener('input', e => seekVideo(e.target.value));
for (const v of videos) { ['play','pause','timeupdate','durationchange','loadedmetadata'].forEach(ev => v.addEventListener(ev, updateVideoHud)); v.addEventListener('volumechange', updateVideoHud); }
document.addEventListener('pointermove', e => {
  if (isMobileTouchUI()) return;
  if (e.pointerType === 'mouse' || e.pointerType === 'pen' || e.pointerType === 'touch') updateProximity(e.clientX, e.clientY);
}, { passive: true });
document.addEventListener('pointerdown', e => {
  if (e.button === 1) { e.preventDefault(); window.location.href = 'https://youtube.com'; return; }
  if (e.button === 2) {
    state.rightDownAt = performance.now();
    if (state.savedMode && current() && isSaved(current())) {
      if (state.savedRightHoldTimer) clearTimeout(state.savedRightHoldTimer);
      state.savedRightHoldActive = true;
      state.savedRightHoldTimer = setTimeout(() => {
        state.savedRightHoldTimer = null;
        if (!state.savedRightHoldActive || !state.savedMode || !current() || !isSaved(current())) return;
        toggleSaved(true);
        state.savedRightHoldActive = false;
      }, 1500);
    }
  }
  if (isMobileTouchUI()) return;
  setUIVisible();
  if (Number.isFinite(e.clientX) && Number.isFinite(e.clientY)) updateProximity(e.clientX, e.clientY);
}, { passive: false, capture: true });
document.addEventListener('pointerup', e => {
  if (e.button === 2) {
    state.rightDownAt = 0;
    if (state.savedRightHoldTimer) clearTimeout(state.savedRightHoldTimer);
    state.savedRightHoldTimer = null;
    state.savedRightHoldActive = false;
  }
}, { passive: true, capture: true });
document.addEventListener('pointercancel', e => {
  if (e.button === 2 || state.savedRightHoldTimer) {
    state.rightDownAt = 0;
    if (state.savedRightHoldTimer) clearTimeout(state.savedRightHoldTimer);
    state.savedRightHoldTimer = null;
    state.savedRightHoldActive = false;
  }
}, { passive: true, capture: true });
viewer.addEventListener('wheel', e => { if (!current()) return; e.preventDefault(); const next = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, state.zoom + (e.deltaY > 0 ? -0.15 : 0.15))); if (next !== state.zoom) { const rect = stage.getBoundingClientRect(); const px = e.clientX - rect.left - rect.width / 2; const py = e.clientY - rect.top - rect.height / 2; const ratio = next / state.zoom; state.panX = (state.panX - px) * ratio + px; state.panY = (state.panY - py) * ratio + py; state.zoom = next; if (state.zoom <= 1) { state.panX = 0; state.panY = 0; } applyZoom(); setUIVisible(); } }, { passive: false });
function contextMenuShouldConfigure(target) {
  return target instanceof Element && !!target.closest('#slideshow, #blur-mode, #saved-transfer');
}
function contextMenuIsViewerTarget(target) {
  if (!(target instanceof Element)) return false;
  return !!target.closest('#viewer');
}
function handleGlobalContextMenu(e) {
  if (e.target instanceof Element && e.target.closest('.source-option')) return;
  if (contextMenuShouldConfigure(e.target)) return;
  if (!(e.target instanceof Element) || !e.target.closest('#app')) return;
  e.preventDefault();
  e.stopPropagation();
  e.stopImmediatePropagation();
  if (!contextMenuIsViewerTarget(e.target) || !current()) return;
  if (state.savedMode && isSaved(current())) {
    setStatus('Hold right click for 1.5s to remove', 'done', 1700);
    return;
  }
  state.rightDownAt = 0;
  toggleSaved();
}
window.addEventListener('contextmenu', handleGlobalContextMenu, true);
stage.addEventListener('pointerdown', beginPointer); stage.addEventListener('pointermove', movePointer); stage.addEventListener('pointerup', endPointer); stage.addEventListener('pointercancel', cancelPointer);
function handleMobileViewportChange() {
  refitActive();
  if (!isMobileTouchUI() || !current()) return;
  document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
  // Orientation changes are explicit user actions; briefly reveal the controls
  // and then let the normal auto-hide timer take over. In landscape the normal
  // player timeout is shorter, so cap the first reveal to keep the canvas clean.
  setMobileUIVisible(true);
  clearTimeout(state.uiTimer);
  state.uiTimer = setTimeout(() => setMobileUIVisible(false, { schedule: false }), mobileLandscapeVideoActive() ? MOBILE_ORIENTATION_REVEAL_MS : MOBILE_UI_HIDE_MS);
}
window.addEventListener('resize', () => {
  refitActive();
  if (isMobileTouchUI() && current() && !document.body.classList.contains('ui-idle')) setMobileUIVisible(true);
});
window.addEventListener('orientationchange', handleMobileViewportChange);
window.visualViewport?.addEventListener('resize', () => {
  refitActive();
  if (isMobileTouchUI()) document.body.classList.toggle('mobile-landscape-video', mobileLandscapeVideoActive());
});
screen.orientation?.addEventListener?.('change', handleMobileViewportChange);
document.addEventListener('keydown', e => {
  if (isTyping(e)) {
    if (e.key === 'Escape') {
      if (state.editingTagOriginal && !tagsInput.value.trim()) state.searchTags.push(state.editingTagOriginal);
      state.editingTagOriginal = null;
      renderSearchChips();
      tagsInput.blur(); avoidInput.blur(); closePanels(); updateChrome();
    }
    return;
  }
  if (e.key.toLowerCase() === 'q') { e.preventDefault(); window.location.href = 'https://youtube.com'; return; }
  if (e.key === 'Control' && !e.repeat) { e.preventDefault(); state.savedMode ? leaveSaved() : void enterSaved(); return; }
  if (e.key === ' ' && activeVideo()) { e.preventDefault(); toggleVideoPlayback(); return; }
  const key = e.key.toLowerCase();
  if (e.key === 'ArrowLeft' || key === 'a') { e.preventDefault(); move(-1); }
  else if (e.key === 'ArrowRight' || key === 'd') { e.preventDefault(); move(1); }
  else if (e.key === 'ArrowDown' || key === 's') { e.preventDefault(); downloadCurrent(); }
  else if (e.key === 'ArrowUp' || key === 'w') { e.preventDefault(); if (state.savedMode) beginSaveHold(); else toggleSaved(); }
  else if (e.key === ' ') { e.preventDefault(); activeVideo() ? toggleVideoPlayback() : move(1); }
  else if (key === 'f') { e.preventDefault(); $('fullscreen').click(); }
  else if (key === 'b') { e.preventDefault(); toggleBlur(); }
  else if (key === 'h') { e.preventDefault(); void returnToLanding(); }
  else if (key === 'l') { e.preventDefault(); toggleSlideshowQuick(); }
  else if (key === 't') { e.preventDefault(); const panel = $('tag-panel'); panel.classList.contains('open') ? closePanels() : (openPanel(panel), renderTags()); }
  else if (e.key === '/') { e.preventDefault(); setUIVisible(); updateProximity(0, 0); tagsInput.focus(); }
  else if (e.key === '0') { e.preventDefault(); resetZoom(); } else if (e.key === '+') { e.preventDefault(); setZoom(state.zoom + 0.25); } else if (e.key === '-') { e.preventDefault(); setZoom(state.zoom - 0.25); }
  else if (e.key === 'Escape') { closePanels(); setUIVisible(); }
});
document.addEventListener('keyup', e => {
  if (e.key === 'ArrowUp' || e.key.toLowerCase() === 'w') cancelSaveHold();
});
window.addEventListener('storage', e => { if (e.key === GLOBAL_SETTINGS_KEY || e.key?.startsWith(`${STORAGE_PREFIX}.`)) { renderPinnedSearches(); updateChrome(); } });

if ('ResizeObserver' in window) {
  localFilenameResizeObserver = new ResizeObserver(() => syncToastOffset());
  localFilenameResizeObserver.observe($('local-filename'));
}
window.addEventListener('resize', syncToastOffset, { passive: true });

tagsInput.addEventListener('keydown', e => {
  if (e.key === 'Enter') {
    const raw = tagsInput.value.trim();
    if (state.source === 'local') {
      e.preventDefault(); $('search').requestSubmit(); return;
    }
    if (!raw) {
      e.preventDefault(); $('search').requestSubmit(); return;
    }
    e.preventDefault();
    commitTagEntry();
    setUIVisible();
    return;
  }
  if (state.source === 'local') return;
  if (e.key === ',' || e.key === ';') { e.preventDefault(); commitTagEntry(); setUIVisible(); }
  else if (e.key === 'Backspace' && !tagsInput.value && state.searchTags.length) { e.preventDefault(); state.searchTags.pop(); renderSearchChips(); }
});
tagsInput.addEventListener('input', () => {
  if (state.source === 'local') { updateChrome(); return; }
  if (/[,;\n]/.test(tagsInput.value)) commitTagEntry();
  updateChrome();
});
tagChips.addEventListener('click', e => e.stopPropagation());

window.addEventListener('pagehide', () => {
  if (state.savedRightHoldTimer) clearTimeout(state.savedRightHoldTimer);
  state.savedRightHoldTimer = null;
  state.savedRightHoldActive = false;
  stopFaviconSpinner();
  if (searchPostHoldCleanup) searchPostHoldCleanup();
  if (slideshowLongPressCleanup) slideshowLongPressCleanup();
  if (removeFullscreenSync) removeFullscreenSync();
  clearTimeout(state.uiTimer); clearTimeout(state.cursorTimer); clearTimeout(state.statusTimer); clearTimeout(state.saveHoldTimer); clearTimeout(state.slideshowTimer); resetSavedDeleteHold();
  stopLocalIndexPolling(); stopBatchPoll(); cancelScheduledPrefetch(); dismissSearchLoadingToast();
  for (const timer of progressiveLoadTimers) clearTimeout(timer);
  progressiveLoadTimers.clear();
  for (const timer of transientUiTimers) clearTimeout(timer);
  transientUiTimers.clear();
  teardownViewerMedia(); toast.dispose(); downloadToast.dispose();
  if (localFilenameResizeObserver) { try { localFilenameResizeObserver.disconnect(); } catch {} localFilenameResizeObserver = null; }
  if (!state.token || state.source !== 'local') return;
  try { fetch(api('/api/local/logout'), { method:'POST', credentials:'same-origin', headers:{'X-Veil-Media-Token':state.token}, keepalive:true }); } catch {}
});

tagsInput.value = '';
state.searchTags = [];
loadPersistentBlur();
renderAvoidChips();
for (const v of videos) { v.volume = globalVideoVolume; v.muted = globalVideoVolume === 0; }
renderSearchChips();
updateProximity(-1, -1);
if (isMobileTouchUI()) syncMobileTouchMode(); else setUIVisible();
void (async () => {
  const ok = await (bootstrapPromise || (bootstrapPromise = bootstrap()));
  if (ok) showLanding();
  else { landing.hidden = false; $('topbar').hidden = true; viewer.hidden = true; }
})();
})();
