/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What people read instead of the names in a design: for each part, each action and each thing that one can choose.

import { t } from '../../kit/i18n.js';

/** @typedef {{ icon: string, name: string, text: string }} Named */

/** @type {{ name: string, parts: string[] }[]} */
export const GROUPS = [
  { name: t('Words and pictures'), parts: ['heading', 'text', 'picture', 'line'] },
  { name: t('To fill in and press'), parts: ['button', 'input', 'form', 'quiz'] },
  { name: t('To show what is saved'), parts: ['list', 'table', 'number', 'chart', 'calendar', 'files', 'result'] },
  { name: t('To arrange other parts'), parts: ['card', 'row', 'fold'] },
  { name: t('For your own code'), parts: ['own'] },
];

/** @type {Record<string, Named>} */
export const PARTS = {
  heading: { icon: 'heading', name: t('Heading'), text: t('A title above the next parts.') },
  text: { icon: 'pilcrow', name: t('Text'), text: t('Words for people, also bold, with links and lists.') },
  picture: { icon: 'image', name: t('Picture'), text: t('A picture that comes with your addon.') },
  line: { icon: 'minus', name: t('Line'), text: t('Separates what is above from what is below.') },
  button: { icon: 'mouse-pointer-click', name: t('Button'), text: t('Does one thing, or several in a row.') },
  input: { icon: 'text-cursor-input', name: t('Field'), text: t('For a word, a number, a day, a choice, a switch or a slider.') },
  form: { icon: 'clipboard-list', name: t('Form'), text: t('All fields of a table, and a button that saves them.') },
  list: { icon: 'list', name: t('List'), text: t('What is in a table, below each other, with buttons.') },
  table: { icon: 'table', name: t('Table'), text: t('What is in a table, in rows and columns.') },
  number: { icon: 'sigma', name: t('Number'), text: t('How many there are, or a sum or an average.') },
  chart: { icon: 'chart-column', name: t('Chart'), text: t('Shows a table as columns, a line or bars.') },
  result: { icon: 'calculator', name: t('Result'), text: t('Works something out of the fields of the page, while somebody writes.') },
  calendar: { icon: 'calendar-days', name: t('Calendar'), text: t('A month with the entries of each day.') },
  quiz: { icon: 'graduation-cap', name: t('Questions to learn'), text: t('Asks what is due today. What somebody knows comes back later each time.') },
  files: { icon: 'files', name: t('Files'), text: t('Files that people give to your addon.') },
  card: { icon: 'square', name: t('Card'), text: t('A box with a title around other parts.') },
  row: { icon: 'columns-2', name: t('Side by side'), text: t('Puts other parts next to each other, where there is room.') },
  fold: { icon: 'chevron-down', name: t('To fold out'), text: t('Parts that only show when somebody wants them.') },
  own: { icon: 'code-xml', name: t('Own part'), text: t('A place that a function of yours fills.') },
};

/** @type {Record<string, Named>} */
export const ACTIONS = {
  add: { icon: 'plus', name: t('Save a new entry'), text: t('Puts what is in the fields into a table.') },
  update: { icon: 'pencil', name: t('Change this entry'), text: t('For a button next to an entry.') },
  delete: { icon: 'trash', name: t('Delete this entry'), text: t('For a button next to an entry.') },
  empty: { icon: 'eraser', name: t('Delete all entries'), text: t('Empties a table, after a question.') },
  set: { icon: 'text-cursor-input', name: t('Write into a field'), text: t('Changes what is in a field of the page.') },
  reshape: { icon: 'case-sensitive', name: t('Change a text'), text: t('Large or small letters, sorted lines, no doubles, and more.') },
  clear: { icon: 'rotate-ccw', name: t('Empty the fields'), text: t('Makes room for the next one.') },
  say: { icon: 'message-square', name: t('Show a message'), text: t('A short note at the edge of the page.') },
  ask: { icon: 'circle-question-mark', name: t('Ask first'), text: t('Only goes on if somebody says yes.') },
  go: { icon: 'arrow-right', name: t('Go to a page'), text: t('Opens another page of your addon.') },
  dialog: { icon: 'panel-top', name: t('Open a dialog'), text: t('Shows a page above this one.') },
  close: { icon: 'x', name: t('Close the dialog'), text: t('Goes back to what was below.') },
  copy: { icon: 'copy', name: t('Copy a text'), text: t('So that somebody can paste it elsewhere.') },
  share: { icon: 'share-2', name: t('Share a file'), text: t('Saves a table or a text, or hands it to another addon.') },
  notify: { icon: 'bell', name: t('Send a notification'), text: t('Also reaches people who are not looking. Each person switches the messages of your addon on in the settings.') },
  link: { icon: 'external-link', name: t('Open a website'), text: t('In a new tab, after a question.') },
  fetch: { icon: 'globe', name: t('Ask a website'), text: t('Loads something from one address, such as a price or a word.') },
  load: { icon: 'rss', name: t('Load a list'), text: t('Saves the new entries of a feed, or of a list in JSON, into a table.') },
  model: { icon: 'brain', name: t('Ask a language model'), text: t('The person chooses which one, and can say no.') },
  card: { icon: 'layers', name: t('Make a card for learning'), text: t('Puts a question and its answer into another addon.') },
  program: { icon: 'terminal', name: t('Ask the program'), text: t('Calls a function of the program of your addon.') },
  task: { icon: 'list-checks', name: t('Run a task'), text: t('For work that takes longer, with its progress.') },
  own: { icon: 'code-xml', name: t('My own code'), text: t('Calls a function that you wrote in index.js.') },
};

