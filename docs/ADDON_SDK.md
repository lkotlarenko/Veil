# Write an addon for Veil

This is version 1 of the Veil Addon SDK. It explains how to write an addon, try it, and offer it to others
from a GitHub repository.

- [What an addon is](#what-an-addon-is)
- [Your first addon](#your-first-addon)
- [The description: veil-addon.json](#the-description-veil-addonjson)
- [The page](#the-page)
- [What host offers](#what-host-offers)
- [Look: tokens and classes](#look-tokens-and-classes)
- [Touch, mouse, keyboard and gamepad](#touch-mouse-keyboard-and-gamepad)
- [Settings](#settings)
- [The program](#the-program)
- [Services and permissions](#services-and-permissions)
- [Files](#files)
- [Limits](#limits)
- [Security rules](#security-rules)
- [Try and test it](#try-and-test-it)
- [Publish it](#publish-it)
- [Addons that are a part of Veil](#addons-that-are-a-part-of-veil)
- [Versions of the SDK](#versions-of-the-sdk)

## What an addon is

An addon is a small package with a description, a page, and sometimes a program:

```text
my-addon/
  veil-addon.json   what it is, and what it may do
  ui/index.js       its page
  ui/style.css      optional styles of the page
  backend.js        optional program for work that a page cannot do
```

An addon by somebody else never runs inside Veil:

| Part | Where it runs | What it can reach |
|---|---|---|
| Page | In a frame of the browser with an origin of its own | Its own files and `host`. No cookies, no storage, no requests, nothing of Veil around it |
| Program | In Deno, without any permission, for one question at a time | The object `veil`. No files, no internet, no environment, no other programs |

Everything else is a question to Veil, and Veil checks it against the permissions that the owner has seen and
confirmed. So you never have to protect Veil from your addon, and you can concentrate on what it does.

The complete example in [`example-addon`](example-addon) counts words. It has a page, a program, a task with
progress, a setting, files and saved values. The tests of Veil install it and use it.

## Your first addon

You need a copy of Veil's source and Python 3.11 or newer. This is only for authors. Nobody who uses your addon needs it.
Start Veil from its source once, see [Run from source](../README.md#run-from-source), so that its packages are there.
Then run this with the same Python:

```bash
python scripts/addon.py new ../my-addon "My addon" --author "Your name"
```

```bash
python scripts/addon.py pack ../my-addon
```

The first command makes a folder with everything an addon needs. The second one checks it and writes two files into it:
the package `my-addon-0.1.0.veiladdon`, and `addons.json`, the list that Veil reads from a repository.

To see it in Veil:

1. Open **Settings**, then **Addons**, and switch on **Allow addons by other people**.
2. Choose **Install from a file** and pick the package.
3. Read what Veil says about it, and choose **Install**.

Change something, pack it again and install the file again. The same version may be installed from a file as often as you like.

## The description: veil-addon.json

```json
{
  "sdk_version": 1,
  "id": "word-count",
  "name": "Word count",
  "version": "1.0.0",
  "author": "Your name",
  "license": "AGPL-3.0-or-later",
  "description": "Counts the words of a text and says how long it takes to read.",
  "homepage": "https://github.com/your-name/word-count",
  "category": "words",
  "icon": "case-sensitive",
  "permissions": { "input_files": true, "storage": true, "network": ["api.example.org"] },
  "entry_frontend": "ui/index.js",
  "entry_backend": "backend.js",
  "accepts": { "action": "Count words", "kinds": ["text"] },
  "settings_schema": [
    { "name": "speed", "kind": "number", "label": "Words per minute", "minimum": 50, "maximum": 1000, "default": 230 }
  ]
}
```

| Field | Needed | Meaning |
|---|---|---|
| `sdk_version` | yes | The number `1`. An older Veil refuses an addon for a newer SDK and says that Veil needs an update |
| `id` | yes | 2 to 28 small letters, digits and `-`, beginning with a letter. It never changes. In Veil it gets `x-` in front, so it can never be the id of a part of Veil |
| `name` | yes | Up to 40 characters. Names that look like those of Veil or its addons are refused |
| `version` | yes | Three numbers, such as `1.2.0`. Veil offers an update when they are higher |
| `author` | yes | Up to 80 characters. People see it on the homepage, above your page and in the question before they install it |
| `license` | yes | Up to 60 characters, best an [SPDX name](https://spdx.org/licenses/) |
| `description` | yes | One calm sentence, up to 200 characters |
| `homepage` | no | An address that begins with `https://`, such as the one of the source |
| `category` | yes | The group on the homepage: `browse`, `devices`, `words`, `media-tools` or `more` |
| `icon` | yes | The name of an icon from [Lucide](https://lucide.dev/icons) that Veil contains, see [`icons.js`](../src/veil/web/static/kit/icons.js). An unknown name shows a plain one |
| `permissions` | no | See [Services and permissions](#services-and-permissions). What is missing here is refused |
| `entry_frontend` | no | The page. It has to lie in a folder of its own. Usually `ui/index.js` |
| `entry_backend` | no | The program, outside the folder of the page. Leave it out if you need none |
| `accepts` | no | Lets other addons hand files to yours: `action` is what the button says, `kinds` are [kinds of files](#files). `endings` can limit them, such as `[".pdf"]`, since Veil 1.1.0. `actions` has another text for some of the kinds, such as `{ "image": "Put on a card" }`, since Veil 1.2.0. Needs `input_files` |
| `settings_schema` | no | See [Settings](#settings) |

Every other field is refused, so a typing mistake never stays unnoticed. All texts are plain text without line breaks. The whole file has up to 64 KB.

## The page

`ui/index.js` is a native module. Its default export is a function that gets `host`, builds the page once and returns what Veil may call:

```js
export default function start(host) {
  const { h, fill, button } = host;
  const status = h('p', { role: 'status' }, 'Nothing yet.');
  return {
    show(path) {
      fill(host.root, h('div', { class: 'stack fill' },
        h('h1', { tabIndex: -1 }, host.addon.name),
        h('div', {}, button({ label: 'Count', kind: 'primary', first: true, onClick: () => fill(status, 'Done.') })),
        status));
    },
    receive(files) { fill(status, `${files.length} files arrived.`); },
  };
}
```

- `show(path)` is called when the page opens and whenever its address changes. `path` is the part behind the addon, set with
  `host.go('some/place')`. The way back works by itself: every place is a step in the history. It must end within 10 seconds.
- `receive(files)` is only needed with `accepts`. It gets files that the user sent from another addon.
- The page exists only while somebody looks at it. When the user leaves, the frame is removed, and with it everything in memory.
  Keep what matters with `host.store` or in the address. So an addon does nothing in the background.
- You can split the page into several modules in the folder `ui`, and import them with relative paths.
- Inline scripts, `eval`, `style="…"` in HTML and anything from another website are blocked by the browser. Bring what you need along.

The bar above your page belongs to Veil. It names you and says that the addon is not part of Veil.

## What host offers

`host.root` is the element for your page. `host.addon` knows `id`, `name`, `description`, `icon`, `version`, `author` and
`values`, the current settings.

### Building a page

| Function | What it does |
|---|---|
| `h(tag, options, ...children)` | Makes an element. `options` takes properties and attributes, `on: { click }` for events, `data: { name }` for data attributes. Texts are always text, never HTML |
| `fill(element, ...children)` | Replaces what is inside an element |
| `button({ label, icon, kind, iconOnly, first, disabled, pressed, about, onClick })` | A button. `kind` is `primary`, `quiet` or `danger`. `first` gets the focus when the page opens. `about` says which one of several equal buttons it is, for screen readers |
| `icon(name)`, `svg(tag, attributes)` | An icon, or your own drawing |
| `emptyState({ icon, title, text, action })` | The friendly message where there is nothing to show |
| `showLoading(element)` | Shows after a moment that something is loading |
| `sizeText(bytes)` | A size that people can read, such as 1.5 MB |

### Fields

| Function | Returns |
|---|---|
| `textField({ label, help, multiline, value, maxLength, … })` | `{ element, input }` |
| `switchField({ label, help, checked, onChange })` | `{ element, input }` |
| `choiceField({ label, options: [[value, text]], value, onChange })` | An element with buttons side by side |
| `sliderField({ label, min, max, step, value, usual, text, changed })` | `{ element, input, set }`. `usual` is where the button for "back" leads |
| `presetCards({ label, presets: [{ id, name, help, icon }], value, onChange })` | An element with large cards to choose from |
| `tagInput({ label, placeholder, spaces, onChange })` | `{ element, input, take, set, tags }` |
| `fileField({ kinds, endings, sorted, most, changed })` | `{ element, files, set }`, see [Files](#files). With `sorted`, people can put the files in order |

### Talking with people

| Function | What it does |
|---|---|
| `toast(message, { problem, action })` | A short message. `action` is `{ label, run }` |
| `ask({ title, text, confirm })` | A question before something that cannot be undone. Resolves to `true` or `false` |
| `askText({ title, label, value, confirm }, save)` | Asks for a text and stays open until `save` worked |
| `choose(title, [{ value, label, note, icon }], current)` | A choice that also works with a gamepad. Resolves to the value |
| `openDialog({ title, content })` | Returns `{ element, body, close, closed }` |
| `showModal(element)` | Shows a `<dialog>` of your own |
| `attempt(work)` | Runs an async function and says calmly if it did not work |
| `explain(error)` | The text for an error |

### Long lists

| Function | What it does |
|---|---|
| `createGrid({ label, ratio, titled, tile, open, extra, need, moved })` | A grid of pictures that only draws what is visible. With `moved`, a mouse can drag a picture to another place. See [`grid.js`](../src/veil/web/static/kit/grid.js) |
| `createOrder({ label, name, row, changed })` | A list that people put in order, with buttons or by dragging. Returns `{ element, list, set, items }` |
| `moveItem(list, from, to)` | A copy of a list in which one item has another place |
| `createWindow({ load, changed, failed })` | Keeps the visible parts of a list whose length is known. See [`window.js`](../src/veil/web/static/kit/window.js) |
| `createFeed({ load, changed })` | Keeps a list that arrives piece by piece. See [`feed.js`](../src/veil/web/static/kit/feed.js) |
| `openViewer(list, start)` | Shows pictures, videos and sound large. See [`viewer.js`](../src/veil/web/static/kit/viewer.js) |
| `createZoom({ area, target, changed })` | Zooming and moving with fingers, mouse and gamepad |

### Texts

| Function | What it does |
|---|---|
| `markdown(text, { check, copy, top })` | An element that shows a text with the signs of Markdown. It never runs or loads anything in the text. `check(line, done)` is called when somebody ticks a box, and `copy(code)` adds a button to code. `top` is the level of the largest heading, usually 3 |
| `setCheck(text, line, done)` | The text with that box ticked or not |
| `plainText(text)` | The text without the signs of Markdown |
| `linked(text)` | A text for `fill` or `h` in which addresses can be opened |
| `webAddress(text)` | The address if the text is one that begins with `http://` or `https://`, otherwise an empty text |
| `copyText(text, message)` | Copies a text and says so. This only works while somebody presses a button |
| `picturesIn(data)` | The pictures as a list of files, when somebody pastes or drops something. Give it `event.clipboardData` or `event.dataTransfer` |
| `saveFile(name, content)` | Saves a text or a `Blob` as a file of this device, after Veil asked the user |
| `shareFile({ name, kind, content })` | Lets the user save a file that your page made, put it into another addon, or open it there. `kind` has to fit the ending of `name`. Resolves to `true` if something was done with it |

### The place in Veil

| Function | What it does |
|---|---|
| `go(path)` | Changes the address behind the addon. Veil then calls `show` |
| `openLink(url)` | Opens a website in a new tab, after Veil asked the user |
| `openSettings()` | Opens the settings of the addon. Resolves to `true` if something was saved |
| `saveSettings(values)` | Changes settings without a dialog |
| `file(name)` | The address of a file in your folder `ui`, for pictures and sounds |
| `has(name)` | Whether this Veil offers something, such as `has('shareFile')` or `has('store.all')`. See [Versions of the SDK](#versions-of-the-sdk) |

### Your program and its tasks

| Function | What it does |
|---|---|
| `run(name, data)` | Calls a function of `routes` and resolves to what it returns |
| `startTask(name, { data, files, title })` | Starts a function of `tasks` and resolves to a job |
| `watchJob(job, changed)` | Calls `changed(job)` with every news. Returns a function that ends it |
| `runningJob()` | The own job that is not finished, for example after the page was opened again |
| `jobCard(job, finished)`, `jobProblem(job, { label, run })` | The card with progress and a button to stop, and what it says if a job failed |
| `downloadJob(job)` | Lets the user download the file that a task made |
| `keepJob(job)` | Lets the user put that file into another addon, such as the Gallery |
| `onChange(handler)` | Hears that the program called `veil.tellPages()`, perhaps because of another device |
| `live(load, draw)` | Loads something and draws it, now with `reload()` and whenever the program says that something changed. A late answer never replaces a newer one. Returns `{ reload, value, set }` |
| `taskPage({ kinds, action, task, options, describe })` | A whole form for an addon that makes one file from others. Returns `{ element, show, receive }`. The example uses it |

A job has `id`, `title`, `state` (`queued`, `running`, `succeeded`, `failed` or `cancelled`), `done`, `total`, `current`, `file`,
`size`, `error` and `result`. The answer of your task is `job.result.answer`.

`host.store`, `host.fetch`, `host.cards`, `host.chooseFiles` and `host.readFile` are described under
[Services and permissions](#services-and-permissions) and [Files](#files).

## Look: tokens and classes

Your page gets the theme of the user by itself, also while it is open. Never write colours or sizes yourself. Use the names from
[`tokens.css`](../src/veil/web/static/tokens.css), and put your styles into the layer `addon`:

```css
@layer addon {
  .result { padding: var(--space-4); border-radius: var(--radius-2); background: var(--surface-raised); color: var(--text); }
  .result strong { color: var(--accent); font-size: var(--text-title); }
}
```

| For | Tokens |
|---|---|
| Surfaces | `--surface`, `--surface-raised`, `--surface-sunken`, `--surface-hover` |
| Text | `--text`, `--text-soft`, `--on-accent`, `--on-danger` |
| Meaning | `--accent`, `--accent-soft`, `--good`, `--warn`, `--danger`, `--danger-soft`, `--info` |
| Lines | `--line`, `--line-strong`, `--hairline` |
| Space | `--space-1` to `--space-7` |
| Round corners | `--radius-1` to `--radius-3`, `--radius-round` |
| Size of text | `--text-small`, `--text-body`, `--text-large`, `--text-title`, `--text-display` |
| Touch targets | `--tap`, which is 44 pixels |

These pairs always have enough contrast, in every theme: `--text` and `--text-soft` on all surfaces, `--on-accent` on `--accent`,
`--on-danger` on `--danger`, and `--accent` on the surfaces.

Often no style is needed at all. Useful classes are `stack` (below each other), `row` (side by side), `fill` (children as wide as the page), `tool`
(a centred page), `card`, `grow`, `cut` (one line, cut off with dots), `soft`, `small`, `list` and `chips`.

Checkboxes, sliders, lists to choose from, date and number fields, bars for progress and scrollbars match every theme by themselves. Use the usual
HTML elements for them and give them no colours of your own. `textField({ type: 'number', steps: true })` also gets buttons for less and more.
On a gamepad, left and right change a `<select>`, a slider and a number.

Pages have to work from 320 pixels upwards, and with text of 150 %. People can choose that, just like high contrast and less motion, and your page gets
these choices by itself:

- Measure in `rem` or with the tokens, never in pixels. Then everything grows together.
- Ask for the room of an element with a container query instead of the width of the window. It knows the size of the text.
- Put animations under `:root:not([data-motion="less"])`. Do not use `prefers-reduced-motion`, because the choice in Veil may differ from that of the device.

## Touch, mouse, keyboard and gamepad

Buttons, links and fields work with all of them by themselves. The direction buttons move the focus to the next thing, **A** presses
it, **B** goes back, and a text field opens the on-screen keyboard. Follow four rules:

1. Use real buttons and fields. An element with only a click handler cannot be reached.
2. Give the best starting point `first: true`.
3. Every action has a visible button. Holding, right-clicking and gamepad buttons are shortcuts.
4. Do not remove the focus ring.

For shortcuts, and for things such as a canvas, listen to actions instead of keys:

```js
host.onAction(area, ({ action, x, y }) => {
  if (action === 'extra') { countNow(); return true; }  // X on a gamepad.
  return false;                                         // Veil goes on as usual.
});
host.showPrompts(area, [[['south'], 'Select'], [['west'], 'Count'], [['east'], 'Back']]);
```

The actions are `up`, `down`, `left`, `right`, `confirm`, `back`, `extra`, `search`, `prevTab`, `nextTab`, `menu`, `zoomIn`,
`zoomOut` and `pan`. `showPrompts` names the buttons at the bottom of the screen: `south`, `east`, `west`, `north`, `l1`, `r1`, `l2`,
`r2`, `start` and `stick`. Veil draws them like the ones of the connected gamepad. An element needs `tabIndex: 0` to get the focus.
`focusElement(element)` moves it, and `isTextField(element)` tells whether somebody is typing.

## Settings

Each entry of `settings_schema` appears in the settings of Veil by itself. Up to 30 are possible.

| Field | Meaning |
|---|---|
| `name` | Small letters, digits and `_` |
| `kind` | `switch`, `number`, `text`, `choice` or `secret` |
| `label`, `help` | What people read. `help` is optional |
| `default` | The value at the beginning. Not for `secret` |
| `minimum`, `maximum`, `presets`, `unit` | Only for `number`. Whole numbers |
| `choices` | Only for `choice`: a list of texts |

A `secret`, such as an API key, is stored encrypted. The page only learns whether there is one. The program gets its value.

## The program

You only need one for secrets, for heavy work, or to make files. `backend.js` is one single module, up to 1 MB. Its default export has two groups:

```js
export default {
  routes: {                                  // host.run('look', { word: 'veil' })
    async look({ word }, veil) {
      const found = await veil.fetch(`https://api.example.org/words/${encodeURIComponent(word)}`, {
        headers: { Authorization: `Bearer ${veil.settings.key}` },
      });
      if (!found.ok) throw new Error('The dictionary does not answer. Please try again later.');
      return found.json();
    },
  },
  tasks: {                                   // host.startTask('report', { files })
    async report(data, veil) {
      for (const [index, file] of veil.files.list().entries()) {
        await veil.progress({ done: index, total: veil.files.list().length, text: file.name });
        const { bytes } = await veil.files.read(file.ref);
        await veil.write('report.txt', `${file.name}: ${bytes.length}\n`);
      }
      return { files: veil.files.list().length };
    },
  },
};
```

- Names of functions consist of letters and digits and begin with a small letter.
- Each call starts a new process, which ends after the answer. Nothing stays in memory. Keep things with `veil.store`.
- Data and answers are plain JSON values.
- An error is shown to the user as the sentence that you throw. Write one that says what to do.
- A task can make one file. The first `veil.write(name, data)` names it, and later calls add to it. The name needs the ending of a
  kind that Veil knows. If a task fails or is stopped, Veil removes the file.
- A user can stop a task at any time. The process then ends at once.
- `import` cannot load anything, neither from the internet nor from your package. Bundle other modules into the one file.
- `console.log` writes nothing that anybody sees.
- Deno is a small free program. If it is missing, Veil offers to set it up with one click before your page opens.

`veil` has `settings`, `files`, `store`, `cards`, `fetch`, `tellPages`, and in tasks `progress` and `write`.

## Services and permissions

People see each permission in plain words before they install your addon. If an update wants more than before, it is
marked as new. Ask only for what you need: fewer permissions mean more trust.

| Permission | What it allows | In the page | In the program |
|---|---|---|---|
| `"storage": true` | Small values that stay on the computer | `host.store` | `veil.store` |
| `"network": ["api.example.org"]` | Requests to these servers | `host.fetch` | `veil.fetch` |
| `"input_files": true` | Reading files that the user hands over | `host.chooseFiles`, `host.fileField`, `host.readFile` | `veil.files` |
| `"study_cards": true` | Giving flash cards to an addon that keeps them | `host.cards` | `veil.cards` |

**Values.** `store.get(key)`, `store.set(key, value)`, `store.delete(key)`, `store.keys(start)`, and `store.all(start)` for many values at once, as an
object with their names. `start` limits both to names that begin with it. A value is anything that JSON
knows. Each addon only sees its own, on every device of the owner the same.

**Requests.** `fetch(url, { method, headers, body })` resolves to `{ ok, status, url, headers, bytes, text(), json() }`. Veil makes the request, so there
are no rules about origins, and the server does not see the browser. Only names on your list work, and only with public
addresses, also after a redirect. `*.example.org` stands for every name below it, and `*` for every public server, which people
see as a strong warning. Cookies are never sent or kept. A picture from the internet is loaded with `fetch` and shown like this:

```js
const { bytes, headers } = await host.fetch('https://api.example.org/picture.png');
image.src = URL.createObjectURL(new Blob([bytes], { type: headers['content-type'] }));
```

**Cards.** `cards.keepers()` lists the addons that keep cards, and `cards.keep(keeper, deck, cards)` hands them over. A card has a `key` of its
own, `front`, `back` and optionally `tags`. Giving the same key again updates the card, unless the user changed it.

## Files

An addon never learns where a file is, and cannot look for files. The user hands them over in a dialog of Veil:

```js
const files = await host.chooseFiles({ kinds: ['image'], most: 10 });
const bytes = await host.readFile(files[0], 0, 1024 * 1024);
```

A file has `ref`, `name`, `kind` and `size`. `ref` only works in your addon and for the device on which it was handed over. The kinds
are `image`, `video`, `audio`, `text`, `book`, `deck`, `subtitle`, `backup` and `extension`. `fileField` is the usual part of a page with a button, a list and
the size of all files. Read large files in parts.

## Limits

| What | Limit |
|---|---|
| Package | 20 MB, 500 files, 40 MB unpacked |
| Values | 1000 with 256 KB each, 5 MB together |
| Requests | 4 at a time, 30 seconds, 1 MB to send and 10 MB to receive each |
| Reading a file | 8 MB at once. 500 handed-over files are remembered |
| `routes` | 30 seconds without a question to Veil, 60 seconds together. The answer has up to 8 MB |
| `tasks` | 5 minutes without news. The file has up to 2 GB. 1 GB of the disk always stays free |
| Programs | 4 at a time for all addons, 256 MB of memory for values each |
| Cards | 1000 at once |
| Page | 10 seconds to open and to react. 32 questions at a time |

An addon whose program stops working 5 times in a row is switched off, with a note to the user. So is one that cannot be loaded.

## Security rules

1. Everything in the folder `ui` can be read by whoever gets the package. So can the program. Never put keys into either.
2. Ask for an API key with a setting of the kind `secret`, and use it only in the program.
3. Name the servers that you need. Avoid `*`.
4. Treat what comes from the internet as text. `h()` and `fill()` never read HTML, and you should not either.
5. Never ask for a password of another service in your page. Veil warns people about that.
6. Say in your documentation what you send to a server.
7. Offer nothing that gets around copy protection.

Veil refuses packages with paths that leave the folder, links, names that only differ in large and small letters, or
another SHA-256 than the list says. The description in the package has to be the same as the one in the list. What
the protection cannot do is written in [SECURITY.md](../SECURITY.md#what-veil-does-not-protect-against).

## Try and test it

You need a copy of the [source of Veil](../CONTRIBUTING.md) for these three commands. They never touch the Veil that you use at home.

- `python scripts/addon.py try ../my-addon` opens your addon in a private Veil. Press Enter after a change, and the open page shows the new version. With
  `--keep some-folder`, its password and Deno are still there the next time.
- `python scripts/addon.py check ../my-addon` finds mistakes in the description and the package, with the same code as Veil. It also mentions what
  a browser will block, and permissions that are missing or not used.
- `python scripts/addon.py test ../my-addon` installs your addon in a private Veil and asks its program your questions, see below.
- Messages of your page appear in the developer tools of the browser. If it does not open, Veil shows the reason under **Technical details**.
- Try it with **Tab** and the arrow keys alone, in the light and the dark theme, and on a phone.

**Questions for your program.** Write them into `.tests/questions.json`. `test` runs them like Veil does at home, in a process without permissions:

```js
[
  { "run": "count", "data": { "text": "one two" }, "settings": { "speed": 200 }, "answer": { "words": 2 } },
  { "run": "count", "data": { "text": 5 }, "problem": "There is no text" },
  { "task": "report", "files": ["short.txt"], "answer": { "files": 1 }, "file": "words.csv" }
]
```

`run` or `task` names the function, and `data` is what it gets. `answer` only has to contain what matters to you. `problem` is a part of the message if it should
fail. `files` lie next to the questions, and `file` is the name of the file that a task should make. The program needs Deno: set it up once in a Veil that you
opened with `try --keep some-folder`, or have it on your computer. The [example](example-addon) has such questions.

Folders whose name begins with a dot stay out of the package.

## Publish it

1. Make a public repository on GitHub with the files of your addon in its main folder.
2. Raise `version` and run `python scripts/addon.py pack` for its folder.
3. Commit the package and `addons.json`, and push them.

People then paste the address of the repository into **Settings**, **Addons**, **Add**, and install your addon with one click. Veil asks
GitHub for `addons.json` in the main branch. An address such as `https://github.com/name/repository/tree/main/folder` works for an addon in
a folder. Outside of GitHub, any address with `https://` works that leads to an `addons.json` or its folder.

`addons.json` can offer up to 200 addons:

```json
{
  "veil_addons": 1,
  "name": "Addons of your name",
  "addons": [
    {
      "sdk_version": 1, "id": "word-count", "name": "Word count", "version": "1.0.0", "author": "Your name",
      "license": "MIT", "description": "Counts words.", "category": "words", "icon": "case-sensitive",
      "package": "word-count-1.0.0.veiladdon",
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "size": 4096
    }
  ]
}
```

Each entry is the whole description of the addon plus three fields: `package` is an address, also relative to the list, `sha256` is
the checksum of the package, and `size` its bytes. A repository with only one addon can also have these three fields in its `veil-addon.json` and no list.

- Veil never updates an addon by itself. People see the new version when they look for updates.
- An update has to come from the same repository. The same id from another one is refused, so nobody can take over your addon or
  what it saved.
- Older versions cannot be installed over newer ones.

## Addons that are a part of Veil

The addons in [`src/veil/addons`](../src/veil/addons) use the same description, the same categories, settings and building blocks. They are reviewed together
with Veil, so they run inside of it, are written in Python and can do more. Their `veil-addon.json` may also contain:

| Field | Meaning |
|---|---|
| `permissions.folders` | Settings of the kind `folders`, whose folders the addon may use |
| `permissions.shared_folders` | New files in folders that another addon shares |
| `permissions.programs` | Other programs that it starts, such as `ffmpeg` |
| `provides.files` | Kinds of files that it offers to other addons |
| `provides.keeps_files`, `provides.keeps_cards` | It takes files or cards from others |
| `accepts_links` | It takes the address of a web page from others: `action` is what the button says, and `needs` a switch in its settings that must be on |

An addon by somebody else cannot use these fields. How such an addon is built is described in
[ARCHITECTURE.md](../ARCHITECTURE.md#how-to-add-an-addon). If you miss something in the SDK, open an issue. New services are better than exceptions.

## Versions of the SDK

`sdk_version` only goes up when something that this page describes stops working. New functions, fields and icons can come with any version
of Veil. `host.sdk` and `veil.sdk` say which ones there are, and `host.has(name)` and `veil.has(name)` whether a certain one is there. Then
your addon can do without it, or tell people calmly that it needs a newer Veil:

```js
if (host.has('shareFile')) actions.append(button({ label: 'Share', onClick: share }));
```

| SDK | Since | Changes |
|---|---|---|
| 1.0 | Veil 0.23.0 | The first version |
| 1.1 | Veil 1.1.0 | `shareFile`, `store.all`, `has`, `sdk`, `live`, `createOrder`, `moveItem`, `markdown`, `setCheck`, `plainText`, `linked`, `webAddress`, `copyText`, `saveFile`, `endings` of files |
| 1.2 | Veil 1.2.0 | `actions` of files, `top` of `markdown`, `picturesIn`, the icons `fingerprint-pattern`, `hash`, `layout-grid`, `list-ordered`, `regex` and `table` |
