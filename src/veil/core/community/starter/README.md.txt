# §name§

§description§

An addon for [Veil](https://github.com/lkotlarenko/Veil).

| File | What it is |
|---|---|
§files§

## Put it into Veil

1. Pack everything in this folder into a ZIP file, so that `veil-addon.json` lies at the top of it.
2. Change the ending of the file from `.zip` to `.veiladdon`.
3. In Veil, open **Settings**, then **Addons**. Allow addons by other people, choose **Install from a file** and pick it.

Did you change something? Pack it again, and install the file once more.

## Work on it faster

With a copy of the [source of Veil](https://github.com/lkotlarenko/Veil) next to this folder, one command looks for mistakes and opens the
addon in a private Veil. It loads the addon again whenever you press Enter:

```bash
python scripts/addon.py try ../§id§
```

//? program
This one asks the program the questions in `.tests/questions.json` and compares the answers:

```bash
python scripts/addon.py test ../§id§
```

//.
## Offer it to others

This command writes the package and `addons.json`:

```bash
python scripts/addon.py pack ../§id§
```

Put both into a public repository on GitHub together with the rest. People then add its address in Veil. The
[guide](§guide§) explains everything, also how you propose your addon for the community list.
