/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Addons by other people: allow them, find some, install, update and uninstall them.

import { jobCard, jobProblem } from '../components/job-card.js';
import { api, upload } from '../kit/api.js';
import { choose } from '../kit/choose.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished, jobs } from '../kit/events.js';
import { settingsForm, switchField, textField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';
import { confirmInstall, factsOf } from './stranger.js';

/**
 * @typedef {import('./stranger.js').Offer} Offer
 * @typedef {import('./stranger.js').Facts & { trouble: string }} Installed
 * @typedef {{ allowed: boolean, installed: Installed[], repositories: { url: string, name: string, address: string }[],
 *   kept: { id: string, name: string }[], jobs: import('../kit/events.js').Job[] }} Community
 */

/**
 * @param {{ list: () => import('./settings-addons.js').AddonList, reload: () => Promise<unknown>, changed: (addon: import('./host.js').AddonInfo) => void }} shell
 */
export function communitySection(shell) {
  /** @type {Community | null} */
  let now = null;
  /** @type {Offer[] | null} */
  let offers = null;
  /** @type {string[]} */
  let problems = [];
  const body = h('div', { class: 'stack fill' });
  const progress = h('div', { class: 'stack fill' });
  const installedList = h('ul', { class: 'stack fill' });
  const offerList = h('div', { class: 'stack fill', role: 'status' });
  const kept = h('div', { class: 'stack fill' });
  const repositories = h('ul', { class: 'list' });
  const allow = switchField({ label: t('Allow addons by other people'), checked: false, help: t('They run locked in: they cannot see your files, your passwords or the rest of Veil. They can still misuse what you hand to them, so only install those that you trust.'),
    onChange: allowed => { void attempt(async () => {
      try { use(await api('/api/community/allow', { allowed })); } finally { allow.input.checked = !!now?.allowed; }
      await shell.reload();
      toast(allowed ? t('Allowed. Add a repository to find some.') : t('Addons by other people are off. They stay installed, and their data stays.'));
    }); } });
  allow.input.dataset.community = 'allow';

  /** Show a new state and keep the focus. @param {Community} next */
  function use(next) {
    now = next;
    const id = /** @type {HTMLElement | null} */ (document.activeElement)?.dataset.community;
    const inside = body.contains(document.activeElement);
    allow.input.checked = next.allowed;
    body.hidden = !next.allowed;
    const open = [...installedList.querySelectorAll('details[open]')].map(item => /** @type {HTMLElement} */ (item).dataset.addon);
    fill(installedList, next.installed.map(installedCard));
    for (const item of installedList.querySelectorAll('details')) item.open = open.includes(item.dataset.addon);
    fill(repositories, next.repositories.map(item => h('li', {}, icon('blocks'), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, h('strong', {}, item.name)), h('p', { class: 'soft small any-name' }, item.address)),
      button({ label: t`Remove the repository ${item.name}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { void attempt(async () => {
        if (!await ask({ title: t`Remove “${item.name}”?`, text: t('Addons that came from there stay installed, but get no more updates.'), confirm: t('Remove') })) return;
        offers = null;
        use(await api('/api/community/repositories/remove', { url: item.url }));
        drawOffers();
      }); } }))));
    fill(kept, next.kept.length > 0 && h('h3', {}, t('Saved data of removed addons')), next.kept.length > 0 && h('ul', { class: 'list' }, next.kept.map(item => h('li', {}, h('p', { class: 'grow any-name' }, item.name),
      button({ label: t('Delete'), icon: 'trash', kind: 'quiet', onClick: () => { void attempt(async () => {
        if (await ask({ title: t`Delete the data of “${item.name}”?`, text: t('Its settings and everything it had saved are deleted. This cannot be undone.'), confirm: t('Delete') })) use(await api('/api/community/forget', { addon: item.id }));
      }); } })))));
    const running = next.jobs[0];
    if (running && !progress.childElementCount) follow(running);
    if (inside && !body.contains(document.activeElement)) /** @type {HTMLElement | null} */ (id && body.querySelector(`[data-community="${CSS.escape(id)}"]`) || body.querySelector('button, input'))?.focus();
  }

  /** @param {Installed} item */
  function installedCard(item) {
    const { all, addons } = shell.list();
    const known = all.find(addon => addon.id === item.id);
    const addon = addons.find(entry => entry.id === item.id);
    const control = known && switchField({ label: item.name, help: item.description, checked: known.enabled, onChange: enabled => { void attempt(async () => {
      const working = [...jobs.values()].some(job => job.addon === item.id && !isFinished(job));
      try {
        if (!enabled && working && !await ask({ title: t`Switch off ${item.name}?`, text: t('It is still working on something. That work is cancelled.'), confirm: t('Switch off') })) return;
        await api('/api/addons/switch', { addon: item.id, enabled });
      } finally { await shell.reload(); }
    }); } });
    if (control) control.input.dataset.community = item.id;
    return h('li', { class: 'card stack fill', data: { addon: item.id } }, h('div', { class: 'row' }, icon(item.icon), h('div', { class: 'grow' }, control ? control.element : h('p', {}, h('strong', {}, item.name)))),
      h('p', { class: 'small soft' }, h('span', { class: 'badge' }, t('By others')), ` ${item.author} · ${item.version}`),
      item.trouble && h('div', { class: 'warning' }, icon('triangle-exclamation-point'), h('div', { class: 'grow' }, h('p', {}, h('strong', {}, t('Veil switched this addon off.')), ` ${item.trouble}`), h('p', { class: 'soft small' }, t('Nothing else is affected.')))),
      h('div', { class: 'row' }, item.trouble && button({ label: t('Try again'), about: item.name, onClick: () => { void attempt(async () => { try { use(await api('/api/community/retry', { addon: item.id })); } finally { await shell.reload(); } }); } }),
        button({ label: t('Details'), about: item.name, icon: 'info', onClick: () => { openDialog({ title: item.name, content: factsOf(item, true) }).body.classList.add('fill'); } }),
        button({ label: t('Uninstall'), about: item.name, icon: 'trash', kind: 'quiet', onClick: () => { void attempt(() => uninstall(item)); } })),
      addon && addon.settings.length > 0 && h('details', { data: { addon: item.id } }, h('summary', {}, t`Settings of ${item.name}`), settingsForm({ settings: addon.settings, values: addon.values, save: async values => {
        addon.values = (await api('/api/settings', { addon: addon.id, values })).values;
        shell.changed(addon);
        toast(t('Saved.'));
      } })));
  }

  /** @param {Installed} item */
  async function uninstall(item) {
    const answer = await choose(t`Uninstall “${item.name}”?`, [
      { value: 'no', label: t('Cancel'), icon: 'x' },
      { value: 'keep', label: t('Uninstall and keep its data'), note: t('If you install it again, its settings and data are still there.'), icon: 'inbox' },
      { value: 'delete', label: t('Uninstall and delete its data'), note: t('Its settings and everything it had saved are gone for good.'), icon: 'trash', danger: true },
    ]);
    if (!answer || answer === 'no') return;
    use(await api('/api/community/remove', { addon: item.id, keep_data: answer === 'keep' }));
    await shell.reload();
    if (offers) await look(false);
    toast(t`“${item.name}” is uninstalled.`);
  }

  function drawOffers() {
    if (!offers) { fill(offerList); return; }
    const shown = offers;
    fill(offerList, problems.map(text => h('p', { class: 'problem' }, text)), !shown.length && !problems.length && h('p', { class: 'soft' }, t('There are no addons in your repositories.')),
      shown.length > 0 && h('ul', { class: 'stack fill' }, shown.map(offer => h('li', { class: 'card stack fill' }, h('div', { class: 'row' }, icon(offer.icon), h('div', { class: 'grow' }, h('p', { class: 'any-name' }, h('strong', {}, offer.name)), h('p', { class: 'soft' }, offer.description))),
        h('p', { class: 'small soft any-name' }, `${offer.author} · ${offer.version} · ${offer.license}`),
        h('div', { class: 'row' }, offer.state === 'installed' ? h('span', { class: 'row' }, icon('circle-check'), t('Installed')) : offer.state === 'other' ? h('p', { class: 'soft small' }, t('An addon with the same id from another place is installed.'))
          : button({ label: offer.state === 'update' ? t`Update to ${offer.version}` : t('Install'), about: offer.name, icon: 'cloud-download', kind: 'primary', onClick: () => { void attempt(async () => {
            if (await confirmInstall(offer)) follow((await api('/api/community/install', { repository: offer.repository, addon: offer.id, sha256: offer.sha256 })).job);
          }); } }))))));
  }

  /** Ask the repositories what they have. @param {boolean} fresh */
  async function look(fresh) {
    if (!now?.repositories.length) { offers = null; drawOffers(); return; }
    if (!offers) fill(offerList, h('p', { class: 'soft row' }, icon('loader-circle', 'spinner'), t('Looking…')));
    try { ({ offers, problems } = await api('/api/community/offers', { fresh })); } catch (error) { offers = null; fill(offerList, h('p', { class: 'problem' }, explain(error))); return; }
    drawOffers();
  }

  /** @param {import('../kit/events.js').Job} job */
  function follow(job) {
    const card = jobCard(job, done => {
      if (done.state !== 'succeeded') return jobProblem(done, { label: 'OK', run: () => { fill(progress); } });
      queueMicrotask(() => { void attempt(async () => {
        fill(progress);
        await shell.reload();
        use(await api('/api/community'));
        if (offers) await look(false);
        toast(t`“${done.result.name}” is ready.`, { action: { label: t('Open'), run: () => { location.hash = `#/${done.result.addon}`; } } });
      }); });
      return [h('p', { class: 'row' }, icon('circle-check'), t('Ready.'))];
    });
    fill(progress, card.element);
    card.element.querySelector('button')?.focus();
  }

  const address = textField({ label: t('Address of a repository'), placeholder: 'https://github.com/name/repository', maxLength: 500, inputMode: 'url', help: t('The author of an addon tells you this address. Veil comes with none.') });
  address.input.dataset.community = 'address';
  const add = button({ label: t('Add'), icon: 'plus', type: 'submit', kind: 'primary' });
  const form = h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void attempt(async () => {
    add.disabled = true;
    try { use(await api('/api/community/repositories', { address: address.input.value })); } finally { add.disabled = false; }
    address.input.value = '';
    offers = null;
    await look(false);
  }); } } }, address.element, h('div', { class: 'row' }, add,
    button({ label: t('Look for addons and updates'), icon: 'search', onClick: () => { void look(true); } }), button({ label: t('Install from a file'), icon: 'folder-open', kind: 'quiet', onClick: () => input.click() })));
  const input = h('input', { type: 'file', accept: '.veiladdon', hidden: true, 'aria-label': t('Addon file'), on: { change: () => { const file = input.files?.[0]; input.value = ''; if (file) void attempt(() => fromFile(file)); } } });

  /** @param {File} file */
  async function fromFile(file) {
    const { ref } = (await upload('/api/files/upload', file, () => {}, new AbortController().signal)).file;
    const { addon } = await api('/api/community/file', { ref });
    if (await confirmInstall(addon)) follow((await api('/api/community/file/install', { ref, sha256: addon.sha256 })).job);
    else void api('/api/files/remove', { ref }).catch(() => {});
  }

  fill(body, progress, installedList, h('h3', {}, t('Find more')), form, input, offerList, h('h3', {}, t('Your repositories')), repositories, kept);
  body.hidden = true;
  const element = section(t('Addons by other people'), 'blocks', allow.element, body);
  element.id = 'community';
  return { element, load: async () => { use(await api('/api/community')); } };
}
