/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Buttons that lead to places in Veil. Only places that Veil itself told the model count, so nothing invented becomes a button.

/** @typedef {import('./types.js').Step} Step @typedef {{ title: string, path: string }} Place */

const GUIDES = new Set(['veil_find_place', 'veil_list_tools']);
const TOLD = /^- \[([^\]\n]{1,200})\]\(#\/([\w~%.\/-]{1,300})\)/gm;
const LINK = /\[([^\]\n]{1,200})\]\(\s*<?#?\/?([\w~%.\/-]{1,300})>?\s*\)/g;
const MOST = 4;

/** What Veil told for an answer. @param {Step[]} steps @returns {Map<string, string>} the title for each path */
export const placesIn = steps => new Map(steps.filter(step => GUIDES.has(step.tool) && step.state === 'succeeded').flatMap(step => [...step.answer.matchAll(TOLD)].map(([, title, path]) => /** @type {const} */ ([path, title]))));

/** The words of an answer without links to places, which become buttons. @param {string} text @param {Map<string, string>} known */
export const withoutPlaces = (text, known) => (known.size ? text.replace(LINK, (whole, title, path) => (known.has(path) || whole.includes('#/') ? `**${title}**` : whole)) : text);

/** The buttons for an answer: what the model named, or else the best place that was found. @param {string} text @param {Map<string, string>} known @returns {Place[]} */
export function placesFor(text, known) {
  const named = [...new Set([...text.matchAll(/#\/([\w~%./-]{1,300})/g)].map(([, path]) => path.replace(/[.\/]+$/, '')))].filter(path => known.has(path));
  return (named.length ? named : [...known.keys()].slice(0, 1)).slice(0, MOST).map(path => ({ path, title: known.get(path) || path }));
}