/** The names of what can be set. The more exact ones have the part or action before them. @type {Record<string, string | [string, string]>} */
export const LABELS = {
  text: t('Text'), title: t('Title'), label: t('Label'), icon: t('Icon'), look: t('Look'), actions: t('What it does'), name: [t('Name of the field'), t('Others use what is in it with this name in curly brackets, such as {word}.')],
  input: t('Kind'), help: t('Short help'), value: t('What is in it at first'), choices: [t('Choices'), t('One in each line.')], min: t('Smallest number'), max: t('Largest number'), step: t('Step'),
  table: t('Table'), details: t('Also show these fields'), sort: t('Sort by'), order: t('Order'), filter: t('Only show some'), most: t('How many at most'), search: t('With a search'),
  change: t('People can change entries'), remove: t('People can delete entries'), buttons: t('More buttons next to each entry'), empty: t('What it says while nothing is there'),
  of: t('What it shows'), field: t('Field'), unit: t('Unit'), by: t('Next to each other'), file: t('Picture'), about: [t('Description of the picture'), t('For people who cannot see it.')], kinds: t('Kinds of files'),
  take: [t('Other addons can send files here'), t('It then appears under “Save in Veil”.')], offer: [t('Other addons can use these files'), t('People find them wherever Veil lets them choose one.')],
  run: [t('Name of the function'), t('As it is written in the code.')], page: t('Page'), url: [t('Address'), t('Such as https://example.org/search?q={word}')], into: [t('Put it into this field'), ''],
  path: [t('Which part of the answer'), t('For answers in JSON, such as 0.name. Empty takes everything.')], entry: t('What goes into the fields'), front: t('Front'), back: t('Back'),
  speech: [t('Voice Input'), t('People can speak into it instead of typing. Veil listens, and the addon only gets the words.')], filters: [t('Choices above the list'), t('For fields of the kind Choice or Switch.')], tick: t('Tick off with'),
  formula: [t('Formula'), t('Such as {example}. You can use + - * / ( ) and round, min, max, abs, days, letters and words.').replace('{example}', 'round(weight / (height * height), 1)')], trend: [t('Small line by day'), t('Shows the last 30 days under the number.')],
  when: t('Only show it if'), from: t('Text in this field'), how: t('What to do'), key: [t('Recognise an entry by'), t('What is there already is not saved again.')], level: t('Level'), due: t('Next day'), day: t('Day'),
  system: [t('Instructions'), t('Who the model is and how it answers.')], asked: [t('Keep the question in'), t('With both fields, the model knows what was said before.')], answered: t('Keep the answer in'),
  'load.path': [t('Where the list is'), t('For answers in JSON, such as data.items. Empty for a feed.')], 'load.entry': t('What goes into the fields'), 'result.formula': [t('Formula'), t('Such as {example}. You can use + - * / ( ) and round, min, max, abs, days, letters and words.').replace('{example}', 'round(price * amount, 2)')],
  'list.look': t('Arrangement'), 'files.look': t('Arrangement'), 'calendar.title': t('Title of each entry'), 'model.table': t('Keep the talk in'),
  'list.title': t('Large in each row'), 'share.file': t('Name of the file'), 'share.text': t('Or a text instead of a table'), 'form.label': t('Text on the button'), 'go.page': t('Page'), 'ask.text': t('Question'),
};

