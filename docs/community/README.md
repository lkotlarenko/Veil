# The community list

Veil can show a list of addons that people made for each other. It is off until the owner of a Veil switches it on in **Settings**, **Addons**,
**Discover addons**. This folder is that list:

| Place | What it is |
|---|---|
| `addons/` | One file for each addon, named after its id: its *entry* |
| `addons.json` | All entries together. Veil loads this file |
| `packages/` | The package of the example addon. Your package stays in your own repository |

An entry is the description of the addon plus the address, the size and the SHA-256 of its package. So Veil only ever installs exactly the
file that was checked.

## Propose your addon

You need a free account on GitHub, and no terminal.

1. **Publish the source** in a public repository, with an open licence. Write the address of the repository into `homepage` of
   `veil-addon.json`.
2. **Publish the package** there as well, such as `my-addon-1.0.0.veiladdon`. Every version gets a file of its own.
3. **Make the entry.** Open **Settings**, **Advanced**, **Open the studio**, **Share it** in Veil. The Addon Creator does the same under **Check and share**. Choose the package, paste its
   public address, and save the file.
4. **Propose it.** Open [the folder with the entries](https://github.com/lkotlarenko/Veil/upload/main/docs/community/addons), drop the file there,
   and choose **Propose changes**. The answer of the check appears below your proposal after a few minutes.

With a copy of the source of Veil, one command does step 3:

```bash
python scripts/community.py add https://github.com/name/repository/raw/main/my-addon-1.0.0.veiladdon
```

For a new version, repeat steps 2 to 4 with a higher number. Whoever has the addon sees the update when they look for one.

## What the check looks at

The check runs on GitHub with the rules of the main branch, and can only read. It loads the package, but never runs anything of it.

- The entry follows the rules for descriptions, and the file is named after the id.
- The package has exactly the announced size and SHA-256, and its description says the same as the entry.
- The licence is an open one, and `homepage` leads to the source.
- Neither name nor id look like a part of Veil.
- People can read the program: no packed code in endless lines, no other programs, no hidden signs.
- An update has a higher version, and comes from the same account as before.

Then a person looks at the proposal. An addon is not accepted, or removed again, if it hides what it does, asks for rights that it does not
need, collects data, gets around copy protection, or brings content that others own.

**None of this is a promise.** Nobody can see every bad intention. That is why Veil locks addons in, and shows what each one may do
before it is installed.

## For maintainers

After accepting an entry, write the list again and commit it. A check on the main branch says if that was forgotten:

```bash
python scripts/community.py build
```

To remove an addon, delete its entry and write the list again. Veil then no longer offers it. Whoever has it keeps it until they uninstall it.
