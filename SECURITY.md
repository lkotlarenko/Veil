# Security policy

*This describes Veil 2.9.0.*

## Report a vulnerability

Please report privately with
[GitHub private vulnerability reporting](https://github.com/lkotlarenko/Veil/security/advisories/new).
Do not open a public issue. Include the version, the steps to reproduce the
problem and its effect. Leave out real passwords, API keys and private file names.

Only the newest release receives security fixes. **Do not use 0.10.0 or older on
a network:** 0.10.0 does not encrypt its traffic, and older versions have no real login
for network devices.

## Use in your network

By default only your own computer can reach Veil. You can allow other devices with the
switch **Allow devices on my Wi-Fi**, once you have an owner password. A device then needs
that password or a QR code that you show it.

Traffic to other devices is always encrypted with a certificate that Veil makes itself.
Until a device trusts that certificate, its browser shows a warning.

> [!IMPORTANT]
> A browser warning means the device cannot tell your Veil from someone who pretends to
> be it. Connect new devices only in a network you trust, such as your home. Then choose
> **Remove the browser warning** on the device. To be sure that you install the right
> certificate, compare its fingerprint with the one shown on your computer.

- A QR code or six-digit code logs a device in, with the profile of the person who shows it. For somebody else, add an own profile under **Settings**, **Users**.
- Never forward Veil's port to the internet. For access from outside, use the [private way](#from-outside-your-home) or a VPN such as WireGuard.
- Do not reuse a password that protects something else.

## From outside your home

Under **Settings**, **Phone & Remote Access**, the owner can turn on private remote access. It uses
[Tailscale](https://tailscale.com), a program of another maker that you install yourself. Your devices then reach Veil from
mobile data, or in a Wi-Fi that keeps devices apart. No port of your router is opened, and Veil never listens to more than before.

- Tailscale passes requests on to the address of this computer that only this computer can use (`127.0.0.1`), and only to the port of Veil.
- **Nothing is public.** Veil never uses Funnel, subnet routers or exit nodes. It can only ask Tailscale a few fixed questions, and everything else is refused before the program starts. After turning it on, Veil looks whether the address is private, and takes it back if it is not. Visitors from the public internet get no answer.
- **Everybody still has to log in.** Tailscale names the user in a header. Veil ignores it. Passwords, limits for guesses, sessions and the separation of people work as in your home network.
- **A request that was passed on never counts as this computer**, whatever address it names. Veil only takes it if the switch is on, if it names exactly the address that you turned on, and if it comes from a device in your Tailscale network. It then counts as that device. Without this, a device outside could pretend to sit at your computer and ask for a new password.
- **Turning it off** ends the access in Veil at once, and then removes the entry of Veil in Tailscale. Entries of other programs stay as they are. Tailscale remembers its entries when Veil is closed. If the port of Veil changes, Veil corrects its entry.
- On Linux, only an administrator may change Tailscale. Veil can ask the system to allow that for your user account. The system then asks for your password itself. From then on, programs of your user account can change all settings of Tailscale, not only Veil.

Whoever can sign in to your Tailscale account can reach the login of Veil. The name of your computer in Tailscale is part of its
certificate, and certificates are listed in public. Choose a name there that says nothing about you.

## Where the walls are

```mermaid
flowchart TB
  subgraph home["Your home network"]
    phone["Your phone or tablet"]
    other["Any other device"]
  end
  subgraph pc["Your computer"]
    guard["Checks of every request<br>address, login, origin, token"]
    veil["Veil and its tools"]
    vault["Secrets<br>encrypted"]
    folders[("Folders<br>that you chose")]
    subgraph locked["Locked in, each in a process or frame of its own"]
      guests["Addons by other people<br>page in a frame, program in Deno"]
      ext["Extensions of Folio<br>WebAssembly in Deno"]
      readers["Readers of pictures, PDFs,<br>books, documents and archives"]
      dl["Media Downloader"]
    end
    out["One way out<br>public addresses only"]
  end
  internet(["Public internet"])
  phone -->|"HTTPS, with password or QR code"| guard
  other -.->|"no login, no entry"| guard
  guard --> veil
  veil --> folders
  veil --> vault
  veil <-->|"questions with limits"| locked
  veil --> out
  out --> internet
```

What is locked in has no way of its own to your files or the internet. It asks Veil, and Veil checks each question. The one exception for addresses in your home is a storage
service that you connect yourself, see [below](#what-veil-protects-against).

**A new device** gets in like this:

```mermaid
sequenceDiagram
  participant O as You, logged in
  participant V as Veil
  participant D as New device
  O->>V: Connect a phone
  V-->>O: QR code and short code, for two minutes
  O->>D: Scan the code
  D->>V: The code, over HTTPS
  V->>V: Right, in time, not used before?
  V-->>D: Logged in, and the code is worthless now
  Note over V,D: After five wrong guesses, the code is worthless too
```

**An update** passes two gates. The first is a person, the second is your own Veil:

```mermaid
flowchart TB
  tag["Tested version"] --> build["GitHub builds the installers<br>and writes down their origin"]
  build --> list["List with size and<br>SHA-256 of each file"]
  list --> human{"The owner of Veil<br>approves by hand"}
  human --> sign["Ed25519 signature"]
  sign --> release["Release"]
  release --> yours{"Your Veil checks the signature,<br>dates, size and SHA-256"}
  yours -->|right| try["Tries the new version<br>with a copy of the data"]
  yours -->|wrong| none["Nothing happens"]
  try -->|works| new["New version"]
  try -->|does not work| old["Old version and old data"]
```

## What Veil protects against

| Threat | Protection |
|---|---|
| Other devices use Veil without permission | Every request needs a login, except the page itself, the login and a health check. Network access needs an owner password |
| Somebody who uses the same Veil and looks for the things of others | Each person has an own database, own folders and an own key for secrets, so a mistake in one question cannot show the data of somebody else. Only the session on the computer says who somebody is, never an address, a header or a message. What belongs to somebody else gets the same answer as what does not exist. The caches of a shared browser are kept apart, too |
| Somebody who got one thing and wants more | A share names one thing, one receiver and one mode, and is looked up again for every request. The receiver never sends an id of the giver's data, only that of the share, and files only by names that the thing itself lists. Before the answer "Accept", after it was taken back, for a third person and for a file outside of it, the answer is the same as for something that does not exist, or a refusal. Shared files are never kept by the browser, and nothing is ever opened as a page |
| Somebody who uses the same Veil and wants to change the computer | Everything about the network, certificates, updates, programs, addons, services and folders is refused with `403` for everybody but the owner. Their tools reach no server in your home network and get no keys from the environment of Veil |
| Somebody who uses the same Veil and wants to see how others use Veil, or what the computer does | Statistics are counted in the database of each person and only answered to that person. Server health and the choices for memory and speed are refused with `403` for everybody but the owner |
| A tool or person at rest that somebody else wakes up | The login, the CSRF token and whether the tool is on are checked before anything wakes up. The space of a person only opens for a session of this person, or for a reminder that this person has planned |
| Large tasks that make the computer unusable | Helpers of Veil have a low priority. While other programs need the computer, tasks run one after the other with fewer processor cores. The limits for time, memory and disk always stay the same |
| Subtitles that are written where they should not be | Only next to a video that this person may change, only as a subtitle file, up to 8 MB, and never over a file that exists |
| Pictures that a person should only look at | The owner opens each folder, only to look or also to change. The part of Veil that reaches files checks this every time, after links are followed. Without it, a person sees no folder |
| Guessing the password or the code of another person | Wrong passwords are counted for each profile and address, and together for all addresses. A code for a new password works once, for a day, and ends after 10 wrong guesses. An answer takes just as long for a profile that does not exist |
| Devices that listen in on your network | HTTPS for every other device. Plain HTTP is only answered on this computer |
| A stolen certificate authority | It can only vouch for local names and private addresses, never for public websites |
| Someone else choosing the password first | Setup and resetting a forgotten password need a one-time code that only appears on this computer |
| Somebody copying the QR code or guessing the short code | Both work once and for two minutes, only while the owner is connecting a device. Five wrong guesses end them. Veil draws the QR code itself and keeps only hashes |
| Password and code guessing | Waiting times for each person, for each address and for all addresses together. Each one is twice as long as the one before, up to a limit. They end by themselves. Those for a person and for all addresses do not hold on the computer where Veil runs, or for devices from which this person logged in before, so nobody can lock you out. New passwords that are easy to guess are refused with a reason. **Security** in the settings shows who logged in and who tried |
| Stolen data files | API keys and private keys are encrypted, see below. Passwords are stored as salted scrypt hashes, session cookies as SHA-256 hashes in memory |
| Hostile websites in your browser | Checks of `Host` and `Origin`, a CSRF token, and `HttpOnly`, `SameSite=Strict` cookies. This also stops DNS rebinding |
| Sources that point Veil at your private network | Only public addresses are contacted, every redirect is checked again, and the connection goes to the checked address |
| A service that points Veil at your computer or your network | Addresses of Veil itself, link-local ones and those where clouds keep secrets are always refused. This computer is refused, too, except for a program that describes pictures, if the owner switches that on for this one service. Veil then only goes to `127.0.0.1` or `::1`, whatever a name server says, and never to its own port. A device in your home network needs a switch, and so does a connection without encryption, which is never possible to the internet. All addresses of a name are checked, the connection goes to the checked one, and redirects are never followed |
| Passwords and keys of services | They are encrypted like all secrets, never sent to a page and never part of a message. If somebody changes the address of a service, the password has to be entered again, so that it cannot be sent to another server |
| Losing or mixing up files at a service | Each part of Veil only works in a folder of its own, such as `veil-drop`. A small file in it says to which Veil it belongs. Veil refuses a folder that is not empty and has no such file, or that belongs to another Veil. Names are checked, so none can lead out of the folder |
| Harmful files in Drop at a service | They still pass through Veil and leave it as a download of unknown type. A file whose size has changed is refused |
| A stolen backup | An encrypted one uses AES-256-GCM with a key made from your passphrase by scrypt. A wrong passphrase, or a changed, cut or reordered file, is refused. One without encryption is rebuilt without the passwords, keys and login data of your sources, services and addons |
| A backup made to do harm | Nothing from it is used directly. Another process copies only plain rows of tables that Veil knows into a new database. Paths, links, double names, wrong checksums and too much data are refused. The owner password, certificates, access from the network and addons by others never come from a backup |
| A restore that goes wrong | The data from before is kept. If Veil does not start or does not work with the restored data, it goes back by itself |
| Losing old backups at a service | Veil deletes only files with the exact name of its own backups from this computer, and only after a new one has arrived and was checked. If a backup fails, nothing is deleted |
| Oversized or endless answers | Limits on size after unpacking, on time, on connections and on disk use |
| Harmful files from sources | Only known image and video types pass. SVG is refused. Pages run no inline scripts |
| Uploads to Drop that fill your disk | The whole size is reserved before a file arrives, in one step, so devices that send at the same moment cannot pass the limit together. Veil then counts the real bytes, whatever was announced, and looks at the disk before each write. One byte too much, or less than 1 GB free, ends the upload and deletes it. At most 500 files |
| Unfinished uploads that pile up | They are deleted when they are stopped, after 5 minutes without news, and whenever Veil starts |
| Files in Drop that contain a web page or a script | They only ever leave as a download of unknown type, with a policy that allows nothing. So an HTML or SVG file from another device never runs with the rights of Veil. Only known pictures, videos and sound can be opened, never SVG |
| File names that lead elsewhere or deceive | In Drop, a name is only text in the database. On the disk, a file has a random name that only your user account can read. Paths, leading dots and hyphens, and signs that hide the real ending are removed |
| Access to files outside your folders | Clients only send numbers and random ids. Real paths never leave Veil, and links that leave a folder are refused. There is one exception: while choosing a folder, the owner may type its address. Veil refuses network addresses, `..`, hidden folders and folders of the system, looks at where links lead, and then only shows the folder. The owner still has to choose it |
| Losing files in the Gallery | Changing files needs a click for each action. Veil never writes over a file. Moving to another drive makes a copy, compares its size and only then removes the original. Only the Compressor can put a smaller file in the place of an original, after somebody confirmed it: path, size and time of change have to be exactly as when the smaller file was made, the person has to be allowed to change the folder, and no other file may have the new name. The original is on the list of deleted files before it moves, and the finished file only then gets its name, so it can always be brought back Deleting moves the file into a hidden folder first |
| Names that lead elsewhere when a file is renamed or moved | A new name loses every sign that could be part of a path and keeps its ending. A folder is chosen by number, and links in it are refused |
| Pictures from the web that are something else | Public HTTPS addresses only, checked again after each redirect. The type and the first bytes must be those of a known picture or video. Pages and SVG are refused, whatever they call themselves. A link is opened by Veil, so the site gets no cookies and does not see the device |
| Harmful subtitles | Veil takes only times and plain text from a file, and leaves out styles, drawings and markup. The page shows the rest as text. Size, lines and length are limited |
| Harmful themes | A theme is a few checked values: four colours, the roundness and two choices. It never contains styles, and anything unknown is refused. The page works out all other colours and corrects those that would be hard to read |
| Saving files into your folders | Only into folders you chose for the Gallery, in a folder with the name of the source. Links that lead elsewhere are refused. A file is written under a temporary name, must begin like a picture or video, and never replaces another one |
| A changed or fake download of FFmpeg, yt-dlp or Deno | Veil only fetches these programs when you click **Set up**. The address and SHA-256 of each one are part of Veil. Anything else is deleted before it is unpacked or started |
| Fake or changed updates | Every update needs a valid Ed25519 signature of a key that is part of Veil, over a list with the exact size and SHA-256 of each file. Veil checks it before it reads the list, and only fetches from the release pages of Veil and yt-dlp. The private key is not on any build computer: signing needs an approval by hand |
| Old updates offered again | Every list has a number that only goes up and a last day. A signature for Veil cannot be used for yt-dlp, or the other way round |
| Harmful archives in an update | Paths that leave the folder, links, double names and more data than announced are refused. An update goes into a folder of its own and never over the version that runs |
| Updates that do not work | The new version gets one try of 90 seconds, with a copy of your data kept aside. If it does not answer, Veil returns to the old version and data and never tries that version again by itself |
| Broken or hostile pictures in your folders | Pictures are read in separate processes with limits for time, memory and size, which cannot write files on Linux and macOS |
| Harmful edits, presets or watermarks | Every edit is checked against a fixed list of names and limits. A watermark is short plain text, or a picture named by a reference that Veil looks up again, never by a path. Text only ever becomes pixels. Drawing happens in the separate processes for pictures |
| A PDF that attacks the program that opens it | PDFs are only opened in a separate process with limited memory, time and size of files. Scripts in them never run |
| A PDF that tells more than its pages | Everything that PDF makes is new and searched for hidden details. If one is left, there is no result |
| A note or a shared text with hidden commands | It is only ever shown as text. Links lead to `http` and `https`, open in a new tab, and learn nothing about Veil |
| A picture in Notes that is something else | A separate process without rights opens it, writes a new one, and only that is kept: a JPG, PNG or WebP with a random name. SVG, pages and files that are two things at once are refused or lose everything but the picture. A note names a picture by its number and can never load one from the web |
| Links in Fetch that lead into your network | Every connection, also each part of a file and each redirect, goes to a public address only, on the usual ports 443 and 80. Your own network, this computer and the addresses of cloud services are refused each time. An encrypted address never leads to one without encryption |
| Servers that lie to Fetch | Each part must be exactly the one that was asked for, of the same version and size. Otherwise the file starts again, or ends with a message. Names lose everything that could be a path or hide an ending. A file only gets its name when it is complete and its checksum fits, and it never replaces another one. The size, the disk and the number of attempts have limits |
| A login for a site that gets to somebody else | You sign in in a browser of your own, with an empty profile that is deleted afterwards. Veil never sees the password. It keeps only the cookies of this one site, encrypted and only for you, and shows them to nobody. They go along with encrypted requests to this site alone, not to another one after a redirect, and are never part of a backup without encryption |
| Harmful archives in Fetch | Unpacking counts every byte while it is written. Paths that leave the folder, links, devices, double names, passwords, too many files and archives that grow without end are refused, and nothing of them stays. The right to be started as a program is not taken over |
| Harmful edits of sounds | Like those of videos: only checked numbers and choices reach FFmpeg. The only words are title, artist and album, each as one line of plain text |
| HTML and data that you paste into Text | HTML is read in a document in which nothing runs or loads. What comes out is written new from a short list of elements, with links to `http`, `https` and `mailto` only. The readers for JSON, YAML, TOML and tables have limits for size and depth, know no commands, and refuse what they do not support |
| Passwords that somebody could guess | Text takes chance from the browser's source for secrets, never from the simple one, and every sign and word is equally likely. The strength is calculated from how the password was made |
| A text that was encrypted in Text | AES-256-GCM or ChaCha20-Poly1305, with a new nonce and salt every time. The key comes from the password with PBKDF2, SHA-256 and 600,000 rounds. Every change is noticed. Text, password and key never leave the browser. A weak password can still be guessed, so Veil offers to make a strong one. Codes and old ciphers are marked as not for secrets |
| A photo that attacks the program that opens it | A separate process without rights opens it and writes a new picture. The answer of the browser is treated the same way |
| Sharing a place, a camera or a name by accident | The Editor removes all details of pictures and videos unless you switch that off. Only parts from a list of known ones are copied, so unknown notes, second pictures and data after the end stay out |
| Reading a hidden place of a picture again | The place is replaced at full size before every other step. Pixelate and blur keep at most two rounded colours along the longer side. Small copies of the original are never carried over |
| Texts in details of a file that become more than text | The names of the fields are fixed, and each value is one argument of its own. Control characters and those that turn text around are removed |
| Moving pictures made to fill the memory, or that lie about their size | Size, frames, length and all pixels together are checked from the lists in the file before anything is decoded, and again for each frame. A process with limits for memory and time decodes one frame after another |
| Moving pictures that let FFmpeg read something else | It only gets a copy that Veil wrote itself, and may only read that format from the disk |
| Harmful edits of videos | A page only sends numbers and choices from fixed lists, never words for FFmpeg. Veil checks each one and writes the filters itself. A video is named by a reference that Veil looks up again. At most 100 parts, and 12 hours for each export. Damaged or empty videos end with a message, and a stopped or failed export leaves nothing behind |
| Text that tries to take over the page | Text only ever becomes text on the page, never HTML. The policy of the page forbids scripts from anywhere else |
| Texts and patterns that would never end | All work with text happens in workers of the browser, with up to 2,000,000 characters. Veil stops a pattern after 2 seconds and everything else after 8, together with its worker. The page and the computer with Veil keep working |
| Cards that contain a web page, a script or a hidden address | The server turns the text of a card into a tree of allowed elements and drops everything else: scripts, styles, frames, forms, SVG, events, and addresses that are not `https` or `http`. The page builds elements from that tree and never reads text as HTML. Pictures only come from Veil, so opening a card tells nobody anything |
| Calculations that are a program, or never end | Math reads what somebody types with a small parser of its own. It only knows numbers, signs and a fixed list of functions, and never runs text as code. Length, depth, exponents and digits have limits, and it stops after 0.4 seconds. The server only keeps results that are plain numbers |
| Addons that fill or change your cards | An addon must declare that it makes cards, and goes through the core. It only reaches cards that it made itself. Text and pictures are checked like those of a stranger, and a card that you rewrote or moved stays as you left it |
| Hostile packages of cards | The database of a package is opened by a separate process, read-only, without extensions, and only in real tables with real columns. Views, triggers, calculated columns and broken files end with a message. That process has limits for memory, time, entries and bytes after unpacking. Names in the archive never become paths. Everything is checked again before one single step writes it into Veil, so a stopped or failed import changes nothing |
| Pictures and sounds of cards | Only known types, recognised by their first bytes and never SVG. They have random names on the disk, readable only by your user account, and leave Veil only after a login, with a policy that allows nothing. 2 GB together to begin with, and 1 GB of the disk stays free |
| Broken or hostile comics and books | CBZ and PDF files are opened by a separate process with limits for time, memory, entries and size, which cannot write files on Linux and macOS. Names in an archive never become paths. Pages leave it only as pictures |
| Broken or hostile e-books | A separate process with limits for time, memory and size opens them. Their pages are never sent to your browser as they are: Veil only takes over texts, a few looks, pictures and links, and builds the page anew. Scripts, forms, frames and addresses that load something have no way in. Books that a shop has locked are not opened |
| Music files that attack the program for their names | A separate process reads names, covers and lyrics, with limits for time, memory, texts and pictures. It never writes, and pages show the texts only as text |
| Podcasts that point Veil at your private network, or never end | Public addresses only, checked again after each redirect. The list of episodes may not define anything, so it cannot grow without end or read files. Lists, episodes and pictures have limits for size |
| Tables made to do harm | A separate process with little memory and time opens `.xlsx` files, and only takes over the values of cells. Formulas and macros never run, sizes are checked before anything is unpacked, and document types are refused |
| Texts that become formulas in Excel | Texts of an export that begin with `=`, `+`, `-`, `@`, a tab or a line break are marked as text, in CSV as well as in `.xlsx`. Tests try to get past this |
| Exports of phones made to do harm | A separate process with little memory reads Apple Health and Health Connect exports. Nothing that an XML file defines is used, a second document type is refused, and a database may only give rows: views, computed columns and functions are refused. Sizes are counted while unpacking |
| Health data in the hands of others | Only the person who wrote something can see it, and it cannot be shared. A notification outside of Veil and the calendar never say what a habit is about |
| Finances in the hands of others | Only the person who wrote something can see it. A shared budget tells its name, its limit and how much is used, but no accounts, entries or receipts. Reminders on a screen name no amounts, and the statistics only show them if somebody wants that |
| Word and OpenDocument files made to do harm | A separate process opens them. Names inside never become paths, sizes are checked before anything is unpacked, and document types are refused. Macros, fields, embedded programs and pictures at addresses are left out. What is left is checked again before it is saved |
| Text that somebody pastes into a document | It is taken apart in the same way as a hostile e-book. Only known pieces arrive, never markup |
| Things that a page puts on a PDF | Every number, colour and text is checked before the separate process gets it. Pictures are written anew without details. The PDF that you opened is never changed, and hidden details are taken out of the new one |
| Catalogues that point Veil at your private network | Like every source: public addresses only, checked again after each redirect. A login is only sent to the site it was entered for |
| Extensions of Folio that want your files, your network or your computer | They are off until you switch them on. Each one runs in a process without any permission, not even for a connection. It can only ask Veil to load an address, and Veil refuses everything that is not on the public internet. Its time, its memory, the number of its requests and their size have limits, and the process ends after each answer |
| A site that asks for a check in the browser | You pass it yourself, in a window that opens only after your click and only on the computer where Veil runs. The browser starts with an empty profile of its own, which is deleted when the window closes, and reaches the internet only through the proxy of Veil, which refuses private addresses. Folio keeps only the cookie of the passed check, encrypted, for you alone |
| Scripts of web pages that an extension runs | They run in another process without permissions, which has no way to the extension or to Veil except to answer with a text |
| Harmful packages of extensions | Paths that leave the folder, links, double names, other kinds of compression and more data than allowed are refused. A program that asks for unknown functions, or does not start, is not installed. A repository cannot replace an extension with a different one, and never with an older one |
| Extensions that spy on each other | Each one has its own cookies, settings and login. They are encrypted on the disk, and a login never goes into a backup |
| Addons by other people that want to be more than they are | They are off until you allow them. Before each one is installed, Veil shows who made it, where it comes from and everything that it may do. It cannot use the id or the name of a part of Veil, also not with letters that only look alike. The package must be exactly the one that was shown: same SHA-256, same size, same description. What it saved is only given to an addon from the same address |
| Pages of such addons | They live in a frame with an origin of its own, without cookies, storage, requests, forms or new windows, and with a policy that only allows their own files. Its only way out is a channel with a short list of questions, which Veil checks on the server. Choosing files, handing a file to another addon, settings and opening a website happen in dialogs of Veil around the frame. The bar above always says that it is not a part of Veil |
| Programs of such addons | Each question starts a process without any permission: no files, connections, environment or other programs. It can only ask Veil for what you confirmed. Its time, memory, answers and files have limits |
| Requests of such addons | Only to the servers that you confirmed, checked again after each redirect, and never to your own network. Cookies and a false name of the server are left out |
| Permissions that sound harmless | Each one is explained in plain words and marked with **Low risk**, **Some risk** or **High risk**, before the installation and later in the settings. A permission that a new version adds is marked, and Veil checks every question against what you confirmed |
| Databases of such addons | The SQL runs in a process of its own that opens one file. A list says which commands and functions exist: no other files, no settings of SQLite, no extensions. Time, memory, size and answers have limits. New tables are tried on a copy first |
| Files of such addons | An addon only knows random ids, never a path. It sees its own files and those that you hand to it. Number and size have limits, and 1 GB of the disk always stays free |
| FFmpeg in the hands of such addons | It is started by Veil without a shell. Only options and filters from a list are possible, with values of a known form, and none of them can name a file or an address. It gets only the files that belong to the addon or that you handed over |
| Such addons and your cloud | You choose the service in a dialog of Veil. The addon works in a folder of its own, `veil-addon-` and its id, and never learns the address, the name or the password. It cannot see backups, Drop or another addon there |
| Signs and summaries of such addons | Short plain text, next to the name of the addon. A summary only appears on the homepage if you switch it on |
| Data of an addon that changes hands | What an addon saved, also what comes back from a backup, is only given to one with the same id from the same address |
| Harmful choices for the homepage | Every choice is one of a fixed list, or a short plain text. Unknown ones are refused |
| Packages of such addons | Paths that leave the folder, links, names that only differ in large and small letters, and more data than allowed are refused. Files are written into a new folder, checked, and only then take the place of the old ones. Veil compares each file with its SHA-256 whenever it is used |
| Searching over everything | Needs a login like everything else. Addons that are switched off are not asked. An answer can only lead to a place in its own addon, and never contains a path of this computer. Words that somebody looks for are never logged |
| Folders made or used by a request | A page only sends the number of a folder. Names with paths, drives, network names, names of devices, dots or spaces at the end, or only another size of letters than an existing one are refused. No part of the way below the chosen folder may be a link or a junction. The way is checked again after a folder was made and right before each moved file. Only empty folders can be removed, and never the chosen ones |
| Notifications that try to run something | The scripts for the messages of the system are fixed. Texts are given to them as values, after the end of the options, quoted or as variables, and signs for markup are taken apart |
| A tool that floods the screen | 12 notifications and 30 reminders in an hour, then a single one that only counts. Each addon can only change its own. Addons by other people need a permission for it, their name always stands next to the text, and you can switch off each kind |
| An addon that puts things into other parts of Veil | Dates, search results, numbers, reminders and things to share are short plain texts in tables of Veil, with a limit for each. None of its programs run when somebody looks, so it does not learn who does. A result can only open a page of the addon itself. Only a dialog of Veil gives something to another person |
| A harmful entry in the community list | The list is off by default. Each entry is checked like that of a stranger, and Veil only installs a package with exactly the listed SHA-256. The check of proposals uses the rules of the main branch, can only read, and never runs anything of the package |
| Somebody who sees your screen | Names of files and services are only in the list inside Veil. **Show details** hides everything else outside of it |
| Broken addons | Each one is loaded on its own. If that fails, it stays off and Veil starts without it. A page that does not answer within 10 seconds is closed, and a program that keeps crashing is switched off |
| Pages from sites that are no pictures | Only known picture types, recognised by their first bytes, never SVG. Your browser gets them from Veil, so the site does not see it |
| Video pages that point Veil at your private network or files | Before anything starts, the address must be a usual web address on the public internet. yt-dlp then runs in its own process that can only reach a small proxy of Veil. The proxy connects to public addresses only, to exactly the address it checked, and counts every byte |
| Video pages that try to take over yt-dlp | It is used as a library, so there are no options to smuggle in. It ignores all settings files, extensions and cookies, can only write into the folder of its task, only read Python's own files, and only start Deno, which gets no rights. Names of videos are cleaned and never reach another program |
| Hostile pictures that attack the program for reading text | It never gets a file, only grey pixels from the process for pictures. Before the first page it gives up the right to open files and connections (Linux and macOS) and to start anything (Linux). On Windows, it is a process of its own with a limit for memory, but it could open your files. Time, words and answers have limits, and invisible signs are taken out of the text |
| Sound that attacks the program for speech | It never gets a file, only plain samples that FFmpeg made. Before the first one it gives up the right to open files and connections (Linux and macOS) and to start anything (Linux). On Windows, it is a process of its own with a limit for memory, but it could open your files. The program is checked when it is set up, and the models before each use. Time, length and answers have limits |
| Pictures that attack the program for describing them | It never gets your file. A helper of Veil with fewer rights reads it and writes a new, small picture, and only that is handed over. The program runs for one picture, without its settings, with a limit for memory (Linux and Windows) and time. It is told to stay offline. Unlike the two above, it does not give up its rights, so a fault in it could open your files |
| Words in a picture that give orders to the model | The model can only write. Its answer is shown as plain text, is short, loses invisible signs, and starts nothing |
| A language model that wants to do something | It has no access to anything. It can only name a tool and its values. Veil checks both, and a tool that changes something never runs before you have seen with what and agreed. What you agreed to is kept word for word, so nothing can be swapped afterwards. There is no tool that runs commands or programs |
| Web pages and files that give orders to a model | Nobody can prevent that a model believes them. So everything it does after that still needs your yes: each change, and each website that it has not opened in this chat. What comes back from a tool is marked as such for the model, and shown to you as plain text |
| Results of a search that give orders to a model | They are cut short, put into a frame that they cannot end, and named as the words of strangers. The model can only write an answer with them: it chooses no address, and uses no tool. A number in the answer only becomes a link if Veil really found that source |
| Search engines and pages that attack Veil | Every request goes through the one way out, so an engine can never lead Veil to your computer or your network. Answers have a limit for size and time. Veil takes titles, addresses and short texts from them, and nothing else. Results that lead to numbers or names of a home network are left out |
| An agent that carries something personal away | Health, medicines and money are off until you switch them on in a chat. A page is only opened after you have seen its whole address. Tools of a server from outside ask every time, and you see what they get. Pages are loaded through the one way out, so the agent never reaches your computer or your home network |
| Answers of a model that are code | They are shown as formatted text without HTML. Pictures in them are not loaded, and a link only opens if you press it |
| Files with language models | Only GGUF, a kind of file that holds numbers and cannot run anything. Veil reads its beginning within fixed limits, and compares the whole file with the checksum of its maker, if there is one. The program that runs the model is checked too. It only listens on this computer, with a random key for each start |
| Character cards from strangers | Veil reads them with fixed limits for size, depth and number, and takes only the texts it knows. They are shown as plain or formatted text without HTML. A portrait is opened by the separate process for pictures and written anew. Addresses in a card are never opened, and a card gives the model no tools |
| Chats that go to a service | Nothing is sent before you agreed, for each service on its own. A service with another address needs a new agreement |
| A service for tools (MCP) that wants more | It gets what a tool needs after your yes, and nothing else. It cannot ask for answers of the model, files or further input. Names and descriptions of its tools are cut and cleaned, and a tool that looks like one of Veil keeps the name of its server next to it |
| An addon that should not have got a permission | You can take away each one under **Security & permissions**. The next question of the addon is already refused, also in a task that runs. **Quarantine** stops all of it. What it tries is written down, without the contents |
| An addon that somebody is just building | It runs like an installed one: in the same locked frame, with the same limits, and only if the owner allows addons by other people. It has a database of its own, which is emptied. If it can reach something outside of itself, you confirm that first, and each further permission asks again. Opening the file of somebody else only shows it, and starts nothing |
| Addons by other people that reach into the rest of Veil | Each way needs a permission of its own. Folders and models are chosen in a dialog of Veil, never by the addon. It sees names and contents in these folders but not where they are, cannot change them, and links out of them are refused. Using another tool asks you each time. Health, medicines and money cannot be reached in any way |
| A service for descriptions that wants more | It gets the small copy and the question, nothing else. The address is checked like for every service, redirects are never followed, and your computer itself and the addresses for the inside of clouds cannot be reached. Another address never gets the old key |
| Spoken text that tries to be more than text | It is shown as plain text only. In subtitles, every sign with a meaning is written so that it only shows itself, and invisible signs are taken out |
| Sounds in Notes that are something else | FFmpeg reads each one and writes a new file under a random name. They are only delivered after login, with a fixed type that a browser never runs |
| A page that listens secretly | Only Veil's own page may ask for the microphone, and the browser asks you first. Pages of addons by others can never ask |
| Recognised text that tries to be more than text | On cards, every sign with a meaning is written so that it only shows itself. In a PDF, words are only numbers. Pages never show it as HTML |
| A calendar file made to do harm | Size, lines, parts, depth and events have limits while it is read. Rules that repeat for ever are never worked out as a whole: a month costs the same for every rule, and the search for the ends of rules stops after a fixed effort. Nothing in a file can name another file or address that Veil opens |
| A calendar server that attacks Veil | Its XML may not define anything, so it cannot grow without end or read files. Answers have a limit of 20 MB after unpacking and a limit of time. Veil only uses addresses below the calendar that you connected, and only events that it asked for |
| A calendar server that points Veil at your computer or your network | Each address is checked again, also after each redirect. Your computer, Veil itself, link-local addresses and those where clouds keep secrets are always refused. The home network needs your permission, and only for the one address that you typed in. A redirect never leads into it |
| A calendar server that wants your password for somebody else | The password goes only to the server that you typed in, and to names next to it, such as `p12-caldav.example.org` for `caldav.example.org`. Everything is encrypted, without an exception. Changes never follow a redirect |
| Titles and texts of events that are code | Pages show them as text only, and addresses in them are not opened by themselves |
| An update that overwrites your change | Each event is only changed if the server still has the version that Veil knows. Otherwise both stay |
| Somebody who reads your medicines, health, money or dates on a locked screen | Messages of Meds, Health and Finances outside of Veil only show calm words such as "Medicine reminder" and not the name of the tool, until you choose otherwise for one of them. The calendar only says that something is coming up. Titles of events can be switched on |
| A website or an update server that somebody pretends to be | Name, date and signature of every certificate are checked, also in an installed Veil that brings its own list of authorities because it does not find the one of the system. Nothing can switch this off |
| A photo of a medicine that is something else | A separate process opens it and writes a new, small picture without details |
| Files that only look like videos | FFmpeg may only read listed video and sound formats from the disk. Playlists and lists that would make it open other files or addresses are refused. Names never become options. It runs as a separate program with a time limit |
| Secrets in logs | Passwords, keys and tokens are removed from log lines and error messages |

## Known notices about parts of Veil

- **Pillow, GHSA-rr9w-vmjp-9cg9.** This notice is about `ImageMath`, a part of the picture library Pillow. Veil never uses that part, so
  it is not affected. There is no corrected version yet. Veil takes it over as soon as there is one.

## What Veil does not protect against

- Someone who can change your network traffic, if you skip the browser warning on a
  device that does not trust the certificate yet.
- Someone who can use your unlocked computer. They can also choose a new password for Veil.
- Programs that you installed yourself, such as FFmpeg from your system. Veil uses them as they are.
- Someone with access to your user account on this computer. Programs that run as you
  can ask for the same keys as Veil. Such a program could also swap a folder of the Gallery between the last check and the
  moment when a file moves. It can already change those files itself.
- Where no system key store exists, the key lies in `vault.key` next to the database,
  readable only by you. Whoever copies the whole folder can then read the secrets.
- Names of sources, folders and settings are not encrypted.
- A weak or lost passphrase of a backup. Someone who has the file can try passphrases for as long as they like, and nobody can bring back a lost one.
- Restoring a backup that somebody else made. Veil checks that it cannot do harm by itself, but it may contain settings of that person, such as a cloud
  service to which Drop would then send your files. Only restore your own.
- Reading a backup without encryption. It contains no passwords, but your notes, searches and lists.
- The owner of the computer, seen by the other people. Whoever has the user account of this computer, or the backups of the owner, can reach the data of all
  profiles, and the owner can give everybody a new password. Use a Veil of your own for what the owner must not see.
- The names of the people who use your Veil. As soon as there are two, every device that reaches Veil in your network sees them on the page for logging in.
- Faults in the browser's own image and video decoders. The processes that make previews run
  with your user account, so a fault in an image library could still read your files.
- The window for browser checks, while it is open. To read the cookies of the site, Veil controls Chrome, Edge, Chromium and Brave over a connection that only this computer can reach, at a random port. For this window, the proxy asks
  for no password, because browsers would show a box for it. For these minutes, another program of your user account could use both. The profile in it is empty, and the proxy still only reaches the public internet.
- What an extension of Folio does with what it knows. It sees what you search and read on its site and the
  login that you enter for it, and it can send that to any public address. Only add repositories you trust.
- What the checks of the community list cannot see. They find mistakes and simple tricks, but no hidden intention. Read what an addon may do, also if it is in the list.
- What a model says. It can be wrong or be talked into something by a page that it reads. Veil asks before changes, but only you can see whether a change makes sense.
- What a service on the internet does with your questions, and with what an agent reads for it.
- What an addon by somebody else does with what you give it. It can send that to the servers that you confirmed. Inside its own
  frame it can show anything, also something that looks like Veil. Never type a password into it.
- Small ways out of such a frame. Browsers have no complete switch for direct connections between browsers (WebRTC), and may look up names
  of servers on their own. Veil takes these functions away and asks the browser to block them, but an addon that goes to great lengths may
  still pass on a little of what it knows. It knows only what you gave it.
- The process for the databases of addons runs with your user account, not in Deno. It only accepts listed commands, but a fault in SQLite itself could get
  around that. The same is true for FFmpeg, if an addon hands it a broken file.
- The program of an addon can learn the folder in which Deno lies. That contains the name of your account on this computer.
- Works that you downloaded or added in Folio are not encrypted on the disk.
- A fault in Python, yt-dlp, FFmpeg or Deno themselves. Veil takes away what they do not need, but
  they run with your user account. This is not a full sandbox.
- Without a paid signature from Microsoft and Apple, your system cannot tell who made the installer. Only
  fetch it from the release page. `SHA256SUMS.txt` and the
  [proof of origin](docs/SIGNING_AND_RELEASES.md#make-a-release) let you check a file.
- Other programs that run as you can change an installed Veil, like every program that is installed
  without an administrator.
- Pictures and sounds of cards are not encrypted on the disk, like your other pictures.
- Files that Fetch loads are not checked for viruses, and unpacking them does not make them safe. A checksum only tells that a file is the one that the
  website means. An address without encryption can be changed on its way, so Fetch marks it.
- Files in Drop are not checked for viruses and not encrypted, neither on the disk nor at a service. Only open what you expect.
- Someone in your network, if you allow a service at home without encryption. They can read the files and the password on their way.
- Sources see your IP address and what you search for. Veil is not a VPN.
