# Write an addon for Veil

*This describes Veil 2.9.0.*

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
  database/1.sql    optional tables of its own database
```

### How an addon works

```mermaid
flowchart LR
  subgraph yours["Your package, locked in"]
    page["Page<br>ui/index.js, in a frame"]
    prog["Program<br>backend.js, in Deno"]
  end
  bridge["The bridge<br>host and veil"]
  gate{"Allowed in<br>veil-addon.json?"}
  subgraph lends["What Veil lends you"]
    data[("Values, database<br>and files")]
    work["Tasks, FFmpeg"]
    talk["Other addons, cards,<br>signs, homepage"]
    net["Public servers on your list,<br>your folder in the cloud"]
  end
  page <--> bridge
  prog <--> bridge
  bridge --> gate
  gate -->|yes| lends
  gate -->|no| stop["Refused, with a message"]
```

The same map is in Veil, with everything that you can call: open **Settings**, **Advanced**, **Open the studio**. It is also in the
[demo](https://lkotlarenko.github.io/Veil/#/settings/studio).

An addon by somebody else never runs inside Veil:

| Part | Where it runs | What it can reach |
|---|---|---|
| Page | In a frame of the browser with an origin of its own | Its own files and `host`. No cookies, no storage, no requests, nothing of Veil around it |
| Program | In Deno, without any permission, for one question at a time | The object `veil`. No files, no internet, no environment, no other programs |

Everything else is a question to Veil, and Veil checks it against the permissions that the owner has seen and
confirmed. So you never have to protect Veil from your addon, and you can concentrate on what it does.

The complete example in [`example-addon`](example-addon) counts words. It has a page, a program, a task with live progress, a
setting, a database, files that other addons can use, a sign in the bar, a widget for the homepage and buttons for a gamepad. The
tests of Veil install it and use all of that, so you can copy from it.

An addon can do what the addons of Veil can do: keep thousands of entries and large files, work in the background, convert videos, take
files from other addons and offer its own, use a service in the cloud, and show news outside of its page. It asks Veil for each of these,
and Veil checks every question.

## Your first addon

The quickest way needs nothing but Veil, and no code: the [Addon Creator](USER_GUIDE.md#build-a-tool-of-your-own) puts an addon together from parts, shows it at once, and lets you go on in the code.

To write everything yourself, open **Settings**, **Advanced**, **Open the studio**, and choose **Plan yours**. Fill in what your addon is and what it needs, look at the
question that people will see, and download the first files. They are a complete addon with an example for each ability that you chose, and
their `README.md` says how to go on.

To pack and test it, and to do the same in a terminal:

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

1. Open **Settings**, then **Addons**, and switch on **Allow third-party addons**.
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
  "permissions": { "input_files": true, "database": true, "library": true, "offer_files": ["text"], "badge": true, "network": ["api.example.org"] },
  "entry_frontend": "ui/index.js",
  "entry_backend": "backend.js",
  "migrations": ["database/1.sql"],
  "accepts": { "action": "Count words", "kinds": ["text"] },
  "short_name": "Words",
  "shortcuts": [{ "title": "Reading time", "path": "time", "words": "minutes speed", "icon": "clock" }],
  "widgets": [{ "id": "total", "name": "Words counted" }],
  "gamepad_actions": [{ "name": "count", "label": "Count", "button": "west" }],
  "settings_schema": [
    { "name": "speed", "kind": "number", "label": "Words per minute", "minimum": 50, "maximum": 1000, "default": 230 }
  ]
}
```