/** @type {Record<string, string>} */
export const CHOICES = {
  plain: t('Usual'), primary: t('Most important'), quiet: t('Quiet'), danger: t('Dangerous'),
  text: t('Short text'), long: t('Long text'), number: t('Number'), date: t('Day'), switch: t('Switch'), choice: t('Choice'), slider: t('Slider'),
  down: t('Newest or largest first'), up: t('Oldest or smallest first'),
  count: t('How many'), sum: t('Sum'), average: t('Average'), highest: t('Highest'), lowest: t('Lowest'),
  streak: t('Days in a row'), formula: t('Worked out'),
  columns: t('Columns'), line: t('Line'), spark: t('Small line'), rows: t('Rows'), cards: t('Cards'), wide: t('Wide cards'), tiles: t('Tiles'),
  upper: t('CAPITAL LETTERS'), lower: t('small letters'), title: t('Each Word Large'), tidy: t('Take out spare spaces'), sort: t('Sort the lines'), unique: t('Take out double lines'), reverse: t('Turn the order of lines around'),
  filled: t('is filled in'), empty: t('is empty'),
  is: t('is'), not: t('is not'), more: t('is more than'), less: t('is less than'),
  image: t('Pictures'), video: t('Videos'), audio: t('Sounds'), deck: t('Cards for learning'), book: t('Books'), subtitle: t('Subtitles'),
};
export const KINDS = { image: t('Pictures'), video: t('Videos'), audio: t('Sounds'), text: t('Texts'), deck: t('Cards for learning'), book: t('Books'), subtitle: t('Subtitles') };

/** What a new part begins with. ``table`` is the first table, if there is one. @type {Record<string, (table: any) => Record<string, unknown>>} */
export const FRESH = {
  heading: () => ({ text: t('A heading') }), text: () => ({ text: t('Some text.') }), line: () => ({}), picture: () => ({ file: '', about: '' }),
  button: () => ({ label: t('Press me'), look: 'primary', actions: [{ do: 'say', text: t('Hello!') }] }), input: () => ({ name: 'word', label: t('Your text'), input: 'text' }),
  form: table => ({ table: table?.id || '' }), list: table => ({ table: table?.id || '', title: table?.fields[0].id || '', search: true }), table: table => ({ table: table?.id || '' }),
  number: table => ({ label: t('Entries'), table: table?.id || '', of: 'count' }),
  chart: table => ({ label: table?.label || t('Chart'), table: table?.id || '', by: (table?.fields.find((/** @type {any} */ field) => field.kind === 'date') || table?.fields.find((/** @type {any} */ field) => field.kind === 'choice') || table?.fields[0])?.id || '', of: 'count' }),
  result: () => ({ label: t('Result'), formula: '' }),
  calendar: table => ({ table: table?.id || '', day: table?.fields.find((/** @type {any} */ field) => field.kind === 'date')?.id || '', title: table?.fields[0].id || '' }),
  quiz: table => ({ table: table?.id || '', front: table?.fields[0].id || '', back: table?.fields[1]?.id || '', level: table?.fields.find((/** @type {any} */ field) => field.kind === 'number')?.id || '', due: table?.fields.find((/** @type {any} */ field) => field.kind === 'date')?.id || '' }),
  files: () => ({ label: t('Add files'), kinds: ['image', 'text'] }), card: () => ({ title: t('A card'), parts: [] }), row: () => ({ parts: [] }), fold: () => ({ title: t('More'), parts: [] }), own: () => ({ run: 'hello' }),
};
/** @type {Record<string, (table: any) => Record<string, unknown>>} */
export const FRESH_ACTIONS = {
  add: table => ({ table: table?.id || '', entry: {} }), update: table => ({ table: table?.id || '', entry: {} }), delete: table => ({ table: table?.id || '' }), empty: table => ({ table: table?.id || '' }),
  set: () => ({ into: '', value: '' }), say: () => ({ text: t('Done.') }), ask: () => ({ text: t('Are you sure?') }), go: () => ({ page: '' }), dialog: () => ({ page: '' }), copy: () => ({ text: '' }),
  share: table => ({ table: table?.id || '', file: 'table' }), notify: () => ({ title: t('News'), text: '' }), link: () => ({ url: 'https://' }), fetch: () => ({ url: 'https://', path: '', into: '' }),
  reshape: () => ({ from: '', how: 'upper', into: '' }), load: table => ({ url: 'https://', table: table?.id || '', entry: {} }),
  model: () => ({ text: '', into: '' }), card: () => ({ front: '', back: '' }), program: () => ({ run: 'hello', into: '' }), task: () => ({ run: 'count', into: '' }), own: () => ({ run: 'hello' }),
};

/** A name for the code out of what people write. @param {string} label @param {string[]} taken @param {string} [usual] */
export function nameFor(label, taken, usual = 'thing') {
  const plain = label.normalize('NFKD').replace(/[^\w\s-]/g, '').trim().toLowerCase().replace(/[\s-]+/g, '_').replace(/^[^a-z]+/, '').slice(0, 30) || usual;
  let name = ['id', 'made'].includes(plain) ? `${plain}_1` : plain;
  for (let number = 2; taken.includes(name); number += 1) name = `${plain}_${number}`;
  return name;
}
