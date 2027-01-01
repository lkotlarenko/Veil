/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The program of the example. Veil starts it for one question at a time, without access to files, the internet
// or other programs. ``veil`` is all it has. A real addon only needs a backend for work that a page cannot do.

const PIECE = 4 * 1024 ** 2;
const ADD = 'INSERT INTO texts (name, words, letters, counted) VALUES (?, ?, ?, ?)';

/** @param {string} text @param {number} speed */
function count(text, speed) {
  const words = text.match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu) || [];
  return { words: words.length, letters: [...text].length, minutes: Math.ceil(words.length / speed) };
}

/**
 * Say everywhere that something changed. Veil keeps what it gets here, and shows it on the homepage, in the search and in calendars
 * without starting this program again.
 */
async function tellEverybody(veil, news = null) {
  const newest = await veil.db.all('SELECT id, name, words, counted FROM texts ORDER BY id DESC LIMIT 1000');
  await veil.search.set(newest.map(({ id, name, words }) => ({ title: name, text: `${words} words`, path: `text/${id}` })));
  await veil.dates.set('counted', newest.map(({ id, name, counted }) => ({ title: name, day: counted.slice(0, 10), path: `text/${id}` })));
  const { texts, words } = await veil.db.get('SELECT COUNT(*) AS texts, COALESCE(SUM(words), 0) AS words FROM texts');
  await veil.widget('total', texts ? { value: `${words} words`, text: `in ${texts} ${texts === 1 ? 'text' : 'texts'}` } : null);
  await veil.tellPages(news);
}

export default {
  /** Short questions of the page: ``host.run('count', { text })``. */
  routes: {
    async count({ text }, veil) {
      if (typeof text !== 'string') throw new Error('There is no text.');
      const found = count(text, veil.settings.speed);
      if (found.words) {
        const name = text.trim().replace(/\s+/g, ' ').slice(0, 60);
        await veil.db.run(ADD, [name, found.words, found.letters, new Date().toISOString()]);
        await veil.measures.add('words', found.words);
        await tellEverybody(veil);
      }
      return found;
    },
    async forget({ id }, veil) {
      await veil.db.run('DELETE FROM texts WHERE id = ?', [id]);
      await veil.sharing.remove(`text-${id}`);  // Nobody sees it any more.
      await tellEverybody(veil);
    },
  },
  /** What a language model can use in a chat, if somebody switched it on and allows it. */
  tools: {
    async count_words({ text }, veil) {
      const { words, letters, minutes } = count(text, veil.settings.speed);
      return `${words} words, ${letters} letters, about ${minutes} minutes to read.`;
    },
  },
  /** Work that takes longer: ``host.startTask('report', { files })``. It shows its progress and can make one file. */
  tasks: {
    async report(_data, veil) {
      const files = veil.files.list();
      let table = 'File,Words,Letters,Minutes\n';
      let words = 0;
      for (const [index, file] of files.entries()) {
        await veil.progress({ done: index, total: files.length, text: file.name });
        let text = '';
        const decoder = new TextDecoder();
        for (let at = 0; at < file.size; at += PIECE) text += decoder.decode((await veil.files.read(file.ref, at, PIECE)).bytes, { stream: true });
        const found = count(text, veil.settings.speed);
        words += found.words;
        table += `"${file.name.replaceAll('"', '""')}",${found.words},${found.letters},${found.minutes}\n`;
        // Every finished file shows up at once, on this device and on all others.
        await veil.db.run(ADD, [file.name, found.words, found.letters, new Date().toISOString()]);
        await tellEverybody(veil, { counted: file.name });
      }
      await veil.write('words.csv', table);
      // Its own copy. Other addons can use it, because this addon offers its files of the kind text.
      await veil.library.add('words.csv', table);
      if (words) await veil.measures.add('words', words);
      await veil.badge('New');
      // It is only heard by people who left the page. Each of them decides in the settings whether they want that.
      await veil.notify({ topic: 'report', key: 'report', title: 'The report is ready', text: `${words} words in ${files.length} ${files.length === 1 ? 'file' : 'files'}` });
      await veil.tellPages();
      return { files: files.length, words };
    },
  },
};