| Field | Needed | Meaning |
|---|---|---|
| `sdk_version` | yes | `1`. Use `2` for the permissions of [Elsewhere in Veil](#elsewhere-in-veil), and `3` for those of [Together with the rest of Veil](#together-with-the-rest-of-veil) and for `accepts_links`. With the lowest one that fits, your addon also works in older versions. An older Veil refuses an addon for a newer SDK and says that Veil needs an update |
| `id` | yes | 2 to 28 small letters, digits and `-`, beginning with a letter. It never changes. In Veil it gets `x-` in front, so it can never be the id of a part of Veil |
| `name` | yes | Up to 40 characters. Names that look like those of Veil or its addons are refused |
| `version` | yes | Three numbers, such as `1.2.0`. Veil offers an update when they are higher |
| `author` | yes | Up to 80 characters. People see it on the homepage, above your page and in the question before they install it |
| `license` | yes | Up to 60 characters, best an [SPDX name](https://spdx.org/licenses/) |
| `description` | yes | One calm sentence, up to 200 characters |
| `homepage` | no | An address that begins with `https://`, such as the one of the source |
| `category` | yes | The group on the homepage: `browse`, `devices`, `life` (since Veil 1.5.0), `words`, `media-tools` or `more` |
| `icon` | yes | The name of an icon from [Lucide](https://lucide.dev/icons) that Veil contains, see [`icons.js`](../src/veil/web/static/kit/icons.js). An unknown name shows a plain one |
| `permissions` | no | See [Services and permissions](#services-and-permissions). What is missing here is refused |
| `entry_frontend` | no | The page. It has to lie in a folder of its own. Usually `ui/index.js` |
| `entry_backend` | no | The program, outside the folder of the page. Leave it out if you need none |
| `accepts` | no | Lets other addons hand files to yours: `action` is what the button says, `kinds` are [kinds of files](#files). `endings` can limit them, such as `[".pdf"]`, since Veil 1.1.0. `actions` has another text for some of the kinds, such as `{ "image": "Put on a card" }`, since Veil 1.2.0. Needs `input_files` |
| `migrations` | with `database` | The files with SQL that make the tables, in their order. See [A database of its own](#a-database-of-its-own) |
| `widgets` | no | Up to 5 short summaries for the homepage: `id` and `name`. People switch them on if they like. See [Outside of your page](#outside-of-your-page) |
| `short_name` | no | Up to 14 characters for the bar, where long names do not fit. People and screen readers still get the whole name. Since Veil 1.4.0 |
| `shortcuts` | no | Up to 40 places on your page that the search over everything finds: `title`, `path` as in the address behind your addon, and if you like `text`, `words` that mean the same, and `icon`. Opening one calls `show(path)`. Since Veil 1.4.0 |
| `words` | no | Up to 200 characters with other names for your addon, separated by spaces. Only the search knows them. Since Veil 1.8.0 |
| `tips` | no | Up to 6 short texts with up to 200 characters about what people may not find by themselves. The Guide shows them next to your addon. Since Veil 1.5.0 |
| `gamepad_actions` | no | What the buttons `west`, `north`, `l2` and `r2` do on your page: `name`, `label` and `button`. See [Touch, mouse, keyboard and gamepad](#touch-mouse-keyboard-and-gamepad) |
| `notifications`, `dates`, `measures` | with the permission of the same name | Lists of `id`, `label` and if you like `help`, see [Elsewhere in Veil](#elsewhere-in-veil). Up to 8, 8 and 12 entries. Since Veil 1.11.0 |
| `tools` | with the permission `tools` | What a language model can use, see [Tools for language models](#tools-for-language-models). Up to 20 entries. Since Veil 2.4.0 |
| `accepts_links` | no | Lets other addons hand the address of a website to yours: `action` is what the button says, and `needs` names a switch in your settings that has to be on. The page gets it with `receiveLink(url)`. Since Veil 2.4.0 |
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
- `receive(files)` is only needed with `accepts`. It gets files that the user sent from another addon. `receiveLink(url)` is the same for `accepts_links`.
- The page exists only while somebody looks at it. When the user leaves, the frame is removed, and with it everything in memory.
  Keep what matters with `host.store`, in the database or in the address. Only tasks go on in the background.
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
| `clockText(seconds)` | How long something lasts, such as 1:02:03 |
| `dayText(day, options)`, `timeText(time)` | A day such as `2026-03-09` and a time such as `08:30`, as people write them in their language |
| `dayField({ label, value, today, clear, onChange })` | A field for a day, with the calendar of Veil. `read()` gives `2026-03-09`, or an empty text, and `set(day)` changes it |
| `timeField({ label, value, onChange })` | The same for a time such as `08:30` |
| `charts()` | Resolves to `columnChart`, `lineChart` and `barList`, with a table of the same numbers for people who cannot see them |

### Fields

| Function | Returns |
|---|---|
| `textField({ label, help, multiline, value, maxLength, … })` | `{ element, input }` |
| `switchField({ label, help, checked, onChange })` | `{ element, input }` |
| `choiceField({ label, options: [[value, text]], value, onChange })` | An element with buttons side by side |
| `sliderField({ label, min, max, step, value, usual, text, changed })` | `{ element, input, set }`. `usual` is where the button for "back" leads |
| `presetCards({ label, presets: [{ id, name, help, icon }], value, onChange })` | An element with large cards to choose from |
| `searchField({ label, search, down })` | `{ element, input }`. A search field with its sign and, with the permission `voice_input`, a microphone. `search` is called when somebody stops typing, and `down` when they press Enter |
| `searchBox(input)` | An element with the sign and the microphone around an `<input type="search">` of your own |
| `speakButton(input)` | A button that lets people speak into a field, or `null` where that is not possible |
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
| `createSplit({ area, picture })` | A line between before and after. `picture` is the original as an image or a canvas, exactly above the result, both in `area`. Returns `{ element, line, show, draw }`: put `element` into `area`, and call `show(true)` |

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
| `openFiles(input)` | Opens the window for choosing files for a field of the type `file`, which then hears of `change` as usual. The window begins with the downloads, and later where somebody chose something before |
| `saveFile(name, content)` | Saves a text or a `Blob` as a file of this device, after Veil asked the user |
| `shareFile({ name, kind, content })` | Lets the user save a file that your page made, put it into another addon, or open it there. `kind` has to fit the ending of `name`. Resolves to `true` if something was done with it |

### Languages

People choose the language of Veil, and your addon can speak it, too. The English text in your code is the key, so nothing changes for an
addon without translations. The words of each language lie in one file, such as `locales/es.json` or `locales/pt-BR.json`:

```json
{
  "page": { "Count": "Contar", "Hello, {0}": "Hola, {0}", "{n} words": { "one": "{n} palabra", "other": "{n} palabras" } },
  "program": { "Counts the words of texts.": "Cuenta las palabras de los textos.", "Words per minute": "Palabras por minuto" }
}
```

`page` is for your page, and `program` for what your description says: name, description, settings, tips and everything else. A text
that is missing stays in English. Each file has up to 1 MB. Your words only ever count for your addon.

| Function | What it does |
|---|---|
| `t(text, ...values)` | The text in the language of Veil. ``t`Hello, ${name}` `` has the key `Hello, {0}`. Without values, write `t('Count')` |
| `many(count, one, other)` | A text about a number, which stands where the text has `{n}`: `many(5, '{n} word', '{n} words')`. The key is the text for many |
| `number(value, options)` | A number as people write it there. `options` are those of `toLocaleString` |
| `language` | `host.language` is the language, such as `es`. The program finds it in `veil.language` |

Mark whole sentences instead of pieces, because other languages put words in another order. All of this is there since Veil 1.8.0.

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
| `startTask(name, { data, files, title, seconds })` | Starts a function of `tasks` and resolves to a job. `seconds` is how long it may take: from 10 to 21,600, usually an hour |
| `watchJob(job, changed)` | Calls `changed(job)` with every news. Returns a function that ends it |
| `runningJob()` | The own job that is not finished, for example after the page was opened again |
| `jobCard(job, finished)`, `jobProblem(job, { label, run })` | The card with progress and a button to stop, and what it says if a job failed |
| `downloadJob(job)` | Lets the user download the file that a task made |
| `keepJob(job)` | Lets the user put that file into another addon, such as the Gallery |
| `onChange(handler)` | Hears that the program called `veil.tellPages(data)`, perhaps because of another device. `handler` gets that `data` |
| `live(load, draw)` | Loads something and draws it, now with `reload()` and whenever the program says that something changed. A late answer never replaces a newer one. Returns `{ reload, value, set }` |
| `taskPage({ kinds, action, task, options, describe })` | A whole form for an addon that makes one file from others. Returns `{ element, show, receive }`. The example uses it |

A job has `id`, `title`, `state` (`queued`, `running`, `succeeded`, `failed` or `cancelled`), `done`, `total`, `current`, `file`,
`size`, `error` and `result`. The answer of your task is `job.result.answer`.

`host.store`, `host.fetch`, `host.cards`, `host.db`, `host.library`, `host.service`, `host.badge`, `host.widget`, `host.chooseFiles` and
`host.readFile` are described under [Services and permissions](#services-and-permissions) and [Files](#files).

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

**Your own buttons.** The easiest way to a shortcut is `gamepad_actions` in the description. Then say what happens:

```js
host.onGamepad('count', countNow);  // "gamepad_actions": [{ "name": "count", "label": "Count", "button": "west" }]
```

This works wherever the focus is on your page, and Veil names the button at the bottom of the screen. People can give buttons other
places in the settings of Veil, and your page never notices. The buttons are `west`, `north`, `l2` and `r2`. All others belong to Veil.

For parts of a page that need more, and for things such as a canvas, listen to actions instead of keys:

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
| `kind` | `switch`, `number`, `text`, `choice`, `secret`, `service` or `folders` |
| `label`, `help` | What people read. `help` is optional |
| `default` | The value at the beginning. Not for `secret` |
| `minimum`, `maximum`, `presets`, `unit` | Only for `number`. Whole numbers |
| `choices` | Only for `choice`: a list of texts |

A `secret`, such as an API key, is stored encrypted. The page only learns whether there is one. The program gets its value.

A `service` lets the owner choose one of their storage services. It needs the permission `services`, and there can only be one. Neither
the page nor the program learns which service it is, and only the owner can change it.

A setting of the kind `folders` lets people choose folders that your addon may look into, see [Folders of the user](#folders-of-the-user). The permission `folders` names it. Your page and your
program only learn whether there are any, never where they are.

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
  kind that Veil knows. Web pages (`.html`) are refused, because they can contain scripts. If a task fails or is stopped, Veil removes the file.
- A user can stop a task at any time. The process then ends at once.
- `import` cannot load anything, neither from the internet nor from your package. Bundle other modules into the one file.
- `console.log` writes nothing that anybody sees.
- Deno is a small free program. If it is missing, Veil offers to set it up with one click before your page opens.

`veil` has `settings`, `sdk` and `has`, everything under [Services and permissions](#services-and-permissions), and:

| Function | What it does |
|---|---|
| `veil.files.list()`, `veil.files.read(ref, start, length)` | The files that the user handed over |
| `veil.tellPages(data)` | Lets every open page hear `host.onChange`, on all devices. `data` is optional and has up to 4,000 letters |
| `veil.progress({ done, total, part, text })` | Only in tasks: how far it is. The page and the list of tasks show it at once |
| `veil.write(name, data)` | Only in tasks: writes to the file that the user gets in the end |
| `veil.needSpace(bytes)` | Only in tasks: stops early if the disk has no room for so much. 1 GB always stays free |

**Long work.** A task may take an hour, or up to six if the page asks for it with `seconds`. It has to give a sign at least every 5 minutes,
and `veil.progress` is one. Whoever stops it, closes Veil or runs out of time leaves nothing half-finished behind: files that a task began and did
not finish are removed.

## Services and permissions

The owner of Veil sees each permission in plain words before installing your addon. If an update wants more than before, it is
marked as new. Ask only for what you need: fewer permissions mean more trust.

| Permission | What it allows | In the page | In the program |
|---|---|---|---|
| `"storage": true` | Small values that stay on the computer | `host.store` | `veil.store` |
| `"network": ["api.example.org"]` | Requests to these servers | `host.fetch` | `veil.fetch` |
| `"input_files": true` | Reading files that the user hands over | `host.chooseFiles`, `host.fileField`, `host.readFile` | `veil.files` |
| `"study_cards": true` | Giving flash cards to an addon that keeps them | `host.cards` | `veil.cards` |
| `"database": true` | A database of its own, see [below](#a-database-of-its-own) | `host.db` | `veil.db` |
| `"library": true` | Files of its own, see [below](#files-of-its-own) | `host.library` | `veil.library` |
| `"offer_files": ["image"]` | Other addons can use its files of these kinds. Needs `library` | – | – |
| `"keep_files": true` | People can put files from other addons into its library. Needs `library` | `host.onChange` | – |
| `"services": true` | One folder at a storage service of the owner, see [below](#a-folder-in-the-cloud) | `host.service` | `veil.service` |
| `"programs": ["ffmpeg"]` | Converting videos, sound and pictures, see [below](#ffmpeg). Needs a program | – | `veil.ffmpeg` |
| `"badge": true` | A short sign next to its name, see [below](#outside-of-your-page) | `host.badge` | `veil.badge` |
| `"notifications": true` | Notifications and reminders, see [Elsewhere in Veil](#elsewhere-in-veil) | `host.notify`, `host.remind`, `host.reminders` | the same with `veil` |
| `"dates": true` | Dates for calendars | `host.dates` | `veil.dates` |
| `"search": true` | Results in the search over everything | `host.search` | `veil.search` |
| `"measures": true` | Numbers in the statistics | `host.measures` | `veil.measures` |
| `"sharing": true` | Showing something to other people who use this Veil | `host.sharing` | `veil.sharing`, without `choose` |
| `"stay_awake": true` | Not being put to rest for a while | `host.stayAwake` | `veil.stayAwake` |

`notifications` and the five after it came with Veil 1.11.0 and need `"sdk_version": 2`. These came with Veil 2.4.0 and need `"sdk_version": 3`. [Together with the rest of Veil](#together-with-the-rest-of-veil) explains them:

| Permission | What it allows | In the page | In the program |
|---|---|---|---|
| `"language_models": true` | Asking a language model that the person chose | `host.models` | `veil.models`, without `choose` |
| `"agent_tools": true` | Asking to use the tools of other addons | `host.tools` | – |
| `"tools": true` | Offering tools to language models in a chat. Needs a program | – | The group `tools` |
| `"folders": ["places"]` | Reading the folders that people chose in the settings with these names | `host.folders` | `veil.folders` |
| `"calendar_feeds": true` | Reading the dates of other addons | `host.calendar` | `veil.calendar` |
| `"other_measures": true` | Reading the numbers of other addons, except for health, medicines and money | `host.statistics` | `veil.statistics` |
| `"captions": true` | Reading descriptions and subtitles that Veil made | `host.captionsOf` | `veil.captionsOf` |
| `"speech": true` | Writing down what is said. Needs a program | `host.speech` | `veil.speech` |
| `"read_text": true` | Reading the text in pictures. Needs a program | `host.texts` | `veil.texts` |
| `"voice_input": true` | Getting the words that somebody speaks into a field, since SDK 3.2 | `host.listen`, `host.speakButton`, `host.searchField` | – |
| `"own_times": true` | Running a task by itself at a certain time. Needs a program | – | `veil.wakeAt` |
| `"resolve_links": ["media.example"]` | Finding the files behind links to these servers, which also have to be in `network`. Needs a program | – | The group `links` |

**What people take away.** Under **Settings**, **Addons**, **Security & permissions**, the owner can switch off every permission except for `storage`, `database` and `library`, put an addon into quarantine, and see
what it tried without being allowed to. A function without its permission fails with a sentence that says so. Your addon has to go on without it: catch the error, and say calmly what does not work.

Veil says next to each of them how much trust it needs: **Low risk**, **Some risk** or **High risk**. The dialog before the installation
shows it, and later the details of the addon in the settings.

**Several people.** Since Veil 1.6.0, several people can use one Veil. Your addon does not have to do anything for that: everybody has own settings, values, files, secrets and an own database, and your
program runs for each of them on its own, without knowing about the others. The owner installs addons, and everybody switches them on or off for themselves. A storage service can only be used by
the owner, so for everybody else `service.about()` says that none is `ready`.

**Values.** `store.get(key)`, `store.set(key, value)`, `store.delete(key)`, `store.keys(start)`, and `store.all(start)` for many values at once, as an
object with their names. `start` limits both to names that begin with it. A value is anything that JSON
knows. Each addon only sees its own, on every device of a person the same.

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

### A database of its own

`store` is enough for a few values. For lists that people search and sort, an addon can have a whole SQLite database. The files in
`migrations` make its tables:

```sql
CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL, stars INTEGER NOT NULL DEFAULT 0);
CREATE INDEX notes_by_text ON notes (text);
```

Never change a file that you published. A later version adds another one, such as `ALTER TABLE notes ADD COLUMN …;`. Before an update is
installed, Veil tries the new files with a copy of the real entries. If one fails, the old version stays, and nothing is lost.

| Function of `host.db` and `veil.db` | Returns |
|---|---|
| `db.all(sql, values)` | All rows as objects |
| `db.get(sql, values)` | The first row, or `null` |
| `db.run(sql, values)` | `{ changes, lastId }` |
| `db.batch([[sql, values], …])` | The same for several statements. They happen completely or not at all |

```js
const found = await host.db.all('SELECT * FROM notes WHERE text LIKE ? ORDER BY id DESC LIMIT 50', [`%${word}%`]);
```

Always give values for the question marks instead of putting them into the text. A value is a text, a number, `null` or a `Uint8Array`.
Reading, changing, tables, indexes, views and triggers all work. What leads out of the one file is refused: `ATTACH`, `VACUUM INTO`,
extensions, virtual tables and nearly every `PRAGMA`.

### Files of its own

The library keeps files of any size on the computer, without loading them into the memory. It takes the same [kinds of files](#files) that
Veil knows, but no web pages and no programs.

| Function | Page | Program |
|---|---|---|
| `library.list({ search, kinds, start, limit })` | yes | yes. Returns `{ files, total, size }` |
| `library.about(id)` | yes | yes. A file has `id`, `name`, `kind`, `size` and `created` |
| `library.read(id, start, length)` | the bytes | an object with `bytes` |
| `library.add(name, data)` | a text, a `Blob` or bytes. Goes straight to the disk | a text or bytes |
| `library.keep(file, name)` | a file that the user handed over | give it the `ref` of the file |
| `library.rename(id, name)`, `library.remove(id)` | yes. The ending stays | yes |
| `library.open(id)` | the whole file as a `Blob`, up to 500 MB, for `URL.createObjectURL` | – |
| `library.save(id)` | lets the user download it, after a question | – |
| `library.create(name)` | – | begins a large file. Returns `{ write, finish }`, and it only counts after `finish()` |
| `library.fetch(url, name)` | – | only in tasks: loads a file from a server of your `network` list straight to the disk |

With `offer_files`, people find these files wherever Veil lets them choose one, next to those of the Gallery and Drop. No program of
yours runs for that, and nothing goes anywhere by itself. With `keep_files`, your addon appears under **Save in Veil** and
**Send to**. Your open page then hears `host.onChange` with `{ kept: id }`.

### A folder in the cloud

If the owner connected a storage service, your addon can keep files there. Add one setting of the kind `service`, and the owner chooses.

| Function | What it does |
|---|---|
| `service.about()` | `{ ready, name }`: whether a service was chosen, and what the owner calls it |
| `service.list()` | The files in your folder: `name`, `size` and `changed` |
| `service.read(name, start, length)` | A part of a file, up to 8 MB |
| `service.remove(name)` | Deletes a file there |
| `veil.service.send(file, name)` | Sends `{ id }` of your library or `{ ref }` of a handed-over file |
| `veil.service.bring(name, as)` | Only in tasks: brings a file into your library |

Your addon only reaches its folder `veil-addon-<id>` there. It never learns the address, the keys or the names of other files.

### FFmpeg

With `"programs": ["ffmpeg"]`, Veil offers people to set FFmpeg up with one click. Your program then says what it wants, and Veil starts it:

```js
const info = await veil.ffmpeg.about({ id });       // { duration, size, tags, video, audio }
const made = await veil.ffmpeg.run({                // Only in tasks. Progress shows by itself.
  inputs: [{ id, start: 5, length: 30 }],           // Files of your library, or { ref } of handed-over ones.
  options: ['-vf', 'scale=1280:-2,fps=30', '-c:v', 'libx264', '-crf', '23', '-c:a', 'copy'],
  name: 'short.mp4', library: true,                 // Without library, it is the file that the user gets.
});
```

`options` are those of FFmpeg, but only the usual ones for formats, quality, streams and pictures. Filters that open files, write files or
talk with the internet are refused, and so is every path. [`checked.py`](../src/veil/core/media/checked.py) has the whole list. There
is no way to start another program.

### Outside of your page

`badge('3')` shows up to 4 letters next to the name of your addon, on all devices and at once. `badge('')` removes them. Use it for news, and
remove it when somebody looks. `widget(name, { value, text, path, part })` says what a widget of your description shows on the homepage:
`value` is large, `text` small, `path` the place in your addon that opens, and `part` a bar from 0 to 1. `null` empties it. Veil remembers both, so nothing
of your addon runs while people look at the homepage. `host.badge` and `host.widget` do the same as `veil.badge` and `veil.widget`.

### Elsewhere in Veil

Since Veil 1.11.0, with `"sdk_version": 2`. Your addon says once what there is, and Veil keeps it and shows it when somebody looks. Nothing of your addon runs for that, so it costs
nothing while nobody uses it, and your addon does not learn who looked at what. Everybody who uses Veil has own entries.

```js
// In veil-addon.json:
"permissions": { "notifications": true, "dates": true, "search": true, "measures": true, "sharing": true },
"notifications": [{ "id": "report", "label": "Finished reports", "help": "Tells you when all files are counted." }],
"dates": [{ "id": "counted", "label": "Counted texts" }],
"measures": [{ "id": "words", "label": "Words counted", "unit": "words" }]
```

**Notifications.** `notify({ topic, title, text, private, path, key })` says something now and resolves to whether the person wants to hear it. `topic` is an `id` from your description, and
people can switch off each of them. `private` replaces the text on locked screens, `path` opens a place in your addon, and a note with the same `key` replaces the
old one. The name of your addon always stands next to it. `remind({ ...note, key, at })` does the same later, also if Veil was restarted by then: `at` is a `Date` or seconds since 1970, within two years.
The same `key` moves a reminder, `reminders.cancel(key)` takes it back, and `reminders.list()` shows what is to come.

**Dates.** `dates.set(feed, items)` replaces everything of one feed. An item has `title` and `day` such as `2026-03-09`, and if you like `time`, `until`, `text`, `path`, `icon` and `done`.
People choose in their calendar whether they want to see your feeds.

**Search.** `search.set(items)` replaces everything that the search over all of Veil finds: `title` and `path`, and if you like `text`, `words` that are looked at but not shown, and `icon`.
Opening a result calls `show(path)`. Fixed places on your page belong into `shortcuts` instead.

**Statistics.** `measures.add(measure, amount, day)` adds to a day, usually one to today. `measures.set(measure, { '2026-03-09': 4 })` says the values of some days, and `null` takes one away. A measure can have
a `unit`, up to 3 `digits`, and `average` if several days should not be added up. Only the statistics of this person show them, and no other addon gets them.

**Sharing.** `sharing.put({ id, title, detail, text, facts, pairs, data })` prepares something that the others can look at. `text` is Markdown, and `facts` and `pairs` are lists of two texts each. Then `host.sharing.choose(id)`
opens a dialog of Veil, in which the person chooses who may see it. Only that dialog gives it to anybody, and your addon does not learn to whom. Changes with `put` are seen at once, and `sharing.remove(id)` takes it away from
everybody. `sharing.list()` gives `{ id, title, created }` of everything that is prepared. With `data`, which is anything that JSON knows, the others can also keep a copy. It then waits in **their** addon: `sharing.received()` lists `{ id, title, created, data }`, and
`sharing.remove(id, { received: true })` removes it. Check `data` like something from the internet, because another person made it.

**Rest.** Veil puts addons to rest that nobody uses. `stayAwake(seconds)` asks it to wait for up to an hour, such as while somebody has only left the page for a moment. The last word counts, and `0` ends it. Tasks do not need it.

### Together with the rest of Veil

Since Veil 2.4.0, with `"sdk_version": 3`. An addon by other people can now do what the addons of Veil do. Whatever reaches further than your addon is decided by the person, in a dialog of Veil that your page cannot draw, press or cover.

```js
// In veil-addon.json:
"sdk_version": 3,
"permissions": { "language_models": true, "tools": true, "folders": ["places"], "network": ["media.example"], "resolve_links": ["media.example"] },
"settings_schema": [{ "name": "places", "kind": "folders", "label": "Folders to look into" }],
"tools": [{ "name": "look_up", "title": "Look up a word", "description": "Returns what a word means.", "inputs": { "word": { "type": "string", "text": "The word" } } }]
```

#### Language models

`host.models.choose()` opens a dialog with the models of this Veil: those on this computer, and those of services that the owner connected. It resolves to `{ id, name, where, sees }` or nothing. `where` is `here`, `home` or `cloud`, and for the last two the person agrees
that words leave this computer. `models.chosen()` lists what was chosen, and `host.models.forget(id)` ends it. Your addon never sees an address or a key.

```js
const [model = await host.models.choose()] = await host.models.chosen();
const { text, end } = await host.models.ask({ model: model.id, turns: [
  { role: 'system', text: 'Answer in one sentence.' },
  { role: 'person', text: 'What is in this picture?', pictures: [{ id: file.id }] },
], onText: soFar => fill(answer, soFar), signal: stop.signal });
```

A turn has the `role` `system`, `person` or `model` and a `text`. Turns of the person can have `pictures` from the library, the files that somebody handed over, or a chosen folder, if `sees` says that the model knows pictures.
Veil sends a smaller copy without the place where it was taken. `temperature`, `seed`, `longest` (in tokens) and `think` are optional. `end` is `done`, `too_long` or `stopped`. In the program, `veil.models.ask` works the same way in tasks, without `onText`.
If the owner changes the address of a service, the person has to choose it again.

#### Tools for language models

What `tools` in the description names can be used by the agent in a chat. People switch it on for a chat, and allow each use. An input has a `type` (`string`, `integer`, `number` or `boolean`), a `text`, and if you like `choices` and `optional`. Say `"changes": true` if a tool changes something.
The program has a function for each of them in the group `tools`, next to `routes` and `tasks`. It gets inputs that fit, and returns a text, or `{ text, title, path }` with a place in your addon that shows it:

```js
tools: { async look_up({ word }, veil) { return { text: `${word}: …`, title: word, path: `word/${word}` }; } },
```

The other way round, `host.tools.list()` names what the addons of Veil offer, in the words of the Model Context Protocol, and `host.tools.use(name, given)` asks the person. They see exactly what it is going to do, each time. It resolves to `{ text, title }`, or nothing if they did not allow it. Tools about
health, medicines and money, tools of other people's addons and those of servers are not on the list.

#### Folders of the user

`folders.list()` gives the chosen folders, and `folders.list(id)` what is in one: `{ folders, files, more }`. A file has `file`, `name`, `kind`, `size` and `changed`, and only files of the usual kinds are there. `folders.read(file, start, length)` reads a part, and `folders.keep(file, name)` copies it into the library.
Nothing can be changed or deleted there, links that lead out of the folder are left out, and a folder that is not chosen any more is closed at once. `host.view(files, start)` shows pictures and videos of the library or of a folder in the large viewer of Veil, whatever their size. `{ file }` stands for such a file wherever a function takes `{ id }` or `{ ref }`.

#### Files behind links

If your program knows how to find the files behind links of a website, other addons can use that. Veil calls `find` in the group `links` when somebody gives a fitting link to an addon that loads files:

```js
links: { async find({ url }, veil) { return [{ url: 'https://media.example/film.mp4', name: 'Film.mp4' }]; } },
```

It can return up to 200 files. Veil treats each address like one that somebody typed: only public servers, checked again after every redirect. `host.sendLink(url)` goes the other way and lets the person open an address in another addon, and `host.library.send(ids)` does it with files.

#### What Veil knows and can do

- `calendar.sources()` lists feeds with `source` and `feed`, and `calendar.read(source, feed, first, last)` gives their `items`. Days look like `2027-01-31`, and up to 400 fit into one question. `statistics.sources()` and `statistics.read(source, measure, first, last)` do the same with numbers.
- `captionsOf({ id })` gives the `descriptions` and `subtitles` that Veil has for a file that your addon may read.
- `speech.options()` names models and languages, and `host.speech.setUp()` helps to set it up. In a task, `veil.speech.write(file, { model, language })` gives `{ text, language, cues }`.
- `texts.languages()` and `host.texts.setUp()` are the same for reading pictures. In a task, `veil.texts.read(file, languages)` gives `{ text, width, height }`.
- `veil.ffmpeg.hardware()` names the encoders of the graphics card that really work on this computer, such as `h264_nvenc`. It needs the permission `programs`, and only works in tasks.
- `veil.wakeAt(time)` calls the function `wake` of your `tasks` once, 15 minutes from now at the earliest and within a year, also after Veil was started again. `null` takes it back. Nothing of your addon runs until then. Call it again in `wake` if it should go on.

#### Speaking instead of typing

With `"voice_input": true`, people can speak into the fields of your page. `searchField`, `searchBox` and the keyboard on the screen then have a microphone by themselves. For any other field, put `host.speakButton(input)` next to it, or call `await host.listen()`, which gives the words, or an empty text if somebody changed their mind.

Veil listens in a window of its own, which names your addon and waits until somebody presses **Start**. The person chooses whether the computer with Veil writes down the words or the browser does. Your addon only gets the words, and never the sound. `host.canListen()` says whether the device has a way to listen. It is `false` without the permission.

#### What stays closed

These have no function, on purpose: writing into folders of the user (people save files with `keepJob` and `shareFile`), devices and services in the home network, starting any other program, the tools of an agent without asking, and everything about health, medicines and money.

### What happens to it

What your addon keeps belongs to the owner. The lists and files can go into a backup, and come back from one. When people uninstall your addon,
they choose whether its data stays. If it stays, only the same addon from the same repository gets it back.

## Files

An addon never learns where a file is, and cannot look for files. The user hands them over in a dialog of Veil:

```js
const files = await host.chooseFiles({ kinds: ['image'], most: 10 });
const bytes = await host.readFile(files[0], 0, 1024 * 1024);
```

A file has `ref`, `name`, `kind` and `size`. `ref` only works in your addon and for the device on which it was handed over. The kinds
are `image`, `video`, `audio`, `text`, `book`, `deck`, `subtitle`, `backup` and `extension`, since Veil 1.9.0 `ebook` and `document`, since Veil 1.10.0 `table` and `export`, the export of a phone, and since Veil 2.4.0 `code`, such as Python or SQL. `fileField` is the usual part of a page with a button, a list and
the size of all files. Read large files in parts.

## Limits

| What | Limit |
|---|---|
| Package | 20 MB, 500 files, 40 MB unpacked |
| Values | 1000 with 256 KB each, 5 MB together |
| Database | 500 MB. Each question: 1000 statements, 10 seconds, 10,000 rows, 16 MB |
| Files in the library | 20,000 files, 4 GB each, 10 GB together. 8 unfinished ones at a time |
| Service | What the service allows. A page and `routes` move up to 32 MB at once, tasks any size |
| Requests | 4 at a time, 30 seconds, 1 MB to send and 10 MB to receive each |
| Reading a file | 8 MB at once. 500 handed-over files are remembered |
| `routes` | 30 seconds without a question to Veil, 60 seconds together. The answer has up to 8 MB |
| `tasks` | 5 minutes without news, 1 hour together or up to 6 if you ask for it. The file has up to 2 GB. 1 GB of the disk always stays free |
| Programs | 4 at a time for all addons, 256 MB of memory for values each |
| Cards | 1000 at once |
| Notifications | 30 in an hour, 100 planned reminders |
| Dates and search | 2000 dates for each feed, 5000 results |
| Statistics | 1000 days at once |
| Sharing | 100 prepared things and 100 copies, 1 MB each |
| Language models | 400 turns, 2,000,000 letters and 8 pictures for each question. 20 chosen models |
| Tools | 20 with 12 inputs each. A use has up to 15 minutes, and an answer up to 20,000 letters |
| Folders | 5000 entries of a folder at once |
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
  { "task": "report", "files": ["short.txt"], "answer": { "files": 1 }, "file": "words.csv" },
  { "tool": "count_words", "data": { "text": "one two" }, "answer": "2 words" },
  { "link": "https://media.example/watch/5", "answer": ["https://media.example/film.mp4"] }
]
```

`run`, `task` or `tool` names the function, and `data` is what it gets. `link` is an address for `find`, and the answer is a list of addresses. `answer` only has to contain what matters to you. `problem` is a part of the message if it should
fail. `files` lie next to the questions, and `file` is the name of the file that a task should make. The program needs Deno: set it up once in a Veil that you
opened with `try --keep some-folder`, or have it on your computer. The [example](example-addon) has such questions.

Folders whose name begins with a dot stay out of the package.

## Publish it

```mermaid
flowchart TB
  plan["Plan it<br>studio or addon.py new"] --> try["Try it<br>addon.py try"]
  try --> check["Check and test it<br>addon.py check, test"]
  check -->|something is wrong| try
  check --> pack["Pack it<br>addon.py pack"]
  pack --> push["Push the package<br>and addons.json"]
  push --> add["People add<br>your repository"]
  push --> list["Or: propose it for<br>the community list"]
  list --> read
  add --> read["They read what<br>it may do"]
  read --> use["They install and use it"]
  use -->|"new version, they decide"| read
```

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

### Into the community list

So that people find your addon by its name, propose it for the community list. It is a folder of this repository,
[docs/community](community/README.md), and everything works without a terminal:

1. Publish the source in a public repository with an open licence, and write its address into `homepage`.
2. Publish the package in the same repository. Give each version a file of its own, such as `my-addon-1.0.0.veiladdon`.
3. In Veil, open **Settings**, **Advanced**, **Open the studio**, **Share it**. Choose the package and paste its public address.
   Veil looks at it like the check on GitHub does, and writes the file for the list. `scripts/community.py add ADDRESS` does the same.
4. Drop this file into [the folder with the entries](https://github.com/lkotlarenko/Veil/upload/main/docs/community/addons), and choose **Propose changes**.

A check on GitHub answers after a few minutes. It compares the package with its checksum, reads the description, the licence and the
files, and never runs anything of it. Then a person looks at it. What they look for is written in [docs/community/README.md](community/README.md).

People see the list only after they switched it on. An addon from it has the sign **Community list**, one from elsewhere **Added by you**. The
question before the installation is the same for both, because no check can promise that an addon means well.

### What people can rely on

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
| `permissions.programs` | Any program that Veil can set up |
| `provides.files` | Kinds of files that it offers to other addons |
| `provides.keeps_files`, `provides.keeps_cards` | It takes files or cards from others. A list of kinds instead of `true` limits which files |
| `accepts_links` | It takes the address of a web page from others: `action` is what the button says, and `needs` a switch in its settings that must be on |

An addon by somebody else cannot use these fields, except for those that are also described above. How such an addon is built is described in
[How to add an addon](architecture/addons.md#how-to-add-an-addon). If you miss something in the SDK, open an issue. New services are better than exceptions.

## Versions of the SDK

Everything that worked with SDK 1.0 still works the same way. New permissions and fields are additions, and an older Veil says that it does not know them.

`sdk_version` says which rules a description follows. Version 2 came with the permissions of [Elsewhere in Veil](#elsewhere-in-veil), version 3 with those of [Together with the rest of Veil](#together-with-the-rest-of-veil), and nothing of the older versions stopped working. New functions, fields and icons can come with any version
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
| 1.3 | Veil 1.3.0 | `db`, `library`, `service`, `ffmpeg`, `badge`, `widget`, `onGamepad`, `needSpace`, `seconds` of tasks, `data` of `tellPages`, the fields `migrations`, `widgets` and `gamepad_actions`, settings of the kind `service`, the levels of risk, and many icons |
| 1.4 | Veil 1.4.0 | The fields `short_name` and `shortcuts`. A field with `data-search` is still the search of your page, and pressing the search button again leads to everything |
| 1.5 | Veil 1.5.0 | The field `tips`, the category `life`, and the kind of files `calendar`, which `accepts` can name |
| 1.6 | Veil 1.8.0 | Languages: the folder `locales`, `t`, `many`, `number` and `language`, also `veil.language`. The field `words` |
| 1.7 | Veil 1.9.0 | The kinds of files `ebook` and `document` |
| 1.8 | Veil 1.10.0 | The kinds of files `table` for `.xlsx` and `export` for `.xml` and `.zip` |
| 2.0 | Veil 1.11.0 | `"sdk_version": 2` with `notify`, `remind`, `reminders`, `dates`, `search`, `measures`, `sharing` and `stayAwake`, their permissions, and the fields `notifications`, `dates` and `measures`. Addons with `"sdk_version": 1` work as before |
| 2.1 | Veil 2.1.1 | `openFiles` |
| 2.2 | Veil 2.2.1 | `clockText`, `createSplit` |
| 3.0 | Veil 2.4.0 | `"sdk_version": 3` with `models`, `tools`, `folders`, `captionsOf`, `calendar`, `statistics`, `speech`, `texts`, `wakeAt`, `view`, `sendLink`, `library.send`, `ffmpeg.hardware`, the groups `tools` and `links`, their permissions, the fields `tools` and `accepts_links`, and settings of the kind `folders`. The owner can take permissions away again |
| 3.1 | Veil 2.5.0 | `charts`, `dayField`, `timeField`, `dayText` and `timeText` of the page |
| 3.2 | Veil 2.8.0 | `listen`, `canListen`, `speakButton`, `searchBox` and `searchField` of the page, and the permission `voice_input` |
