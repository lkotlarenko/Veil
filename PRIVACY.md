# Privacy

Veil has no accounts, analytics, advertising or telemetry, and its authors
receive no data from it.

## What stays on your computer

- `sources.json` holds your sources, optional API keys and local folder. Git
  ignores it and the release packer refuses to include it.
- Your own media files are read, never changed or uploaded.
- ZIP files you request are kept in a temporary folder and then deleted.

## What stays in your browser

Saved items, pinned searches, recent searches, volume and blur settings. Saved
images may also be cached there. Clear the site's data to remove all of it.

## What other servers see

Veil contacts a remote source only when you add it, search it or view its media.
That server sees your IP address, your search terms and what you open. In 0.9.25
your browser loads remote media directly from the source.
