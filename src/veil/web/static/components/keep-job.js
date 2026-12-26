/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Puts the finished file of a task into another addon, such as the Gallery or Drop.

import { api, VeilError } from '../kit/api.js';
import { choose } from '../kit/choose.js';
import { toast } from '../kit/dialog.js';
import { t } from '../kit/i18n.js';
import { kindOf } from '../kit/kinds.js';
import { keepersFor } from './send-to.js';

/**
 * The addon needs the route ``keep``, which calls ``AddonContext.keep_result``.
 * @param {string} base the address of the addon @param {{ id: string, file?: string }} job @returns {Promise<boolean>} whether it was done
 */
export async function keepJob(base, job) {
  const keepers = await keepersFor([{ kind: kindOf(job.file || '') }]);
  if (!keepers.length) throw new VeilError(t('There is no addon that takes files. Switch one on in the settings, such as the Gallery.'), '');
  const keeper = await choose(t('Where should the file go?'), keepers.map(item => ({ value: item.id, label: item.name })));
  if (!keeper) return false;
  const { name } = await api(`${base}keep`, { job: job.id, keeper });
  toast(t`Saved as “${name}”.`);
  return true;
}
