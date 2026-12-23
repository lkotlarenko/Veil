/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The program of the example. Veil starts it for one question at a time, without access to files, the internet
// or other programs. ``veil`` is all it has. A real addon only needs a backend for work that a page cannot do.

/** @param {string} text @param {number} speed */
function count(text, speed) {
  const words = text.match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu) || [];
  return { words: words.length, letters: [...text].length, minutes: Math.ceil(words.length / speed) };
}

export default {
  /** Short questions of the page: ``host.run('count', { text })``. */
  routes: {
    async count({ text }, veil) {
      if (typeof text !== 'string') throw new Error('There is no text.');
      const found = count(text, veil.settings.speed);
      await veil.store.set('last', found);
      return found;
    },
  },
  /** Work that takes longer: ``host.startTask('report', { files })``. It shows its progress and can make one file. */
  tasks: {
    async report(_data, veil) {
      const files = veil.files.list();
      let words = 0;
      for (const [index, file] of files.entries()) {
        await veil.progress({ done: index, total: files.length, text: file.name });
        let text = '';
        const decoder = new TextDecoder();
        for (let at = 0; at < file.size; at += 4 * 1024 ** 2) {
          const { bytes } = await veil.files.read(file.ref, at, 4 * 1024 ** 2);
          text += decoder.decode(bytes, { stream: true });
        }
        const found = count(text, veil.settings.speed);
        words += found.words;
        await veil.write('words.csv', `${index ? '' : 'File,Words,Letters,Minutes\n'}"${file.name.replaceAll('"', '""')}",${found.words},${found.letters},${found.minutes}\n`);
      }
      return { files: files.length, words };
    },
  },
};
