# Translating Veil

Veil speaks English, Brazilian Portuguese and Spanish. You can correct a translation or add another language without knowing how to program.
The words are in plain text files, and one command tells you what is missing.

If you only found a wrong word, [open an issue](https://github.com/lkotlarenko/Veil/issues) with the page, the text and a better one.

## Where the words are

The English text is the key, and the translation stands behind it:

```json
"Save to Gallery": "Salvar na Galeria",
```

| File | What is in it |
| --- | --- |
| `src/veil/locales/languages.json` | The languages, each with its own name |
| `src/veil/locales/<language>.json` | Veil itself: `home` for what every page needs, `shell` for settings and other pages, `program` for messages |
| `src/veil/addons/<tool>/locales/<language>.json` | One tool: `page` for what it shows, `program` for its messages, its description and words for the search |
| `docs/site/demo/locales/<language>.json` | Texts that only the demo on the website has |
| `docs/site/download/locales/<language>.json` | The download page of the website. In its `index.html`, the English texts stand in `[[` and `]]` |
| `src/veil/whats_new.json` | What is new in this version |

English has no file, because it stands in the program. A text without a translation appears in English, so Veil also works with a language that is not finished.

## Correct a translation

1. Find the text in the files above and change what stands behind the key. Never change the key.
2. Run the check, as described [below](#the-check).
3. Send a pull request. [CONTRIBUTING.md](../CONTRIBUTING.md) says how.

## Add a language

1. Add it to `languages.json` with its code and its own name, for example `"fr": "Français"`. A country is only needed if the language differs from one to another, as in `pt-BR`.
2. Run `python scripts/i18n_check.py --write`. It makes all files, with every text and an empty translation.
3. Translate. `python scripts/i18n_check.py --missing fr` prints what is left.
4. If your language has more than one form for "many", or only one form at all, add it to `FORMS` in `scripts/i18n_check.py`. The names of the forms are those of
   [Unicode](https://www.unicode.org/cldr/charts/latest/supplemental/language_plural_rules.html): `zero`, `one`, `two`, `few`, `many` and `other`. Look whether `_FORMS` in
   `src/veil/core/i18n.py` knows the rule of your language, and add it if not.
5. Run the check and the tests.

Arabic, Persian, Hebrew and Urdu turn the pages of Veil around, because people write them from right to left (`kit/i18n.js`). None of the languages so far does this, so
look at every page if you add the first one.

## Rules for the texts

- **Places for values** such as `{0}`, `{name}` or `{n}` stay exactly as they are. You may move them to where your language needs them.
- **Texts about a number** have one text for each form:

  ```json
  "{n} files": {"one": "{n} archivo", "other": "{n} archivos"}
  ```

  The form for one may leave out `{n}`, for example "Found once."
- **Names stay**: Veil, Drop, Fetch, Folio, Tunes, Docs, Kana, Boards and Media Downloader. Other tools have a name in your language. Use the same one everywhere.
- **Signs of the text stay**: `**bold**`, a line break as `\n`, and quotation marks around the names of buttons. A button in quotation marks has the same name as the real one.
- **Short texts are often buttons.** Look for a short word. The check complains if one becomes much longer than in English.
- **Words for the search** are lists without commas. Do not translate them one by one, but write what people would type.
- Be calm, friendly and plain. Say what happened and what to do next. Avoid words that only people who know computers understand.
- Speak to one person, as you would to a neighbour: "você" in Portuguese, "tú" in Spanish.
- Choose words that do not say whether somebody is a man or a woman, where your language allows it.

Two texts that are the same in English share one translation. If your language needs two different words, the English text has to become clearer. Say so in an issue or change it in the code.

## Words that Portuguese and Spanish use

| English | Português (Brasil) | Español |
| --- | --- | --- |
| Settings | Configurações | Ajustes |
| Homepage | página inicial | página de inicio |
| tool, addon | ferramenta, complemento | herramienta, complemento |
| device, computer, phone | dispositivo, computador, celular | dispositivo, equipo, teléfono |
| file, folder | arquivo, pasta | archivo, carpeta |
| log in, log out | entrar, sair | iniciar sesión, cerrar sesión |
| password, passphrase | senha, frase secreta | contraseña, frase secreta |
| save, delete, remove | salvar, excluir, remover | guardar, eliminar, quitar |
| undo, redo | desfazer, refazer | deshacer, rehacer |
| share, download, update | compartilhar, baixar, atualizar | compartir, descargar, actualizar |
| owner | proprietário | propietario |
| gamepad, stick | controle, analógico | mando, joystick |
| Finances: entry, budget, account | lançamento, orçamento, conta | movimiento, presupuesto, cuenta |
| Health: habit, note | hábito, anotação | hábito, anotación |
| Cards: deck, card, review | baralho, cartão, revisão | mazo, tarjeta, repaso |

## The check

You need Python 3.11 or newer. The check itself needs nothing else.

```bash
python scripts/i18n_check.py
```

It finds texts without a translation, translations that nobody uses any more, wrong places for values, missing forms, spaces at the ends, texts that are too long for a button, and the same
text with two translations. Every change on GitHub runs it. Two groups of tests then open every page on a small phone, with normal and with the largest text: once with the real translations,
and once with texts that are a third longer than the English ones.

```bash
python -m pytest tests/test_i18n.py tests/test_ui_languages.py tests/test_ui_translations.py
```

To see your work, start Veil and choose the language in **Settings**, **General & Appearance**, **Language**.

## Texts in the code

Everything people can read is marked, so that the check finds it:

- In pages: `` t('Save') ``, `` t`Saved to ${name}` `` and `many(count, '{n} file', '{n} files')` from `kit/i18n.js`.
- In the program: `t("Saved to {name}", name=name)`, `many(count, "{n} file", "{n} files")` and `N("Save")` for texts that are written down before anybody asks, from `veil.core.i18n`. Messages of a `Problem` need no mark.
- Mark whole sentences. Pieces that are put together only work in English.

Addons by other people bring their own words. [ADDON_SDK.md](ADDON_SDK.md) says how.
