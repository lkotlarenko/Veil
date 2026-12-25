/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people can do with a file that a page just made: save it on this device, put it into another addon, or open
// it there. Until then, the file is only in the browser.

import { api, upload } from '../kit/api.js';
import { saveFile } from '../kit/clipboard.js';
import { toast } from '../kit/dialog.js';
import { explain } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { chooseReceiver, receivers } from './send-to.js';

/**
 * @param {{ name: string, kind: string, content: Blob }} file ``kind`` is one of core/media_types.py
 * @param {{ addons: import('./send-to.js').AddonInfo[], self: string, open: (id: string, files: import('./send-to.js').InputFile[]) => void, note?: string }} options ``note`` stands above the choices
 * @returns {Promise<boolean>} whether something was done with it
 */
export async function shareFile({ name, kind, content }, { addons, self, open, note }) {
  let saved = false;
  try {
    const send = async () => /** @type {import('./send-to.js').InputFile} */ ((await upload('/api/files/upload', new File([content], name), () => {}, new AbortController().signal)).file);
    /** @type {{ keepers: { id: string, name: string }[] }} */
    const { keepers } = await api('/api/files');
    /** @type {{ id: string, name: string } | null} */
    let keeper = null;
    const shown = { ref: '', name, kind, size: content.size, thumb: '' };
    const chosen = await chooseReceiver(receivers(addons, [shown], self), [shown], [
      { icon: 'download', action: t('Save on this device'), description: name, run: () => { saveFile(name, content); saved = true; } },
      ...keepers.filter(({ id }) => id !== self).map(item => ({ icon: 'inbox', action: t`Save in ${item.name}`, description: t('It stays there until you delete it.'), run: () => { keeper = item; } })),
    ], note);
    const target = /** @type {{ id: string, name: string } | null} */ (keeper);
    if (target) {
      const { ref } = await send();
      const kept = await api('/api/files/keep', { ref, keeper: target.id });
      await api('/api/files/remove', { ref });
      toast(t`Saved as “${kept.name}” in ${target.name}.`);
    } else if (chosen) open(chosen.id, [await send()]);
    return saved || Boolean(target || chosen);
  } catch (error) { toast(explain(error), { problem: true }); return false; }
}
