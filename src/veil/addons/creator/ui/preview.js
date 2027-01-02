/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The addon while it is made: the real one, in the same locked frame that an installed addon gets.

import { t } from '../../kit/i18n.js';
import { createInspector } from './inspector.js';

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View & { page: (path: string) => void, waits: (saving: boolean) => void, later: () => void }} */
export function createPreview(desk) {
  const { host, kit, state } = desk;
  const { h, fill, button } = host;
  /** @type {{ show: (path: string) => Promise<void> | void, end: () => void } | null} */
  let trial = null;
  let agreed = '';
  let path = '';
  let wide = false;
  /** @type {'light' | 'dark' | undefined} */
  let theme;
  /** @type {any} */
  let kind;
  let turn = 0;
  let timer = 0;
  let there = false;
  /** @type {any} */
  let addon = null;
  const place = h('div', { class: 'mk-screen' });
  const inspector = createInspector(desk, () => addon);
  const note = h('div', { role: 'status' });
  /** @param {string} label @param {[any, string, string][]} options @param {() => any} now @param {(value: any) => void} set */
  const choice = (label, options, now, set) => {
    const buttons = options.map(([value, icon, name]) => button({ label: name, icon, iconOnly: true, kind: 'quiet', pressed: now() === value, onClick: () => { set(value); buttons.forEach((item, index) => item.setAttribute('aria-pressed', String(options[index][0] === now()))); draw(); } }));
    return h('div', { class: 'row mk-tools', role: 'group', 'aria-label': label }, buttons);
  };
  const element = h('section', { class: 'mk-preview stack fill', 'aria-label': t('Preview') }, h('div', { class: 'row mk-bar' },
    choice(t('Size'), [[false, 'smartphone', t('Phone')], [true, 'monitor', t('Computer')]], () => wide, value => { wide = value; }),
    choice(t('Light or dark'), [[undefined, 'palette', t('Like Veil')], ['light', 'sun', t('Light')], ['dark', 'moon', t('Dark')]], () => theme, value => { theme = value; }),
    choice(t('Used with'), [[undefined, 'mouse-pointer-click', t('What you use now')], ['touch', 'hand', t('Fingers')], ['keyboard', 'keyboard', t('Keyboard')], ['gamepad', 'gamepad-2', t('Gamepad')]], () => kind, value => { kind = value; }),
    button({ label: t('Start again'), icon: 'refresh-cw', iconOnly: true, kind: 'quiet', onClick: () => { void start(); } }),
    button({ label: t('Empty what it saved'), icon: 'eraser', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => { await kit.change(() => host.api('stop', {})); await start(); host.toast(t('The preview begins empty again.')); }) })), note, place, inspector.element);

  /** A new draft is about to take the place of the old one, or it has. Whoever cannot see that hears it. */
  const busy = () => element.setAttribute('aria-busy', 'true');
  const settled = () => element.removeAttribute('aria-busy');
  const close = () => { trial?.end(); trial = null; fill(place); };
  function draw() {
    place.toggleAttribute('data-wide', wide);
    if (!addon) return;
    close();
    const root = h('div', { class: 'mk-page-root' });
    fill(place, root);
    const mine = turn;
    trial = kit.preview(root, addon, { theme, kind, moved: (/** @type {string} */ next) => { path = next; }, heard: inspector.heard });
    void Promise.resolve(trial?.show(path)).finally(() => { if (mine === turn) settled(); });
  }
  async function start() {
    clearTimeout(timer);
    const mine = turn += 1;
    busy();
    if (!state.allowed) {
      settled();
      fill(note);
      fill(place, host.emptyState({ icon: 'blocks', title: t('The preview needs one switch'), text: host.isOwner ? t('Allow addons by other people in the settings. What you make runs exactly like one of them: locked in.') : t('The owner of this Veil has to allow addons by other people first.'),
        action: host.isOwner ? { label: t('Open the settings'), run: () => { location.hash = '#/settings/addons'; } } : undefined }));
      return;
    }
    await desk.done();
    const { id } = desk.project().project;
    try {
      await kit.change(async () => {
        if (mine !== turn || !there) return;
        const answer = await host.api('try', { id, agreed });
        if (mine !== turn || !there) return;
        addon = answer.addon;
        fill(note);
        draw();
      });
      if (mine === turn && there) inspector.fresh();
    } catch (error) {
      if (mine !== turn || !there) return;
      settled();
      if (/** @type {any} */ (error).code !== 'ask') { fill(note, h('p', { class: 'problem' }, host.explain(error))); return; }
      fill(note, h('div', { class: 'row' }, h('p', { class: 'grow' }, t('Your addon can reach something outside of itself now. Look at it once before you go on.')), button({ label: t('Look at it'), kind: 'primary', onClick: () => host.attempt(async () => {
        const { addon: facts } = await host.api('check', { id, icons: kit.icons });
        agreed = facts ? await kit.agree(facts) : '';
        if (agreed) await start();
      }) })));
    }
  }
  return {
    element,
    show: () => { there = true; void start(); },
    hide: () => { there = false; turn += 1; settled(); clearTimeout(timer); addon = null; close(); },
    page: next => { path = next; if (trial) void trial.show(path); },
    /** What somebody just changed is being saved, or not any more. @param {boolean} saving */
    waits: saving => { if (!there) return; if (saving) busy(); else settled(); },
    later: () => { if (!there) return; busy(); clearTimeout(timer); timer = setTimeout(start, 500); },
  };
}
