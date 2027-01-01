/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Kinds of files, and the endings of their names. The same as in core/media_types.py.

/** @type {Record<string, string[]>} */
export const ENDINGS = {
  image: ['.jpg', '.jpeg', '.png', '.apng', '.gif', '.webp', '.bmp', '.avif', '.heic', '.heif'], video: ['.mp4', '.m4v', '.mov', '.mkv', '.webm', '.avi'],
  audio: ['.mp3', '.m4a', '.aac', '.flac', '.wav', '.ogg', '.opus'], text: ['.txt', '.md', '.csv', '.tsv', '.json', '.log'], deck: ['.apkg', '.colpkg'],
  book: ['.cbz', '.pdf'], ebook: ['.epub', '.fb2', '.mobi', '.azw', '.azw3', '.prc', '.fb2.zip'], document: ['.docx', '.odt', '.html', '.htm'], table: ['.xlsx'], backup: ['.aib'], subtitle: ['.srt', '.vtt', '.ass', '.ssa'], addon: ['.veiladdon'], calendar: ['.ics', '.ical'],
  code: ['.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.css', '.scss', '.java', '.kt', '.c', '.h', '.cpp', '.hpp', '.cs', '.go', '.rs', '.rb', '.php', '.swift', '.lua', '.pl', '.r', '.dart', '.sh', '.fish', '.ps1', '.bat', '.sql', '.yaml', '.yml', '.toml', '.ini', '.conf', '.tex', '.vue', '.svelte', '.diff', '.patch'],
};

/** The kind of a file, or an empty text. @param {string} name */
export const kindOf = name => Object.keys(ENDINGS).find(kind => ENDINGS[kind].some(ending => name.toLowerCase().endsWith(ending))) || '';

/** The endings of a kind that are wanted. ``endings`` only limits kinds that it names. @param {string} kind @param {string[]} endings */
const wanted = (kind, endings) => {
  const own = endings.filter(ending => ENDINGS[kind]?.includes(ending));
  return own.length ? own : ENDINGS[kind] || [];
};

/** What a field for files of this device accepts. @param {string[]} kinds @param {string[]} [endings] */
export const accepted = (kinds, endings = []) => kinds.flatMap(kind => wanted(kind, endings)).join(',');

/**
 * Whether a file can be used. Without a name, only its kind counts.
 * @param {{ kind: string, name?: string }} file @param {string[]} kinds @param {string[]} [endings]
 */
export function fits({ kind, name }, kinds, endings = []) {
  if (!kinds.includes(kind)) return false;
  const limited = endings.some(ending => ENDINGS[kind]?.includes(ending));
  return !limited || name === undefined || wanted(kind, endings).some(ending => name.toLowerCase().endsWith(ending));
}
