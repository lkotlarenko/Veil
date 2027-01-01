/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Making and changing one character. What everybody needs is there at once, and the rest waits below.

import { speedText } from './aloud.js';
import { t } from '../../kit/i18n.js';
import { chooseModel, modelOf } from './choice.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Character} Character @typedef {import('./types.js').Overview} Overview */

const LONG = 100000;
const MOST = 50; // First messages.

/** The portrait of somebody, or a sign instead of it. @param {Host} host @param {{ name: string, picture: string } | null} who @param {string} [size] */
export function portrait(host, who, size = '') {
  const { h, icon } = host;
  return h('span', { class: `chat-portrait ${size}`, 'aria-hidden': 'true' }, who?.picture ? h('img', { class: 'private', src: who.picture, alt: '', loading: 'lazy' }) : icon('drama'));
}

/** Let somebody choose a picture, paste one or drop it. @param {Host} host @returns {Promise<{ id: string, picture: string } | undefined>} */
async function choosePicture(host) {
  const { h, button, fill } = host;
  /** @type {{ id: string, picture: string } | undefined} */
  let found;
  const note = h('p', { class: 'soft', role: 'status' });
  const picker = host.fileField({ kinds: ['image'], most: 1, changed: files => { if (files.length) void take(files[0].ref); } });
  /** @param {string} ref */
  const take = async ref => {
    fill(note, h('span', { class: 'spinner' }), ' ', t('The picture is being prepared…'));
    try {
      const { job } = await host.api('attach', { files: [ref] });
      const end = host.watchJob(job, now => {
        if (!['succeeded', 'failed', 'cancelled'].includes(now.state)) return;
        end();
        if (now.state !== 'succeeded') { fill(note, now.error || t('The picture could not be read.')); return; }
        [found] = /** @type {any} */ (now.result).files;
        dialog.close();
      });
    } catch (error) { fill(note, host.explain(error)); }
  };
  const dialog = host.openDialog({ title: t('Choose a portrait'), content: [picker.element, note], foot: [button({ label: t('Cancel'), onClick: () => dialog.close() })] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return found;
}

/**
 * @param {Host} host @param {() => Overview} about @param {number | null} id nothing for a new one
 * @returns {Promise<number | undefined>} the character, if it was kept
 */
export async function editCharacter(host, about, id) {
  const { h, button, fill, icon } = host;
  /** @type {Partial<Character>} */
  let was = {};
  if (id && !await host.attempt(async () => { was = (await host.api(`character?${new URLSearchParams({ id: String(id) })}`)).character; })) return undefined;
  /** @type {number | undefined} */
  let kept;
  let { picture = '', model = '' } = was;
  /** Nothing if the portrait stays as it is. @type {string | undefined} */
  let chosen;

  /** @param {string} label @param {string | undefined} value @param {string} help @param {number} rows @param {Record<string, unknown>} [more] */
  const long = (label, value, help, rows, more = {}) => host.textField({ label, help, value: value || '', multiline: true, rows, maxLength: LONG, spellcheck: true, autocapitalize: 'sentences', ...more });
  const name = host.textField({ label: t('Name'), value: was.name || '', maxLength: 80, first: true, autocapitalize: 'words' });
  const tagline = host.textField({ label: t('In one sentence'), help: t('You see it in the list of characters.'), value: was.tagline || '', maxLength: 300, spellcheck: true, autocapitalize: 'sentences' });
  const fields = {
    personality: long(t('Personality and background'), was.personality, t('Who the character is, how it talks, and what matters to it.'), 6),
    scenario: long(t('Where the story begins'), was.scenario, t('You can leave this empty.'), 3),
  };
  const more = {
    examples: long(t('Examples of how it talks'), was.examples, t('A few lines of a conversation. They show the model the tone.'), 4),
    notes: long(t('Your notes'), was.notes, t('Only for you. The model does not get them.'), 2),
    prompt: long(t('Own rules for the model'), was.prompt, t('They replace the usual ones of Veil for playing a role. {{original}} stands for those.'), 3),
    reminder: long(t('A last reminder'), was.reminder, t('The model is told this at the end of all rules.'), 2),
  };
  const tags = host.textField({ label: t('Tags'), help: t('Separate them with commas.'), value: (was.tags || []).join(', '), maxLength: 2000 });
  const temperature = host.textField({ label: t('Temperature'), help: t('From 0 to 2. Low numbers give sober answers, high ones surprising answers.'), type: 'number', inputMode: 'decimal', min: 0, max: 2, step: 0.1, placeholder: t('Automatic'), value: String(was.temperature ?? '') });

  const face = h('div', { class: 'chat-face' });
  const drawFace = () => fill(face, portrait(host, { name: '', picture }, 'large'), h('div', { class: 'row' },
    button({ label: picture ? t('Change the portrait') : t('Add a portrait'), icon: 'image-plus', onClick: async () => { const found = await choosePicture(host); if (found) { chosen = found.id; picture = found.picture; drawFace(); } face.querySelector('button')?.focus(); } }),
    picture && button({ label: t('Remove the portrait'), icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { chosen = ''; picture = ''; drawFace(); face.querySelector('button')?.focus(); } })));

  const greetings = h('div', { class: 'stack fill' });
  /** @type {string[]} */
  let lines = was.greetings?.length ? [...was.greetings] : [''];
  const areas = () => /** @type {HTMLTextAreaElement[]} */ ([...greetings.querySelectorAll('textarea')]);
  const drawGreetings = () => fill(greetings, lines.map((line, index) => {
    const field = long(index ? t`Another beginning (${index + 1})` : t('First message'), line, index ? '' : t('The character opens every new chat with it.'), 3);
    return h('div', { class: 'stack stack-tight fill' }, field.element, lines.length > 1 && button({ label: t('Remove'), about: index ? t`Another beginning (${index + 1})` : t('First message'), icon: 'x', kind: 'quiet', onClick: () => { lines = areas().map(area => area.value).filter((_, at) => at !== index); drawGreetings(); areas()[Math.min(index, lines.length - 1)].focus(); } }));
  }), lines.length < MOST && button({ label: t('Add another beginning'), icon: 'plus', kind: 'quiet', onClick: () => { lines = [...areas().map(area => area.value), '']; drawGreetings(); areas().at(-1)?.focus(); } }));

  const which = h('div', { class: 'row' });
  const drawModel = () => {
    const found = modelOf(model, about().models);
    fill(which, h('p', { class: 'grow' }, icon(found?.icon || 'brain'), ' ', model ? found?.name || t('This model is not here at the moment.') : t('The model that you use otherwise')),
      button({ label: t('Choose a model'), onClick: async () => { const next = await chooseModel(host, about().models, model); if (next) { model = next; drawModel(); } which.querySelector('button')?.focus(); } }),
      model && button({ label: t('No own model'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { model = ''; drawModel(); which.querySelector('button')?.focus(); } }));
  };
  let voice = { voice: was.voice || '', speed: was.voice_speed || 0 };
  const sound = h('div', { class: 'row' });
  const drawVoice = async () => {
    const own = !!voice.voice || !!voice.speed;
    const name = voice.voice ? await host.voices().then(({ voiceName }) => voiceName(voice.voice)).catch(() => '') : own ? t('The best one for the language') : t('The voice that you use otherwise');
    const inside = sound.contains(document.activeElement);
    fill(sound, h('p', { class: 'grow any-name' }, host.icon('mic-vocal'), ' ', name, voice.speed ? ` · ${speedText(voice.speed)}` : ''),
      button({ label: t('Choose a voice'), onClick: async () => {
        await host.attempt(async () => { const { chooseVoice } = await host.voices(); voice = await chooseVoice({ ...voice, owner: host.isOwner }) || voice; });
        await drawVoice();
        sound.querySelector('button')?.focus();
      } }),
      own && button({ label: t('No own voice'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { voice = { voice: '', speed: 0 }; void drawVoice(); } }));
    if (inside) sound.querySelector('button')?.focus();
  };
  const problem = h('p', { class: 'problem', role: 'alert' });
  const save = async () => {
    if (!name.input.value.trim()) { fill(problem, t('Give the character a name.')); name.input.focus(); return; }
    const value = (/** @type {{ input: { value: string } }} */ field) => field.input.value;
    const words = Object.fromEntries(Object.entries({ ...fields, ...more }).map(([key, field]) => [key, value(field)]));
    try {
      const reply = await host.api('character', { ...(id ? { id } : {}), ...words, name: value(name), tagline: value(tagline), greetings: areas().map(area => area.value).filter(text => text.trim()),
        tags: value(tags).split(',').map(tag => tag.trim()).filter(Boolean), model, voice: voice.voice, voice_speed: voice.speed, temperature: value(temperature).trim() === '' ? null : Number(value(temperature)), ...(chosen === undefined ? {} : { portrait: chosen }) });
      kept = reply.id;
      dialog.close();
    } catch (error) { fill(problem, host.explain(error)); }
  };
  const form = h('form', { class: 'stack fill', id: 'chat-character', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void save(); } } },
    face, name.element, tagline.element, fields.personality.element, fields.scenario.element, greetings,
    h('p', { class: 'soft small' }, t('Write {{char}} for the name of the character, and {{user}} for yours. Veil fills them in.')),
    h('details', { class: 'chat-more' }, h('summary', {}, t('More details')), h('div', { class: 'stack fill chat-advanced' },
      more.examples.element, tags.element, more.notes.element, more.prompt.element, more.reminder.element,
      h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('Model for this character')), which), h('div', { class: 'stack stack-tight fill' }, h('h3', {}, t('Voice of this character')), sound), temperature.element)), problem);
  const dialog = host.openDialog({ title: id ? t`Change ${was.name || ''}` : t('New character'), content: [form], className: 'large',
    foot: [button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', onClick: () => { void save(); } })] });
  dialog.body.classList.add('fill');
  drawFace();
  drawGreetings();
  drawModel();
  void drawVoice();
  name.input.focus();
  await dialog.closed;
  return kept;
}
