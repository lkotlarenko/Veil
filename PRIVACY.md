# Privacy

Veil has no analytics, advertising or telemetry, and its authors receive no data
from it. The owner password is only used by your own copy of Veil.

## What stays on your computer

- A database in your user folder holds your sources, settings, saved items, pinned
  searches, avoided tags and background jobs. API keys and private keys in it are encrypted.
- A hash of your owner password is kept in the same folder.
- If several people use your Veil, everybody has an own database and own folders, and nobody sees the things of others in Veil: not in lists, not in the search, not in notifications. The owner sees
  names, on how many devices somebody is logged in, and which folders are open for them. The computer itself belongs to the owner, though, and whoever can use its user account can reach the files of all.
- When the owner deletes a person, their database, files, previews and key are deleted, also from data that waits after a restore. Backups that were made before still contain them.
- The address and browser type of logged-in devices are kept in memory only.
- Your own media files are never uploaded. Veil adds, renames, moves or deletes files in your folders only
  when you ask it to. Their names, sizes and dates are kept in the database, with your albums, tags and stars, and
  small previews in the cache folder. If a picture contains the place where it was taken, the Gallery only says that it does.
- Deleted files of the Gallery wait for up to 30 days in a hidden folder next to your others, see
  [the details](docs/CONFIGURATION.md#the-gallery-and-your-files).
- Your own themes, the choices for the homepage and the order of the navigation bar are kept in the database. Only if you let the most used tools come first, Veil
  also keeps one number and one time for each tool there. They are deleted when you choose your own order again.
- For **Settings, Statistics**, Veil counts for each day how often you opened a tool and how many of its tasks ended well. No names, words, files or times of the day are kept, and days older than
  ten years are deleted. The numbers are in your own database, and nobody else sees them in Veil, not even the owner. You can switch counting off and delete the numbers there. All other graphs are worked out while you look at them.
- **Server health** shows the owner what the computer does right now, which tools are awake and who is connected. It is measured while the page is open and never written down. To step back in time, Veil
  looks at how busy the computer is, and compares the names of running programs with those that the owner entered. These names are not stored, shown or logged.
- Notifications are off at first. The list stays in the database for up to 30 days, and no service of another company takes part. Your system may keep messages in a history of its own. If you do
  not want that, switch off the messages of the computer, or **Show details**. A backup contains which notifications you want, but not the list.
- What you type into the search goes to your own Veil and is not kept.
- Notes and shared texts are kept in the database. What you delete, or what deletes itself, is overwritten there.
- Pictures in Notes lie in a private folder with random names. The place, the time and the camera are removed. When no note and no shared text shows a
  picture any more, it waits for a day, so that you can take a change back. Then Veil deletes it when Notes changes or when it starts.
- Voice memos and sounds in Notes lie in such a folder, too, without names, places and pictures inside. A recording stays in your browser until you save it. They go with the note, like pictures.
- Speech is written down on this computer. The sound for that is deleted right afterwards. The text of a voice memo is kept with it. What the Editor wrote down is only in the memory and gone when Veil ends,
  unless you save it.
- **Speaking instead of typing:** if the computer with Veil listens, sound and words are only in the memory, apart from the samples in the folder of the task until they are read. Nothing is kept or logged. If your browser listens, its maker may get the sound. Veil says so before you choose it. Addons by others get the words, but never the sound.
- **Live Mode** opens the microphone when you start it, and closes it when you end or pause it, go to another page, or say nothing for two minutes. What you said becomes a normal message in your chat. The sound is not kept.
- **Reading aloud** keeps texts and sounds only in the memory, and gives each sound out once. With a service that you connected, the texts that you have read aloud are sent there. Your voice and its speed are kept with your profile.
- Frames for playing moving pictures and their small previews are kept in the cache of Veil. You can delete them at any time.
- **Fetch** keeps your links, the names of files and how far they are, until you remove them from its list. They are never part of a backup.
- **Text** keeps your recipes and which tools you pinned. A recipe contains what you typed into its steps, such as words to replace, but never your text.
  The patterns that you save stay in your own database, with their names and tags.
- **Feeds** keeps which websites you follow, their articles, and what you read or gave a star. Veil asks the servers of your feeds only when you want it or at the times that you chose. They see the address of your internet connection, but not your device, and get no cookies. Pictures come through Veil, without the invisible ones that only count readers.
- **Seek** keeps your search engines, rules, saved searches and collections, and, if you allow it, the last words that you searched for. A private search is not kept. Nobody else in your Veil sees any of this, not even the owner. Results are only in the memory, for five minutes.
- Scan keeps your photos and pages in its own folder. The place, the time and the camera are removed from them. Text is recognised on this computer, and no picture or text leaves it. The
  text stays in the database until you delete its page, and is part of a backup that contains the pages.
- Presets of the Editor are kept in the database, with the text of their watermark, but never with hidden places.
- **Descriptions of pictures** are made on your computer, and no picture leaves it. The texts, your notes and a checksum of each described file stay in your own database, and are part of a backup. Caption keeps small copies of the pictures on its page until you remove them.
  Other people in your Veil do not see any of this.
- **Subtitles** are written and translated on your computer. The sound for that is deleted right afterwards. The texts stay in your own database, as with descriptions.
- **Chat** keeps your chats, the words of attached files and small copies of attached pictures in your own database and data folder. With a model on this computer, nothing of it leaves it. What an agent did, and what it read for that, is kept with the chat and goes with it. Nobody else in your Veil sees your chats, not even the owner.
- **Media Downloader** remembers the newest 1,000 downloads with their addresses and names, for you alone. Clear the list, or switch the history off in the settings of the tool. Each saved file also holds the address of its page, so that you find it again. Whoever gets the file can read it. The Editor takes it out.
- **Addon Creator** keeps your projects in your own database, and nobody else in your Veil sees them. Nothing of them leaves your computer. A file that you save has the name that you wrote as its author, so choose one that others may see.
- **Compressor** compresses short parts of a video to check their quality, and deletes them right away. Up to four pictures of it are kept in a private folder for an hour.
- The Editor removes the details inside of pictures and videos unless you switch that off. It cannot remove what is part of the picture or sound itself: the name of the program that made it inside of MP3 and
  AAC sound, and technical notes inside of HEVC videos whose picture is copied.
- ZIP files you request are kept in a private folder for up to 6 hours.
- Files you upload to a tool are kept in a private folder for up to a day.
- Files in Drop lie in the data folder until you delete them, or for 24 hours or 7 days if you choose
  that. They go straight from one of your devices to your computer. They only go to a cloud if you choose one for Drop, see below. Only you
  see them. If the owner switches on the shared Drop, everybody sees the files in that one, and who added them. Unfinished files are deleted.
- **Cards** keeps your decks, your answers with their time, and pictures and sounds of cards on this computer. The
  import never loads anything from the internet: pictures that a package only links to are left out. An export
  contains what you learned only if you switch that on.
- **Meds** keeps your medicines, their schedules, what you took and when, your reasons and a photo of each box in the database and the data folder of this computer. The place, the time and the camera are removed from photos. Nothing of it goes
  to a doctor, a company or a register. What you print or save as a file is up to you. A notification outside of Veil never names a medicine. If you share a medicine with another person, they see its schedule, its supply, its photo and the doses of today, and nothing else. A backup contains all of this, so choose one with encryption.
- **Finances** keeps your accounts, entries, plans and photos of receipts in the database and the data folder of this computer. It never talks to a bank. Others only see a budget that you share, and never your accounts or entries.
- **Health** keeps what you drank, measured and wrote down, your habits and your cravings in the database of this computer. Nothing of it goes anywhere, also not for the tips, which are off until you ask for them. Another person who uses your Veil only sees a single habit that you share: its days and milestones, never your reasons or cravings. A notification outside of Veil and the calendar never say what a habit is about.
  A file that you bring from your phone is only read. What you save as a file is up to you. Backups contain Finances and Health, so choose one with encryption.
- **Calendar** keeps your events in the database, also copies of those from calendars elsewhere. The address and the password of a connection are encrypted, and are never sent back to a browser. A notification outside of Veil only names an event if you switch that
  on. Dates of your other tools are read when you look at them and are not copied.
- **Kana** keeps how well you know each character and which ones you mix up, when each one comes back, and your fastest typing of each day. It only speaks with voices that are on your
  device or that Veil calculates there, never with those that send the text to a company.
- **Math** keeps your last 100 calculations, results that you gave a name, and how you arranged the tools. You can clear them.
  What you type into the other tools never leaves the browser.
- **Tunes** keeps the names of your songs, playlists, which songs you like, and for each day how long you listened to which one. Your music files are never changed. Words of songs and covers come
  from your own files, and Veil never looks for them on the internet.
- **Books** keeps your shelves, marks, notes and reviews, and for each day how long you read which book. Reading aloud only uses voices that are on your device. Books that you add are copied into the data folder.
- **Docs** keeps your documents, older versions of them, the PDFs that you work on, and your signatures in the database and the data folder of this computer. A signature is a drawing, and
  whoever can use your user account or an unencrypted backup can see it.
- **Folio** keeps your library, the place in each chapter with its time, the history, bookmarks and notes on this computer,
  also downloaded chapters. Pages from the internet stay in the cache, up to 1 GB. Logins, cookies and settings
  of extensions are encrypted. A backup contains your library, but no passwords and no cookies.
- **Third-party addons** can keep their own values, a database and files on this computer, as far as you allowed that. When you uninstall one, you choose whether
  they stay. Its secrets, such as an API key, are encrypted.
- Text that you open from Drop or save to Drop passes through your computer. Everything else you do in
  **Text** never leaves the browser, see below.
- The certificate you can download contains no personal data.
- QR codes for other devices are drawn on your computer. No other service sees them.
- Before an update, Veil keeps one copy of its own data, for the case that the new version does not
  work. Your pictures, your videos, the files in Drop, the pictures and sounds
  of cards, and the chapters in Folio are not part of it.
- A backup that you make under **Settings**, **Backup & Restore** waits in a private folder for an hour, so that you can download it. An encrypted one contains your
  passwords and keys, and one without encryption contains none. But it does contain your notes, searches and lists, so anyone who has the file can read them.
- What you share with another person stays in your own data. They only see this one thing, after they accepted it, until you take it back. The list of what is shared is kept on the computer, with the title of each thing.
- A backup of the owner contains the data of everybody who uses this Veil, one of somebody else only their own. Passwords for logging in are in neither.
- **Security activity** keeps when somebody logged in or tried to, from which address in your network and with which browser, for 90 days and at most 200 lines for each person. Everybody sees only their own list and can clear it. The owner
  also sees wrong attempts at the profiles of others. What somebody typed is never kept.
- If Veil stops by itself, it notes when and where in the program that happened. These notes have no names, no addresses and no file names. **Create a bug report** shows you all of it, and nothing is sent.
- After you restore a backup, the data from before stays on this computer for 14 days, so that you can go back.
- **Uninstall Veil** asks whether to delete all of this. With **keep my data**, only
  Veil, its helper programs and the cache are removed.
- If Veil runs in the background, its messages are in a log file without addresses of
  devices, searches or passwords. Only the last two starts are kept.

## What stays in your browser

Theme, size of text, contrast, motion, blur, volume, the buttons of your gamepad, the look of subtitles and similar choices for this device, and which sources you used
last. If several people use one browser, it keeps these apart for each of them. Clear the site's data to remove them. The steps that you ticked off in the Guide are kept there, too. The Editor remembers your open pictures, videos and edits
until you close the tab, so that loading the page again loses nothing.

What you write, paste or open in **Text** is only in the memory of the open page. It is never sent anywhere, stored or
remembered: closing or loading the page again deletes it, so the browser asks first. Only **Save** writes it to a file. Passwords that Text makes are
only on that page, too.

The language is also in a cookie, so that the page for logging in can use it. If you use Veil as an app, the browser keeps one page that says that Veil cannot be reached, and nothing else.

Lists that older versions kept in the browser
are moved to your computer once.

## What other servers see

Veil contacts a remote source only when you add it, search it or view its media.
That server sees your IP address, your search terms and what you open. Your browser
gets the media from Veil, so sources receive no cookies or details from it. Opening
a source or post in a new tab visits that site directly.

Private remote access is off until the owner turns it on. Your devices then find each other with the help of the servers of Tailscale.
Tailscale knows your account, the names and addresses of your devices, and when they are connected. What you do in Veil is
encrypted from device to device, and Tailscale cannot read it. Veil itself sends nothing to Tailscale.

If you add something from the web to the Gallery, Veil contacts that address. If you keep only the link, Veil asks the
site again whenever you look at the picture. The site sees your IP address, but not which device you use.

The Media Downloader is off until you switch it on. Then it contacts the page whose address
you paste, and the servers from which that page gets its video. They see your IP address. Veil
sends no cookies and uses none of your accounts. The addresses and titles are kept in the list
of tasks on your computer, which holds the newest 64.

Fetch contacts the servers of the links that you look up or download, and those to which they redirect. They see your IP address, the name “Veil”
and which file you want. Veil sends no cookies, no logins and not the page on which you found the link, with two exceptions. If you sign in to a site, this site gets its own cookies and the name of the browser in which you signed in. And if you paste the page of a video,
the server of the video hears from which page it comes, as it would from a browser. You can sign out at any time.

Folio contacts a catalogue, a repository or a site only when you add it, open it, read from it, download from it or choose
**Check for new chapters**. They see your IP address and what you ask for. An extension decides which addresses it
needs. Your browser gets every picture from Veil. Your own files are never looked up on the internet.

If you open the verification window of Folio, a browser of your computer visits that site, with an empty profile. The site and its check see your IP address and what every website sees of a browser. Folio keeps the cookie of the passed check and the name of the browser,
encrypted and only for you, until you choose **Clear source cookies** or remove the extension. The profile is deleted when the window closes.

Tunes contacts the server of a podcast when you follow it, look for new episodes, or play or download an episode. If you switch on **Look for new episodes when I open Podcasts**, it also does so then,
at most once an hour. The servers see your IP address and which episode you want. Veil sends no cookies and nothing about what you listen to.

If you allow addons by other people, Veil contacts a repository when you add it, look for addons or install one. The community list is such a repository on GitHub. It is
off until you switch it on, and Veil only loads it while you look for addons. It sees your IP
address. An addon can contact the servers that you confirmed, or every public one if it says so before you install it. They get
what it sends, which can be anything that you type into it or hand to it. The requests come from Veil, without cookies or details of your
browser. Veil never looks for updates of addons by itself.

An addon with the permission for a cloud service can keep files in one folder at a service that you choose for it. Whoever runs the service can read them, and the
addon never learns your login. The page **Build an addon** in the settings works on your computer and sends nothing.

If you visit [the website with the demo](https://lkotlarenko.github.io/Veil/), GitHub sees your IP address like for any page there. The website sets no cookies,
counts nobody and loads nothing from other sites. What you do in the demo stays in the storage of your browser.

If you connect a service and let Drop use it, that service gets the files that you put into Drop from then on. They are not encrypted there, so
whoever runs the service could read them. It does not learn their names: a file has a random name there, and its real one stays in the
database on your computer. The service also sees your IP address, when files come and go, and how large they are. A copy stays on
your computer for an hour after a file was sent, and for a day after another tool needed it. When you delete a file in Drop, Veil deletes it at the service, too.
Without a connection, this happens as soon as there is one. When you remove a service from Veil, what is stored there stays.

When you search in Seek, each search engine that you chose gets your words, and sees the address of your internet connection, but not your device. It gets no cookies. Pictures come through Veil. If you read a page in Seek, its website sees the same address.
If a chat searches the web, your search engines get the words that the model chose for your question, and Veil opens up to three of the pages that they found. What it read there is sent to the model, so to a service, if you chose one.
An agent shows you the words before each search.

If you connect a service that describes pictures and choose it, a small copy of each picture that you let it describe is sent there, without the name of the file, the place and the camera. If you also switched on **Describe every picture that I open**, that
is every picture you open in the Gallery. Whoever runs the service can see them.

If you choose a service to answer in Chat, it gets your questions, the earlier messages of that chat, the instructions and the files that you attach. If you let it work as an agent, it also gets what the tools give back, such as the text of a note. Veil tells you this and asks before the first time.
A page that an agent opens sees your IP address and the address that was asked for. A server with tools gets what you allowed for each use. An addon by somebody else that you let use a service sends it what the addon decides, which can be everything that the addon may read.

When you look for a model, Hugging Face sees its name and your IP address, and so does the place where a file is downloaded from.

Calendar contacts a server only if you connect an account or follow an address, and then when you choose **Update now**, after a change of yours, or as often as you chose. The server sees your IP address, the name “Veil”, the name of your
account, and the events that you add or change in its calendars. It never learns about your other calendars or the dates of your other tools. Your password only goes to the server that you typed in,
and to others of the same service. Pictures, links and attachments in events are never loaded.

If you switch on automatic backups, the service that you choose gets a backup each time. With encryption, whoever runs it sees only the name of the file, its size,
the version of Veil and the time. Without encryption, they can read everything in it, such as your notes, but no passwords or keys. Nothing is sent as long
as this is off.

If you set up FFmpeg, yt-dlp, Deno, the languages for reading text or the models for speech, Veil downloads them from GitHub, PyPI, Hugging Face or
ffmpeg.martin-riedl.de. That server sees your IP address and which program, language or model you fetch.
Veil never looks for updates of these programs by itself.

If you look for updates of Veil or yt-dlp, Veil asks GitHub. GitHub sees your IP address, but
neither your version nor anything else about you. Veil only asks when you click, or once a day after you
switched on **Check for updates daily**. That is off by default.
