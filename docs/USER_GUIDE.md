# How to use Veil

*This describes Veil 2.9.1.*

Every tool works by touch, mouse, keyboard and gamepad. Large tools have a short help of their own. Settings, folders and limits are
in [CONFIGURATION.md](CONFIGURATION.md), and the installation is explained in the [README](../README.md#install).

Most of this is also inside Veil: open **Guide** for tips about each tool, first steps that you can tick off, ways through several tools, and all keys and buttons as you set them.

## Choose your language

Veil speaks English, português and español. It begins with the language of your browser. Choose another one under **Settings**, **General**, **Language and region**. The choice belongs to you
and counts on all your devices. The icon next to the clock uses the language of the owner. Names of files and what people wrote stay as they are.
There you also choose how the time is written, and on which day a week begins.

## Find anything

The search on the homepage finds everything in Veil: tools and their parts, settings, notes and shared texts, events, medicines, decks and cards, books, files in Drop and
Fetch, scanned documents, kana, and the files, folders, albums and tags of the Gallery.

- Open it from any page with **/** or **Ctrl+K**, on a Mac with **⌘K**, or with the search button of a gamepad (usually Y).
- Type a few letters. The arrows go through the results, and Enter opens the first one. Opening a result shows exactly that note, card or file.
- On a page with a search of its own, press **/** or the search button once more to search only there.
- Tools that are switched off are not searched.

## Users: one Veil for several people

Under **Settings**, **Users**, everybody finds a card about themselves, also if you use Veil alone:

- **Name and colour:** how the others and the homepage call you.
- **Picture:** take one from this device or from the Gallery, and move and size it until it fits. Without a picture, Veil shows the first letters of your name. Only people who are logged in see it.
- **Greet me by name:** the homepage then says “Good evening, Elly”.

Open **Settings**, **Users** and choose **Add a person**. Type a name and choose a colour. Veil shows a QR code for the phone of this person, or a short code that they type on
the page for logging in. With it, they choose a password that only they know. The code works once and for a day.

- **Own things:** everybody has own notes, cards, medicines, dates, books, files, sources, looks and notifications. Nobody finds the things of somebody else.
- **Folders:** a new person sees no pictures of yours. Choose the wheel next to the name, then **Folders**, and open the ones of the Gallery that they may see: **Only look**, or **Look and change**, which also
  allows adding, moving and deleting files.
- **New password:** if somebody forgot theirs, choose **New password** and give them the new code. Their devices are logged out, and their things stay.
- **Switch off** keeps everything but lets nobody in. **Delete** removes the profile with everything in it. Folders on your computer stay as they are.
- **Share single things:** choose **Share with someone** at a note, an event, a document, a book or shelf, a song or playlist, a deck of cards, a budget, a medicine, a habit, a file in Drop, or an album or file of the Gallery. For each person you
  say **Only look**, **Look and copy** or, for notes, documents and events, **Change together**. They see it as soon as they accept it, on the homepage or under **Shared things**. There you also find everything that you share, and can take it back at any time.
  What another tool made, such as a download, a scan or a video, goes to somebody with **Use in another tool** and **Give to someone here**. A copy of it goes into Drop, up to 100 MB. Share something larger from the Gallery.
  Nobody learns in which folder something lies, how you sorted it or how well you know your cards. Copies that somebody already made stay with them.
- **Change the person** on a shared device: choose the name on the homepage, then **Switch person**.
- **What only you see:** you look after the computer, so the network, updates, helper programs, addons by other people, services and automatic backups are only in your settings.

Whoever can use this computer with your account can open all files on it. So profiles keep things apart in Veil, but they do not hide anything from you as the owner of the computer.

## Use Veil away from home

With mobile data, or in a Wi-Fi that keeps devices apart such as in a hotel, your phone cannot find your computer by itself.
**Tailscale** connects your own devices with each other, wherever they are. It is a program of another maker, free for personal use,
and needs an account.

1. Open **Settings**, **Phone & Remote Access** on the computer with Veil. Under **Away from home and blocked Wi-Fi**, choose **Get Tailscale**. Install it and sign in.
2. Come back to the page and choose **Turn on private remote access**. The first time, Tailscale may ask you to allow encrypted addresses in your account. On Linux, your system may ask for your password.
3. Install Tailscale on the phone, and sign in with the same account. Choose **Show the code** on the computer, and scan it with the phone.

The phone then opens Veil at an address that ends in `.ts.net`. Save it or add it to the home screen. It works at home, too, and the browser
shows no warning. Your computer has to be on, and Veil has to run.

Only your own devices can open the address, and everybody still has to log in. **Turn off** ends the access at once. More about this is in
[SECURITY.md](../SECURITY.md#from-outside-your-home).

## Gallery: show your own files

Open the Gallery and choose the folders with your pictures and videos. All options are in
[docs/CONFIGURATION.md](CONFIGURATION.md).

- **Find:** the search knows names, folders and tags. **Sort and filter** also knows stars, date, shape and size.
- **Folders:** choose **Folders** at the top to go through your files folder by folder, and **All items** to see everything in the open folder at
  once. A search in a folder also looks into the folders inside it. On a wide window, the button on the left opens a tree of all folders.
- **Up to date:** the Gallery opens at once with what it knows, and reads only the folders that changed. If something is missing, choose **Refresh folder**. It
  reads the open folder again, with everything inside of it.
- **Order:** sort by name, date taken, date changed, size, length or resolution, or shuffle. The row of quick filters shows only pictures, only videos, portrait or landscape, or those with a description or subtitles. Previews can be small, medium or large.
- **Blur everything:** if somebody looks over your shoulder, press the button with the crossed-out eye, the key B, or the right stick of a gamepad. Press again to see everything. You can hide the button in the settings of the Gallery.
- **Small pictures:** the ones on the screen come first. Veil makes the others while the computer has nothing else to do, and waits while you play or record. You can turn
  that off in the settings of the Gallery.
- **Videos that move:** switch on **Moving previews of videos** in the settings of the Gallery. Point at a video, or walk to it with the keys, and it shows
  some of its moments. The settings say how much space all of them would need, with and without sound, and you choose a limit. Your videos do not change.
- **Another small picture:** under **Details** of a video, choose the moment that stands for it.
- **Tidy up:** **New folder** makes a folder in the open one. To move files, choose **Select**, then the files, then **More** and **Move to a folder**. **Undo** in
  the message puts them back. Tags, stars and albums stay with a file.
- **Collect:** choose **Select**, then some files, and give them tags or stars or put them into an album. Your
  files do not change for that and stay where they are. For many files at once, you see which tags all of them have and which only some.
- **Tags by themselves:** Veil can find search words for a picture together with its description. What you remove does not come back.
- **Compare:** select two pictures, then **More** and **Compare**. They stand side by side, and move and grow together if you like.
- **Turn** in the viewer only changes what you see. The file stays as it is.
- **Change:** **Details** of a picture has everything about it, and buttons to rename, move, copy or delete it.
  Veil never replaces a file. What you delete waits under **Sort and filter**, **Recently deleted** for 30 days.
- **From the web:** choose **Add** and paste the address of a picture or video. Veil saves it into your folder, or keeps
  only the link. Please add only what you are allowed to use.

### All your folders in one place

Open **Settings**, then **Folders**. There you add a folder, give it a name, change the order, and see how much space is free. The owner decides who else may look at a folder or save in it.

**Default folder** is where the tools save when you choose nothing else. Everyone has their own. Removing a folder from the list never deletes files.

## Moving pictures

Veil plays GIF, animated WebP, APNG and AVIF, wherever you open them. Below the picture are buttons for one frame back, Play or Pause, one frame forward, the speed and
**Repeat**. If your device or Veil's settings ask for less motion, a picture waits until you press **Play**.

| | Keyboard | Gamepad |
|---|---|---|
| Play or pause | Space or Enter | A |
| One frame back or forward | `,` and `.` | Down, then the buttons |

The Gallery marks moving pictures. Under **Sort and filter**, choose **Moving pictures** to see only those. Point at one, or walk to it, and it moves.

- **Converter** has **Moving pictures become**. GIF works everywhere but has at most 256 colours. WebP is much smaller. APNG keeps every detail. MP4 and WebM are films
  without sound. JPG, PNG and AVIF keep only the first picture. Videos can become moving pictures, too, up to 60 seconds.
- **Compressor** makes them smaller, and they still move.
- **Editor** changes them frame by frame, see [below](#editor-moving-pictures).

## Watching without distractions

Every picture and video begins whole. **Size on the screen** at the top fills the screen, stretches, or shows the original size, and puts zoom and place back.
With a keyboard, press Z. **Speed** next to the controls of a video goes from 0.25 to 2 times. With a keyboard, press < or >.

While a video plays, its controls disappear after three seconds. Move the mouse or tap the video to see them. They stay while the video is paused, while the mouse is on them, and while
you use them with a keyboard or a gamepad. Going to the next picture with the arrows or a gamepad does not bring them back. **Hide controls** at the top puts them away until you ask for them: click or tap the video, choose **Show controls**, press H, or press the
menu button of a gamepad.

## Subtitles

Open a video and choose **Subtitles**, or press C. Files with the same name next to the video are found by
themselves, such as `Film.en.srt` for `Film.mp4`. You can also open one from your device or from Drop. Veil reads SRT, VTT, SSA and
ASS, and you choose size, colour, background, place and timing.

**Veil can write subtitles itself.** It listens to the video on your computer, and nothing is sent anywhere. Choose **Make subtitles** in the player under **Subtitles**, in the details of a video in the Gallery, or in **Caption**.
The first time, Veil offers to set up the free program and a model for it.

- **Translate** makes another track in the language that you choose. Every line keeps its time. This needs one more model, which Veil offers there.
- Choose a line to correct it, and empty it to leave it out. **Lock** makes sure that only you change the text.
- **Save as a file** gives you SRT or VTT. **Save next to the video** puts the file where other players find it, and never replaces one.
- For many videos, choose **Make subtitles for all videos that are shown** in the Gallery, or switch on **Make subtitles for every video that I open**. Both wait while you play or record.

Models mishear names and quiet voices, and translations can be wrong. Translations from English are good. From Japanese, they are good enough to follow the story, but not to publish.

## Boards: add an online source

Open Boards, choose **Add a source** and paste one or more HTTPS addresses.
Veil checks each site before saving it. If a site needs a user ID and an API key, enter them
under **Sources**, or in the field that appears when you add the site. Veil asks the site right away whether it accepts them. They are stored encrypted. You are responsible for following the rules of
the sites you add and the law where you live.

**Favorites as files:** open **Saved** and choose **Favorites as files** to also store what you mark with the star on your computer. The files go into the folder **Board Favorites** inside your default folder, or a folder that you choose. Every post is
stored once, and its file stays when you take the star away. If you like, Veil writes the tags into a small text file beside it.

Veil is careful with these sites. It waits between two questions, keeps small pictures for a few minutes, and leaves a site alone that asks for a rest.

## Feeds: read your websites in one place

Open **Feeds**, choose **Follow a website** and enter its address. Veil looks for its feed. If you come from another reader, open your OPML file instead.

- **Read:** the list shows what is new. An article opens without menus and adverts. If a feed only brings the beginning, **Get the whole text** brings the rest from the website.
- **Order:** put feeds into folders, give articles a star, and search in everything. Articles with a star stay, older ones go after 50, 200 or 500 of each feed.
- **Quiet:** Veil only looks for news when you ask, or at the times that you choose in the settings. It asks each server only for what is new.
- **Private:** pictures come through Veil, and trackers are left out. The websites see your Veil, but not your device.
- **Further:** send an article to Notes, Books, Cards or Fetch.

With the keyboard, **J** and **K** go to the next and the previous article, **M** marks it as read and **S** gives it a star.

## Seek: search the web

Seek asks several search engines at once, and shows first what more than one of them found. It brings no engine of its own, so the first step is yours.

1. Open **Seek**, then **Search engines**, and choose **Add a search engine**.
2. Choose what it is. A **wiki** only needs the address of one of its pages. For a **website with results**, search there for the word `test`, copy the address, and replace the word `test` by `{query}`. A **feed** works the same way.
3. Press **Try and add**. Veil makes a real search, and tells you if it cannot read the results.

You can also connect a search server of your own or a search service with a key under **Settings**, **Services & Cloud**.

Some websites do not allow programs to read their results. Look at their terms first. If a website wants to see a person or asks for a break, Veil leaves it alone for a while.

- **Kinds:** web, pictures, videos, news, technology and science. Narrow them by age, language and size.
- **Read here** shows the text of a page without menus and adverts. Nothing of the page runs.
- **Your rules:** the arrows next to a result put its website first, later, or never again.
- **Lenses** are for one purpose, such as recipes: only some engines, and some websites first.
- **Shortcuts:** `!news`, `!img` or the short word of an engine in front of your words. Your own ones open the search of another website.
- **Keep** a result with the bookmark, in collections. Save a search that you need often, also on the homepage.
- **Answers at once:** a sum, a unit or a colour is worked out on your own computer.
- **Private** keeps nothing of this search. Under **Kept**, you delete what Veil remembers.

**Search from the address bar:** under **Search engines**, Veil shows an address that you can add to your browser.

## Drop: pass files between your devices

Open **Drop** on both devices. Choose files on one, or drag them onto the page, and download them on
the other. Large files survive a short loss of the Wi-Fi if you leave the page open. Pictures, videos and
sound can be opened there, too. Under **Settings**, **Addons** you choose how much Drop may hold, and whether files disappear after 24 hours or 7 days. Only you see
these files.

**For everybody:** under **Settings**, **Users** the owner can switch on **Shared Drop**. Then Drop has a second part called **Everyone**, which everybody sees. It says who added each file. You
can delete what you added, and the owner can delete everything.

Drop can also keep its files in a cloud or on a network drive, so that they take no room on your computer. Connect it first, see
[Services](#services-connect-a-cloud-or-a-network-drive). Then choose it in the settings of Drop under **Keep files**. A file still arrives on your computer first and moves by
itself. Under its name you see where it is. If the service cannot be reached, the files wait, and **Try again** asks at once. Files that were in Drop
before stay where they are.

## Notes: share texts and keep notes

- **On all your devices:** put in a text, a link or some code and press **Share**, or press **Paste and share**. It appears at once wherever Notes
  is open. **Copy** takes it over. **Pin** keeps it on top. Under **Delete automatically** you choose whether shared texts go after 1 hour or 24 hours.
- **Pictures:** paste a screenshot with Ctrl+V, drop pictures, or press the button for a picture, in a note or in what you share. On a phone, it also takes a
  photo. Press on a picture to see it large. There you can also copy it, save it, or use it in another tool.
- **Sound:** the button for sound records a voice memo or adds a file. Listen before you keep it. **Transcribe** writes down what is said, see
  [Speech to text](#speech-to-text). You choose whether the text goes into the note.
- **Your notes:** press **New note**. A note saves itself while you write. The buttons above the text make headings, bold words, lists and lists to tick off.
- While you read, tick off what is done. The other devices see it at once.
- Folders, tags and the search find a note again. **Save as a file** gives you a copy for other programs, and **Use in another tool** opens the note in Text,
  for example to find hidden characters.
- If two devices change the same note at the same time, Veil asks which text to keep. Nothing is lost.

## Scan: photograph paper

1. Open Veil on your phone and go to **Scan**. Press **Take a photo** and photograph the paper on a table that has another colour than the paper.
   On a computer, press **Choose photos** or drop them onto the page.
2. Veil finds the edges, makes the page straight and takes the shadows out. Take the next page, or go on at the computer: the pages are there already.
3. Press on a page to change it. Drag the four corners, or press on a corner with a key or the gamepad and move it with the arrows. A round
   window shows the place enlarged. Choose **Colour**, **Grey**, **Black and white** or **Same as photo**, and turn the page.
4. The arrows next to each page change the order.
5. **Make a PDF** saves the document on this device or in Drop, or opens it in PDF. **Use the pictures** hands the pages to another tool.

**Only the text:** choose **Extract text from a photo**, photograph a letter or a receipt, and copy the words. With **Recognise text in new scans (OCR)**, Veil reads every new page by itself.

**Turn pages into text:**

1. Open a document and choose **Recognise text**. The first time, choose your languages. Veil downloads the free program Tesseract and these languages.
2. Choose the languages that are on the pages, and which pages. Only choose languages that really occur. More of them take longer and make mistakes more likely.
3. The text appears below the pages. **Copy** it, **Download .txt**, make a **Searchable PDF**, or choose **Use the text** to open it in Text or keep it as a note. **Make cards** turns lines such
   as “casa = house” into cards for learning.

The page has to be upright, so turn it first. If you change a page later, Veil says that its text is out of date. Printed text works best. Handwriting mostly does not work, and
the words of a sheet with only a few short lines can end up in the wrong order. On a Mac, this needs macOS 15 or newer.

Black and white makes the smallest files. The photo stays in Veil with its page, so you can change everything later. Deleting the page deletes both.

## Fetch: download many files

1. Open **Fetch** and paste links, or any text with links in it. The address of a page with a video works, too, also many at once. Veil asks the servers for names and sizes.
2. The links wait in the **Link collector**, in batches. Look through them, and choose where a batch should go: a folder, Drop, or Fetch itself, from where you save the files on any device.
3. Choose the speed and the number of connections, if you like, and what happens with files that you have already.
4. Press **Start batch**. You can close the page. The downloads go on, also after a restart of Veil.

- The list shows what is **queued**, **completed** or failed. **More** next to a file changes its order, its name and its own speed. Select several to change them together.
- The line above the list shows the speed of the last minutes. The bar of a file has one part for each connection.
- **Remembered folders:** Fetch suggests the folder that you chose the last time for the same site. You can make it forget one or all of them in the settings of Fetch.
- If the website shows a checksum (SHA-256 or MD5), paste it in the same line behind the link, or add it under **More**. Veil then tells whether the file is
  exactly the right one.
- **Unpack archives** also puts the files of a ZIP or TAR file into a folder next to it.
- **Sign in to a site:** if a site only gives a file to its members, choose **Sign in to site**. A browser of this computer opens with an empty profile. Sign in there as usual and close the window, and Fetch goes on. Veil takes the cookies of this site, keeps them encrypted and only
  for you, and never sees your password. On another device, you can enter the cookies by hand. **Sites with a login** lists them all, and **Sign out** there forgets one.
- Load only what you may load. Fetch does not get around any protection against copying, and not around checks that ask whether you are human.

## Meds: keep track of medicines

Open **Meds** and choose **Add a medicine**. Its name is enough. If you like, add its dose, a colour, instructions such as “with food”, and a photo of the box. Then say when you take it: at fixed times on all or some days,
once every few days such as every 10 or 14 days, every few hours, some days with it and some without, or only when you need it.

- The list for today shows what is planned. Choose **Taken**. If it was at another time, choose **Taken at another time**. **Skipped** is for what you skip on purpose, with a reason if you like. **Undo** takes back a mistake,
  and with **Day before** you can correct an earlier day.
- For what you take only when needed, you can write down how many hours should lie between two times and how many are the most in a day. Veil then reminds you of your own numbers.
- **Track remaining supply** takes off every dose that you tick, and tells you when it is time to refill. **Refill** is on the list for today as soon as something runs low, and Veil keeps a list of what you got.
- **Photo** in the form takes a picture of the box or the tablet: from this device, the camera, the Gallery or Scan, or pasted or dropped there. Tap it in the list to see it large.
- If the photo of the box is in the Gallery, Drop or Notes already, choose **Use as the photo of a medicine** there.
- The history shows months, streaks and every single dose, or only what was missed or late. **Your pattern** compares mornings with evenings, and the days of the week. What you leave out on purpose does not count as missed.
- **Save or print** makes a page for your doctor, a table or a JSON file.
- To be reminded, switch on **Notifications** in the settings. The message has a button that says you took it. If you like, Veil asks once more when a dose stays open: choose after how long in the settings of Meds. Outside of Veil, it never names the medicine.

**Let somebody help you:** open a medicine and choose **Share with someone**. The other person sees its schedule, how much is left, and what you took today, but no other day, no other medicine and none of your notes about a dose. With
**Look and copy**, they can add the same schedule to their own Meds.

A new schedule never changes the past. If you stop taking something, choose **Archive**: its history stays. Meds only repeats what you wrote down. It gives no medical advice and does not check
whether medicines go together. Ask your doctor or pharmacist about that.

## Calendar: plan your days

Open **Calendar** and choose a day, or **New event**. You can look at a month, a week, a day or a list of what comes next. An event can take the whole day, repeat, and remind you up to five times. If you change or delete one that repeats,
Veil asks whether you mean **Only this one**, **This and all later ones** or **All of them**.

Everything else is under **Calendars**:

- **New calendar** keeps things apart, for example work and family. Each one has a colour, and you can hide it.
- **Add a file** takes over the events of an `.ics` file, such as one from an e-mail. **Save as file** makes one from a calendar.
- **Follow an address** shows a calendar that somebody offers on the web, such as holidays or a sports club. Veil only reads it.
- **Connect an account** is for calendars at a service or on your own server that speaks CalDAV. Changes go both ways. Many services want a password that is only for this, which you make in the security settings of your account there.
  If the server is in your home, switch on **It is in my home network**. Its address has to begin with `https://`, and this computer has to trust its certificate.
- Choose how often Veil updates a calendar from elsewhere, or **Update now** when you want.
- Switch on the dates of your other tools: doses and refills, days and tasks in notes, cards that are due, and automatic backups. Click one to open its place.

### Google Calendar

Choose **Calendars**, then **Google Calendar**. Veil shows every step: open the settings of Google Calendar in a browser, choose your calendar, and copy the **Secret address in iCal format** into Veil. Everybody who knows this address can read the calendar, so Veil keeps
it encrypted like a password.

Veil then shows the calendar and updates it every hour, or as often as you like. Google itself can take some hours until something new is in this address. To bring events to Google, save a calendar as a file and import it there. Changing a Google calendar
directly is not possible, because Google only allows that to programs that it has checked and registered.

### Date calculators

**Date calculators** answers four questions: how long until a day, how old somebody is, how many days are between two dates, and which date is some days, weeks, months or years later or earlier. Working days are Monday to Friday, without a look at public holidays.

**Pin as countdown** keeps a day on this page. With **Customize** on the homepage, you can show the next one there. Choose **Every year** for a birthday.

### Good to know

If the same event was changed in Veil and at the server, you find both versions and can delete one of them. Notifications outside of Veil only say that something is coming up, until you switch on **Show titles outside of Veil** in the settings of
Calendar.

A day in a note appears in the calendar if it is written like 2026-03-31 or 2026-03-31 14:30. The button for a day above the text writes it for you.

## Text: clean a text

Open **Text** and paste. Veil counts everything that cannot be seen and names each character with its
code. **Show them in the text** marks the places, and **Clean the text** removes them. Emoji, accents and
line breaks stay.

There are 20 more tools behind **All tools**, with a search. Pin the ones you use, and they stay above the text on all your devices. They tidy up and
number lines, find and replace, compare, take links apart, count words, turn JSON, YAML, TOML and tables into each other, show Markdown and HTML, explain
schedules, and make checksums, IDs and passwords.

- **Recipes** do several steps with one press. Try one of the ready ones, or press **New recipe** and choose the steps.
- **Patterns** find everything that looks alike, such as dates or prices. See [below](#build-a-pattern).
- **Compress** puts a text into as few characters as possible. See [below](#make-a-text-very-short).
- **Passwords** are made on your device and shown only there. Longer is better than more complicated, and a passphrase of six words is strong and easy to type.

### Encrypt a text

1. Open **Encrypt & Decrypt** and enter a password twice, or let Veil make one.
2. Press **Encrypt**. The text becomes a block of letters that you can send or keep anywhere.
3. To read it, paste the whole block, enter the password and press **Decrypt**. The other person needs Veil, too. The demo on the website is enough.

Send the password separately from the text. If it is lost, nobody can open the text. People who know keys can use one of 32 bytes instead, and choose between AES-256-GCM and ChaCha20-Poly1305.

**Codes and ciphers** has Base64, Base32, Base58, Hex, binary, Morse, ROT13, Caesar, Atbash, Vigenère and XOR. They are not for secrets: anyone can turn them back. **Token** shows what is written in a JWT, and does not check whether it is genuine.

### Make a text very short

1. Open **Compress**. The list shows how many characters your text would have in each way.
2. **Fewest characters** is the shortest. **Ordinary letters** works in almost every chat, and **Plain keyboard** everywhere.
3. Press **Compress**. Veil opens the result again right away and compares it, so nothing can get lost.
4. To read it, paste all of it and press **Decompress**. Veil sees by itself how it was made.

This is no encryption: whoever has Veil can read it. A checksum is something else again, because nobody can get the text back from it. Very short or random
texts do not get shorter, and then Veil leaves them as they are.

### Build a pattern

Open **Patterns** and press **Add a block**. Put blocks below each other: a text, any digit, one of some characters, a group, or a ready one such as a phone number.

- Below the blocks you see the same pattern as a regular expression. You can also write or paste one there, and it becomes blocks.
- **Step by step** says in plain words what it looks for.
- Everything that it finds in your text is marked at once, and each group has its own colour. **Replace with** shows what would take its place.
- **Save this pattern** keeps it with a name and tags under **My patterns**, on all your devices and in your backups.

Veil stops a pattern that takes longer than two seconds, and warns you if one is likely to.

## Cards: learn anything

Open **Cards**, create a deck and add cards, or choose **Import** for a package from Anki. Then choose the deck.
Think of the answer, show it, and say honestly how well you knew it: **Again**, **Hard**, **Good** or
**Easy**. Veil plans the rest. Under **···** each deck has options, for example how many new cards you want a
day. If you learn on your phone, your computer shows the same state at once.

- **Drop files anywhere on the page** to import them: packages from Anki (`.apkg`), or tables as CSV or TSV with one card in each line. If something goes wrong or you stop, nothing half finished stays.
- **Find decks** has five small decks that are part of Veil. For more, it links to topics on AnkiWeb, where people share decks. Download a file there and drop it on the page. Veil itself sends nothing there.
- With many decks, search by name, tag or number of cards, such as `>100`. Show only what is due, pinned, empty or learned lately, and choose the order.

To be reminded, switch on **Cards** under **Notifications**. Choose the time and the days, and from how many cards on it is worth it. The message says how many cards wait and about how long they take.

| | Show the answer | Again, Hard, Good, Easy | Take back | Play again |
|---|---|---|---|---|
| Keyboard | Space or Enter | 1, 2, 3, 4 | U | R |
| Gamepad (Xbox) | A | X, LT, A, Y | LB | RB |

## Kana: learn Japanese

**Path** leads you from the first sign to whole texts, in 10 units with 140 short lessons. Each lesson takes a few minutes and mixes several kinds of questions: choose, listen,
match, type, fill a gap and put a sentence in order. What was wrong comes back before the lesson ends. If you know something already, jump ahead with a short test. Nobody takes points
or lives away from you.

- **Library** has 272 words and 200 kanji with their readings, by theme and level. Send what you like to Cards.
- **Grammar** explains particles, endings and forms, with examples. **Texts** are short stories to read and hear, with help above the kanji if you want it.
- The levels N5 to N1 are an estimate by Veil, not an official list. Strokes are shown for hiragana and katakana, not for kanji.

Everything is part of Veil and works without the internet.

### Practise the characters

Choose **Start** on the page with the characters. It shows five new characters with their strokes and something to remember them by, and then
asks for them. The next row comes when you can read all of the last one, or you choose your own rows under **My choice**. Besides
reading, you can write, draw, listen, match the two scripts, and practise the ones that look alike. **Words** opens
as soon as you can read five of them.

- **Review** at the top of the page brings each character back just before you would forget it: after a day, three days, a week and so on. A wrong answer brings it back soon.
- **Sounds:** **Marks** trains か and が or は, ば and ぱ, **Joined** trains きゃ and its family, and **Long and short** lets you hear pairs such as ゆき and ゆうき or きて and きって.
- **Loanwords** are katakana words from other languages. **Sentences** shows short sentences with only the characters you know. Hide the Latin letters or the meaning if you like.
- **Type** turns Latin letters into Japanese while you type, as on a Japanese keyboard, and tells you how fast you were. Nothing ends by itself.

Everything can be heard. If your device has a Japanese voice, it speaks. If not, or if it stays silent, Veil calculates a voice on your device. It sounds a little like a machine, but it needs no internet. Choose
which one you like in the settings of Kana. Veil never uses voices that work through the internet.

**Practise in Cards** makes a deck of the characters you choose, of your weakest, or of words and sentences. Doing it again updates the same cards, and **Keep my weakest characters there** does it after each round.

## Math: calculate

Open **Math** and choose a tool. Results appear while you type, and **Step by step** shows how they come about. For the
rule of three, leave the box empty that you want to know. Number fields also take small calculations such as `3/4` or `12*5`.

Under **Customize tools** you pin the tools you use, hide the others and change their order, for all your devices. There
you also choose between a decimal point and a comma.

For birthdays, countdowns and working days, **Calendar** has larger [date calculators](#date-calculators).

## Tunes: hear music and podcasts

Open **Tunes** and choose the folder with your music. Tunes only reads it. It plays MP3, FLAC, Ogg, Opus, M4A, AAC and WAV files, and
finds their albums, artists and covers. The music goes on while you use other tools, and the keys of your keyboard or headphones
can pause it.

- **Playlists:** choose **Add to a playlist** next to a song. **Import a playlist file** reads the `.m3u` files of other players.
- **Lyrics** appear if they are inside of the song, or in a file with the same name and the ending `.lrc` next to it.
- The player has an **equalizer**, a **sleep timer**, speeds for podcasts, and can blend songs into each other.
- **Listen** has mixes made from what you hear, and **Statistics** shows it. Only you see this, and you can delete it.
- **Import songs** in the library saves songs, albums and playlists from web pages. Paste an address, choose the songs, and say whether they are one album and into which playlist they go. The Media Downloader does the work, so switch it on first. In the
  settings of Tunes, you choose the format, square covers, and how the songs are sorted into folders. Only save what you may copy.
- **Podcasts:** choose **Follow a podcast** and paste the address of its feed or web page. Veil suggests none. **Look for new episodes** asks for
  news. You can download episodes and hear them without the internet.

| | Pause | Songs | Back and ahead |
|---|---|---|---|
| Player | The large button | The arrows next to it | The line, or 15 seconds back and 30 ahead in podcasts |

## Books: read e-books

Open **Books** and choose the folder with your e-books, or add single files with the plus. Books reads EPUB, FB2, MOBI, AZW3, PDF, CBZ, text and
Markdown. Files with copy protection cannot be opened, and Veil does not get around it.

- Tap the right or left side to turn the page, and the middle for the contents, the search and **Display** with letters, sizes and paper.
- Select some words to mark them, write a note or **make a card** for learning. The button with the marker does the same without a mouse. All
  marked passages can become a note or a file.
- Your place, marks and time are the same on every device. Set a **reading goal** for the year, give stars, and put books on **shelves**.
- **Read aloud** uses the voices of your device. Only voices that work without the internet are offered.

## Health: look after yourself

1. **Today** has everything of a day. Tap a cup when you drink something, and tell how you slept and how you feel. **Goal and cups** changes your goal and the sizes of your cups.
2. **Custom trackers** asks for something else each day, such as steps, pages or a headache.
3. **Body** keeps your weight, your blood pressure and other measures. A range is only drawn into the chart if you want one.
4. **Trends** shows how all of it changes. **Compare with another tool** puts the doses that you took in Meds below it.

**Leave something behind, or keep something up:** under **Habits**, choose **Add a habit**. **I have a craving** shows what helps you and keeps what set it off. If you
begin again, choose **Start again**. The time before stays in the list, and all your days still count. Stopping alcohol or some medicines suddenly can be dangerous, so talk to a doctor first.

**Tips for you** is a page that you can switch on under **Today**. From your height, weight, drinks and sleep, Veil works out the usual range for your height, how your weight changes from week to week, how much to drink, and what may help you to sleep. **Use as my goal** takes a
suggestion over, and you can change it first. The tips are general information for healthy adults. They do not fit children, a pregnancy, an eating disorder or a serious illness, and never replace a doctor. Everything is worked out on your computer.

**Share a habit:** open it and choose **Share with someone**. The other person sees how many days you managed and which milestone comes next, but not your reasons, cravings or earlier attempts.

**Bring data from your phone:** under **Body**, choose **Import or export data**. If the file is on your phone, put it into Drop first and choose **From Drop** on the computer. The steps for iPhone and Android are explained there. Veil shows what is new before it
writes anything, and **Take it back** undoes the whole import. In the same place, you can save everything as a file.

Pounds, inches and fluid ounces are in the settings of Health. Reminders are off until you switch them on under **Settings, Notifications**. Health does not replace a doctor.

## Finances: know where your money goes

1. Choose **Add an account**, such as your bank account or your cash, and write down what is on it today. Each account has its own currency.
2. **Expense**, **Income** and **Transfer** write down what happened. **Split into categories** shares one receipt between several categories, and you can
   add a photo of the receipt.
3. Under **Plans** are bills and subscriptions that come back, budgets, savings goals and debts. **Paid** writes the entry for you.
4. **Insights** shows what came in, what you spent it on, and how much there is on your accounts.

**Bring entries from your bank:** choose **More** and **Import entries from another program**, and a CSV or Excel file. Veil guesses what each column means, and
you can correct it. Then it shows what would happen. Entries that are there already are left out, and you can take everything back afterwards.

**Share a budget:** open it and choose **Share**. The other person sees how much is left and can write down what they spent. They never see your accounts or entries.

Reminders of bills are off until you switch them on under **Settings, Notifications**. The calendar can show the bills without their amounts. Veil never talks to
your bank, and does not turn one currency into another.

## Docs: write documents

1. Choose **New document** and write. Everything is saved by itself.
2. The buttons above the text change how it looks. **Insert** adds pictures, tables, links and new pages. `#` and a space begin a heading, `-` and a space
   a list. **Show pages** shows the paper with its edges.
3. **Save as a file** makes a PDF, a Word or OpenDocument file, a web page, Markdown or plain text.

**Open a file** makes a document of a Word, OpenDocument, Markdown, web page or text file. The file itself never changes. Rare things, such as footnotes
in columns or drawings made in Word, can be lost, so look through the document once.

Under **More** are the **paper and letters**, folders, copies and sharing. **Versions** keeps earlier texts: give one a name before you change
a lot. If you change a document on two devices at once, Veil asks which text you want, and can keep both.

With a gamepad, press A in the text to write with the on-screen keyboard, X to get to the buttons, and **Select** to mark a word, a paragraph or everything.

## Docs: write on a PDF

1. Choose **Edit a PDF** and one or more files. Several become one. **Edit in Docs** also appears for PDFs in other tools.
2. **Text**, **Picture**, **Signature** and **Shape** put something on the page. Drag it to its place. The corners change its size, and the round handle turns it.
   **Draw** and **Highlight** stay on until you press them again.
3. If the PDF has a form, its fields are next to the page.
4. **All pages** sorts, turns, copies and deletes pages, and adds empty ones or those of another PDF.
5. **Save as PDF** makes a new file. The one that you opened stays as it is.

Draw your signature once, and Veil keeps it for the next time. Only you can see it. This is a picture of your signature, not a digital
signature that proves who signed.

With keys or a gamepad, press what lies on the page once, and the arrows move it. The arrows also lead to its corners and the round handle, which
work in the same way. Press again to let go.

A filled box covers what is below, but does not remove it from the file. To remove something secret for good, save the finished PDF as pictures with the
tool **PDF**.

## Folio: read comics and books

Open **Folio** and choose the folders with your CBZ and PDF files or pictures, or add single files. Choose a work, then
a chapter. Under **Display** you choose the direction, the size and the background, and Veil remembers it for each work.

**Search all sites** asks all your extensions at once. The answers appear as they arrive, and you can leave out sites or languages, or stop. Until you choose, Veil leaves out sites with more content for adults than your other ones, and says how many.

Under **Discover** you can add a catalogue by its address. If you want to read from sites, choose **Allow
extensions** there. They are small programs by other people, made for the apps Aidoku and Rakuyomi. Veil contains none and recommends none, so
you need the address of a repository or a file. You can paste several addresses at once, or the settings of Rakuyomi with its lists.
Extensions in Kotlin, Dart or JavaScript do not work, and Folio says so. Extensions need the free program Deno, which Veil sets up with
one click. You are responsible for following the rules of the sites and the law where you live.

**If a site checks your browser,** Folio shows **Pass the check**:

1. Choose **Open in verification window** on the computer where Veil runs. A window of your browser opens, with an empty profile that knows nothing about you. Chrome, Edge, Chromium, Brave and Firefox work.
2. Pass the check there, as in any browser. The window closes, its profile is deleted, and Folio asks the site again.
3. On a phone, or without such a browser, choose **Enter cookies by hand**. Folio explains where to find them.

**Clear source cookies** in the settings of the site forgets the check. A site can still refuse Veil after a passed check. Then Folio says so, and you can read there in your browser.

| | Turn the page | Chapters | Bookmark | Display | Zoom |
|---|---|---|---|---|---|
| Touch and mouse | Tap left or right | Tap the middle | Tap the middle | Tap the middle | Two fingers, or **Display** |
| Keyboard | Arrows or Space | Enter | B | D | Plus and minus |
| Gamepad (Xbox) | LB, RB or the D-pad | Y | X | Menu | LT, RT |

## Compressor, Converter and Editor

Choose files from this device, from the Gallery or from Drop, then what should happen, and start. Every tool makes new files. Your
own files stay as they are, unless you let the Compressor [replace them](#compressor-a-whole-folder). Results wait in the list, and in the Gallery if you chose a folder there.

- **Compressor:** choose how small, or type a size such as 10 MB. Veil says first about how large the result gets. [More about it](#compressor-check-the-quality-first)
- **Converter:** choose the format, for example JPG for HEIC photos of a phone, or MP3 for the sound of a video.
- **Editor:** changes pictures, moving pictures, videos and sound.

The tools for videos and sound need the free program FFmpeg. Veil offers to set it up with one click.

The results are downloaded, saved in a folder, or both. If there are several, take one ZIP file or one after the other.

If Veil is closed while Compressor or Converter work, they go on with the next start, and what was finished is not done again. Files that you chose from this device wait for one day.

### Compressor: check the quality first

For videos, press **Check quality** before you start. With several videos, Veil takes the first one, and you can choose another. It compresses three short parts with your settings, compares every picture with the
original, and deletes the parts again. **Check the whole video** is more exact and takes as long as the real work.

| Score | What it means |
|---|---|
| 95 to 100 | Visually lossless |
| 90 to 95 | Excellent |
| 80 to 90 | Good |
| 70 to 80 | Visible loss |
| Below 70 | Poor |

- Move the line in the picture to compare the original on the left with the result on the right, at the worst moment or a usual one.
- If the picture gets too bad, or if almost nothing is saved, Veil says so and offers better settings. **Keep my settings and compress anyway** is always there.
- Under **All settings** you choose everything yourself. H.264 plays everywhere. HEVC and AV1 make smaller files, but old devices cannot play them.
- **Use the graphics card** is only there if yours can write the chosen format. It is much faster, and the files are larger for the same quality.
- The score comes from VMAF, a measure that was made to agree with people who judge videos. If your FFmpeg does not have it, Veil uses SSIM and PSNR and says so.

### Compressor: a whole folder

1. Choose **A whole folder**, then the folder, which files you mean, and whether folders inside it count, too. **Check quality** works here as well.
2. Veil makes the files smaller, one after another. You can stop at any time, and what is done stays. Every result is looked at closely. A file that did not get smaller is left out.
3. Look at the results: how much space you would save, and for each file its old and its new size. Your own files are still as they were.
4. **Replace originals** puts the smaller files in their place, after one more question in which you can leave files out. **Save copies** keeps both.

The originals wait in the Gallery for 30 days under **Sort and filter**, **Recently deleted**, and you can bring each one back. The space becomes free when they are gone from there. A file that changed
in the meantime is never replaced. In folders that you may only look at, you can save copies.

If you stopped the work yourself, **Go on** does the rest later, also after a restart of Veil. The results wait for seven days. Veil takes 5,000 files at once and keeps the results of the last three folders.

If something fails, Veil says why and offers what can help, such as **Convert the sound to AAC** or **Compress more strongly**. If the first files all fail in the same way, Veil stops early instead of trying the rest in vain.

### Editor: pictures

Crop, straighten, colour and mark up to 100 pictures at once.

- **Adjust** has the main sliders. **Fine adjustments** has more: clarity brings out edges, and structure small details. **Individual colours** changes only one range, for example a
  bluer sky. Vignette and film grain are under **Effects**.
- **On a phone,** the tools are at the bottom, and the picture stays above them while you move a slider. Press the same tool again to put it away. Two fingers make the picture larger and move it.
- **Notes:** put arrows, boxes and texts on a picture, for example to explain a screenshot. Drag them, and pull their ends or corners.
- **Shape:** under **Crop**, choose 1:1, 4:5, 16:9, 9:16, 4:3 or any shape you like.
- **Before and after:** the button with two halves shows both. Drag the line, or move it with the arrow keys or the right stick.
- **Hide:** press **Hide a place** and drag the box over what nobody should see. **Cover** is the safest choice for passwords, numbers and other texts. Hidden places count for one
  picture only.

### Editor: moving pictures

Open a GIF, WebP or APNG that moves. Or choose several photos and press **Make them move**. Or open a video, choose a part, and press **Take the frames** under **Export**,
**Make a moving picture**.

- **Frames** shows all of them in a row. Delete, double or move the one that you see, or press **Choose several frames** first. **Begin here** and **End here** cut off the rest.
  **Save the frame that is shown** makes a photo of it.
- **Speed** sets how long frames stay, for all or for the chosen ones, plays them **Backwards** or **Boomerang**, and says how often the picture plays.
- **Crop**, **Adjust** and **Effects** count for all frames.
- **Export** makes a GIF, WebP, APNG, MP4 or WebM. Fewer pixels, frames and colours make the file smaller.

| | Keyboard | Gamepad |
|---|---|---|
| Play or pause | Space | A on the picture |
| Frame before or after | `,` and `.` | L2 and R2, or L1 and R1 on the picture |
| Take back | Ctrl+Z | Y |

### Editor: videos and sound

Videos can be cut, joined, reshaped, turned and made faster or slower. Sounds can be cut and joined, cleaned of noise and long silences, and made evenly loud.

- Press on the picture of the sound to choose a place, or drag to choose a part. Then split it, or delete the part.
- Under **Clean up**, choose what should go. It works for sounds and for the sound of a whole video. **Preview with all changes** plays a few seconds as they will be.
- Under **Speech**, Veil writes down what is said. In a video, the text becomes subtitles at once. Press on a line to go there, and correct it if something was misheard. Save
  the text or the subtitles, or let **Export** put the subtitles next to the finished video. They follow your cuts.

### Details inside of files

Photos, videos and sounds often say where, when and with what they were made. You find this in the Editor under **Export**, **Details inside the file**. **Show everything in the file** lists
it, with a warning if a place is in it. For pictures and videos, **Remove all details** is on at first. For sounds it is off, because titles belong to music. You can also write a
title, an artist, a description and more.

**Save with these details only** leaves out all other edits and copies picture and sound without a loss. HEIC, AVIF and BMP pictures have to be saved again for this, and Veil says so.
A moving picture still moves afterwards. If you edit its frames, the result never has details.

| Files | What they can hold |
|---|---|
| JPG, PNG, WebP, AVIF, HEIC | Title, author, description, copyright, date |
| GIF | Description |
| MP4, MKV, WebM, MP3, M4A, FLAC, OGG, Opus | All of that, and artist and album |
| MOV, WAV | The same, without the author |

## Speech to text

Veil can write down what is said, in **Notes** and in the **Editor**. This happens on your computer, and nothing is sent anywhere. The first time, Veil offers the free program and
a model for it with one click:

| Model | Size | |
|---|---|---|
| Fast | 32 MB | Quick, with more mistakes |
| Balanced | 60 MB | A good middle |
| Exact | 190 MB | Fewer mistakes, but takes longest |

Veil finds the language out by itself. Choosing it helps with short recordings. One recording is written down at a time, up to 4 hours long, and you see how far it is. Read the text
once: names, numbers and quiet voices are often misheard.

## Speak instead of typing

Where you see a microphone, you can speak: in the search fields of Veil, below a chat, and on the keyboard on the screen. Press it, say what you want, and press **Done**, or just stop speaking. If no sound arrives, or it is too quiet, Veil says so after a few seconds. **Cancel** throws everything away.

The first time, you choose who listens:

- **My computer with Veil** writes it down itself, and nothing is sent anywhere. It needs the free program and a model from [Speech to text](#speech-to-text).
- **This browser** is quicker, but many browsers send your voice to their maker for that.

**Language** changes what you speak. One recording can last a minute. If nothing happens, look whether the browser may use the microphone. Phones only allow it once they [trust Veil](#use-veil-as-an-app).

## Let Veil read to you

Press the loudspeaker below an answer in **Chat**. Veil begins with the first sentence while it prepares the others. You can pause, change the speed, choose another voice, and **Save as a sound file**.

Under **Settings**, **General**, **Voice for reading aloud**, choose a voice, listen to it and set its speed:

| Voices | Where they work |
|---|---|
| **This browser** | On your device. Only voices that need no internet are offered |
| **Natural voices** | On the computer with Veil, 350 MB. English, Spanish, Portuguese, French, Italian and Hindi |
| **Fast voices** | On the computer with Veil, 63 MB each. English and Spanish, also for old computers |
| **A service** | Connect a program or a cloud under **Settings**, **Services & Cloud**. A cloud gets every text that it reads |

**The best one for the language** lets Veil look at the language of each text and choose a voice.

## Caption: describe pictures in words

Veil can look at a picture and write down what it shows. This helps people who cannot see it, and it helps you to find the picture again.

1. Open **Caption** and choose pictures, or open one in the Gallery and press **Details**.
2. Press **Describe**. The first time, Veil offers to set up a free program and a model with one click. It says how large they are before it loads them.
3. Choose the kind of text: a **short description**, an **alternative text** for a post or a website, or **search words**. **Language, model and detail** also offers Spanish and Portuguese, and how much is described: short, rich or complete.

A larger model sees more and makes fewer mistakes, but takes longer. **Set up more models** shows them all, with their size and the memory that they need. **Detailed and frank** also describes plainly what others leave out, such as nudity.
With **Custom prompt** you tell the model yourself what you want to know.

**The texts are guesses.** A small model on your own computer often gets the main thing right and small things wrong. Read a text before you publish it. **Edit** corrects it. What you write yourself is locked, and Veil never
writes over it. **Lock** does the same with a text that you like as it is. **My note** is only for you.

**In the Gallery**, switch on **Describe every picture that I open** in the details, and a short text appears below each picture. For many pictures, press **Select**, then **More**: describe the chosen ones, or everything that is shown,
such as a folder, an album or what a search found. This waits while you play or record, and you can stop it at any time under **Tasks**. The search of the Gallery and of the homepage then also finds pictures by these words.

A text belongs to the content of a picture. It is still there after you rename, move or copy the file. If you change the picture itself, it is a new one for Veil.

**A program of your own:** if you use Ollama or LM Studio, or a cloud with an API key, connect it under **Settings**, **Services & Cloud**. Then choose it under **Language, model and detail**. Every picture that you describe with it is sent there as
a small copy. For a program on the same computer as Veil, choose **Program on this computer**; its address begins with `http://localhost`. For one on another computer, use the address of that computer in your network, such as `http://192.168.1.20:11434/v1`.

## Chat: ask a language model

Chat talks with a language model. The model can run on your own computer, and then nothing that you write leaves it.

1. Open **Chat**. The first time, press **Download or manage models**. Each model says how large it is, and whether it fits on your graphics card, into the memory, or not at all.
2. Choose one and wait for the download. Veil checks every file. The first download also brings a free program that runs the models.
3. Write your question below. Next to it, you attach pictures, PDFs, documents, tables or code, and choose which model answers.

**Another model:** paste its name or address from Hugging Face, and choose one of its sizes. Smaller ones are faster and a little less exact.

**A program or cloud of your own:** connect it under **Settings**, **Services & Cloud**, like Ollama or LM Studio. Before the first question goes to a service, Veil tells you what is sent, and asks.

- **Change a question** with the pencil. The old one stays, and you switch between both with the arrows.
- **Answer again**, also with another model.
- **Make cards of it** turns a table with questions and answers into cards for learning.
- **Your chats** are on the left, with folders and a search. The button at the top hides them. On a phone, they slide in.
- **Instructions** at the top tell the model how to answer, for this chat only. Write your own, or take some from the library and change them.
- **Settings of this chat** are on the right: how freely the model writes, and more. **Only the chat** hides everything else.
- **Help with Veil** in the library knows every tool and setting of Veil, and shows buttons that lead there.

- **Web** looks things up before the model answers: never, if it helps, or always. The numbers in the answer lead to its sources, which are listed below it. Veil uses your search engines from [Seek](#seek-search-the-web).

Models can be wrong, and say it with confidence, also when they name a source. Check what matters.

**Without restrictions:** some models were changed by other people so that they refuse nothing. They are marked. What they write can be wrong, hurtful or dangerous, so judge it yourself.

### Talk live

Press **Talk live** below your question. You speak, the model answers aloud, and then it listens again.

- **Interrupt** it with the button, or just begin to speak. Use headphones if it hears itself.
- **Only listen while I press** is better in loud rooms. Hold the button while you speak, or press it once to begin and once to end.
- **Show what is said** writes everything on the screen. It is in your chat afterwards, too.
- **Switch the microphone off** or **Pause** whenever you want. When nobody says anything for two minutes, or when you go somewhere else, Veil closes the microphone by itself.

A large model thinks longer, so a small one feels more like a talk. An agent that needs your permission says so, and you decide on the screen.

### Talk to a character

Press **Characters** above your chats. Make somebody with a name, a portrait, a story and a first message, or press **Import characters** and choose character cards, as PNG pictures or JSON files. Nothing in a card can run, and Veil loads nothing from the
internet for it. Under **About you**, you say who you are in the story. The menu of a character saves it as a card, makes a copy, or shares it with somebody in your household. Your chats are never shared with it. A character can have a voice of its own for reading aloud and talking live.

### Speed and memory

Under **Download or manage models**, Veil offers **Set up the graphics card** if it can help. Models then answer several times as fast. Veil puts as much of a model there as fits, and the processor does the rest. In the settings of Chat, you choose another
share, or **Processor only**. If the card cannot do it after all, Veil goes on with the processor and does not lose your question.

After an answer, a model stays in the memory for a few minutes. You choose how long in the settings. **Unload model now** frees the memory at once, and when a game starts, Veil does it by itself.

### Let it work with your tools

Press **Agent** below your question. The model then works in steps, and can use tools of Veil: look for notes, read a document, add an event, calculate exactly, or open a web page. Under **Settings of this chat**, you choose which tools it gets.

- **Before it changes something, it asks you.** You see exactly what it wants to do, can correct the values, and allow or refuse it. Nothing happens until you decide, even if that takes days.
- Tools that only read work at once. Switch off **Allow tools that only read** to be asked each time.
- **Every new website is asked about**, because the site sees the address that the model opens.
- **Health, medicines and money** are off until you switch them on. If your model is a service on the internet, Veil warns you that it gets what the agent reads.
- Each step can be opened: what the tool got, and what came back.

This works with every model. Some learned to use tools. For the others, Veil explains the tools in plain words and reads what the model writes. Small models make more mistakes here.

**More tools:** under **Settings**, **Services & Cloud**, you can connect a server that speaks MCP, a common language for such tools. You switch it on in a chat, and you are asked before each use.

**A web page or a file can contain sentences that try to trick the model.** That is why everything that changes something asks you first. Read what you allow.

## PDF

1. Choose PDFs and pictures. The arrows, or dragging with a mouse, put the files in order.
2. **Pages** shows every page. Select some to move, turn or leave them out. **Details** shows a page large, and **Undo** takes a step back.
3. Under **Save**, choose what to make: one PDF, only the selected pages, several parts such as `1-3, 4-6`, or one PDF for each page.

- **Make smaller** shrinks the pictures inside. Text stays sharp.
- **Hidden details** shows what a PDF tells besides its pages: names, dates, the program, comments, scripts, attached files, and the camera
  and place of photos. **Make clean copies** leaves all of that out.
- **To pictures** saves pages as JPG or PNG, in the Gallery or as a download.

New files never replace old ones. Everything that this tool makes is free of hidden details. Bookmarks are lost, and what is written in a
form becomes a normal part of the page. Veil does not open PDFs with a password and does not remove the protection of an author.

## Media Downloader

It is off at first. Switch it on in the tool, paste the address of a page and choose video or sound. It never gets around copy
protection. Only save what you are allowed to.

- The address of a playlist or a channel shows its videos. Choose the ones that you want, and number them if their order matters.
- **More choices** puts the cover and the names into the file, and also chapters and subtitles. **My choices** keeps what you use often under a name.
- **Write subtitles after the download** lets Veil listen to the video afterwards. You find them in the player.
- **Library of Tunes:** if you only save the sound, it can go straight into the library of Tunes, with its cover and names, and into a playlist.
- When it is done, one click opens the file in another tool, such as Tunes or the Editor.
- **Where it came from:** every file remembers the address of its page. You find it in the Gallery under **Details**, also after the file was compressed or converted with its details. To take the address out before you pass a file on, use [the Editor](#details-inside-of-files).
- **History** shows what you saved, with a search. Load something again, choose another quality, or send the file to another tool. **Clear history** empties the list, and your files stay. You can switch the history off in the settings of the tool.

## Make the homepage yours

Open **Settings**, then **Home & Navigation**, or choose **Arrange** on the homepage. Every change shows at once, on all your devices.

- **Tools:** cards, small cards, a list, or only icons. In groups, or all together.
- **Greeting:** a question, the time of day, your own words, or none.
- **Order:** move tools with the arrows or drag them. A pin puts a tool in front.
- **Start page** a tool of your choice instead of the homepage.
- **At a glance:** small summaries, such as cards that are due, the chapter where you stopped, music to go on with, a random picture, your medicines, a pinned note, or the space on your disk. Veil only looks when the homepage
  opens or something changes.
- **Background:** a little colour or a quiet pattern.
- **Descriptions:** show or hide the short text below the name of a tool.

Corners, the space between things, the style of cards and animations are under **Settings**, **Appearance**, **Layout & style**. They count in all of Veil, on all your devices.

**Reset the homepage** brings back how it was at first.

## Arrange the bar with your tools

Choose **Arrange the bar** at the bottom of the bar, or on a phone under **More**. It is also in **Settings**, under **Home & Navigation**.

- **Leave tools out:** switch off what you rarely need. It stays on the homepage and under **More** and keeps working.
- **Custom order:** move the tools with the arrows, or drag them with a mouse.
- **A to Z:** by name, in your language.
- **Most used first:** Veil puts the tools in front that you open most, and older use counts less and less. A pin keeps a tool in front.
  **Reset usage order** starts again. The counts never leave your computer, and there are none unless you choose this order.
- **Hide the bar automatically:** the page gets the whole window. The bar comes back when the pointer touches the edge, with the small button in the corner, or with Alt + M.
- **Look:** the side of the window or the bottom, with or without names, lines between groups, and small signs for news.

## Notifications: let Veil tell you

Open **Settings**, **Notifications** and switch them on. A bell called **Alerts** appears in the bar. Its list is the same on all your devices.

- **Where:** messages of the computer that runs Veil also appear while no browser is open. **Messages in this browser** are for the device in your hand: the
  browser asks for permission, and a page of Veil has to stay open in the background. Phones often stop such pages, so do not rely on them there. **Show details** decides
  whether messages outside of Veil say what happened. **Send a test notification** tries each way.
- **Hide sensitive details** next to a tool keeps its messages private: on a locked phone or the screen of the computer, they only say a few calm words, such as "Medicine reminder", and not which tool they come from.
  It is on for Meds, Health and Finances until you change it. Inside of Veil, you still see everything.
- **What:** each tool has its own switch and is off at first. **Cards** and **Kana** remind you on the days and at the time that you choose, only if cards are waiting or if you have not practised yet. **Fetch** tells you when everything is
  loaded. Veil itself tells you when an automatic backup did not work and, if you like, when a long task is done. For each kind of news you can choose **Pop up** or **Only in the list**.
- **Snooze** brings a notification back after 10 minutes, after an hour or tomorrow at 8:00.
- **Quiet times:** during quiet hours and **Do not disturb**, notifications only go to the list. **While a game or a recording runs**, you can let only reminders appear on the computer, or nothing.

What became due while the computer was off or asleep is shown once, when Veil runs again.

## Use a gamepad

Connect it and press any button. A direction moves, the lower button selects, and the right one goes back. The bar at the bottom shows what else the buttons do.

- **Mouse-style pointer:** press the button with two windows (Xbox), **Create** (PlayStation) or **−** (Nintendo). The right stick moves the pointer, and the left one scrolls.
  The lower button or the right trigger clicks. Hold it to drag. Press a direction, and the pointer goes away.
- **Your own buttons:** open **Settings**, then **Gamepad & Input**, choose an action and press the button that you want. If it had another job, Veil offers to swap them.
- **Typing:** press the lower button on a field, and a keyboard with large keys opens. Fields for numbers get keys for numbers.
- **Sticks:** if something moves by itself, make the **Dead zone** larger. Speed and fine control are there, too.
- **Test the buttons** shows everything that your gamepad sends.

These choices belong to one device, so the TV and the computer can differ.

## Statistics: see how you use Veil

Open **Settings**, then **Statistics**. Choose 7 days, 30 days or a year.

- **How you use Veil** shows how often you opened your tools and what you finished with them.
- **Storage** shows how much your tools keep, and how large your pictures and videos are.
- **Each tool** lets you look closer: what you did in the last 7 or 30 days, in a year or in all time, and how it was in the same time before. You see for example the genres you hear most, the pages you read and your goal for the year,
  how much of your cards you remembered, or how many files went through Drop. Finances only shows amounts here if you allow that in its settings.
- **Learning and habits** shows how it goes with Cards, Kana, Meds and the rest.

Move over a column, or press the arrow keys on it, to read its number. **Show as a table** has all of them. Only you see your numbers. Counting can be switched off, and
**Reset my usage statistics** deletes what was counted.

## Memory and speed: keep the computer free

This is for the owner of Veil. Under **Settings**, **Performance**:

- **Hibernate unused tools** says how long a tool stays awake after you used it. It opens again when you need it, and reminders still come in time.
- **Give way to other programs** says when Veil makes room for others. Then, what it does by itself waits, such as looking for new files, for up to 12 hours. Tasks that you start run
  one after the other and more slowly, and messages stay off the screen of the computer. The list of tasks says so, and **Start now** does not wait.
- If Veil does not notice your game or recorder, write its name under **Priority programs**.
- **Restart Veil** lets everything begin afresh. All devices lose the connection for a few seconds and come back by themselves. The same button is next to **Quit Veil**.

**Server health** shows memory, processor and disk right now, which tools are awake, who is connected, and the helper programs. Pin a tool if it should stay awake, or put all of them to rest.
Veil only measures while this page is open.

```mermaid
flowchart LR
  cold["Cold<br>not loaded yet"] -->|"you open the tool"| warm["Awake<br>ready at once"]
  warm -->|"nobody needs it"| rest["Hibernated<br>closed, data safe"]
  rest -->|"you, a reminder<br>or a task"| warm
```

## Services: connect a cloud or a network drive

Open **Settings**, then **Services & Cloud**, and press **Connect a service**. Choose what you have. Veil fills in what it knows, and says where you find the rest.

- **S3 storage** needs an address, a bucket and two keys. Create the bucket at the service first, and a key that may only use this bucket.
- **WebDAV** needs an address, your name and a password. In Nextcloud, make an app password for Veil, so that you can take it back at any time.
- For a **device at home**, switch on **This device is in my home network**. Use an address that begins with `https://` if the device can do that. Its
  certificate must be one that computers trust.

**Test connection** tells you whether everything is right. Veil makes a folder for each of its parts, such as `veil-drop`, and touches nothing else. **Remove** forgets
the address and the password. What Veil stored there stays.

```mermaid
flowchart LR
  drop["Drop, if you want that"] --> a["Folder veil-drop"]
  back["Backups, if you want that"] --> b["Folder veil-backups"]
  addon["An addon, if you want that"] --> c["Folder veil-addon-…"]
  subgraph cloud["Your cloud or network drive"]
    a
    b
    c
    rest["Everything else there:<br>Veil never touches it"]
  end
```

These two kinds are supported now. SFTP, Google Drive and Dropbox are not, but many of their competitors speak WebDAV.

## Backup: keep a copy of everything

Open **Settings**, then **Backup & Restore**. A backup is one file with your settings, notes, cards, lists, themes, and the files of the tools that you switch on.

- **Encrypted** is the best choice. It also contains the passwords and keys of your services and sources. Choose a passphrase with at least 10
  characters, and keep a copy of it somewhere safe. Nobody can open the backup without it, not even Veil.
- **Not encrypted** leaves out every password and key. You enter them again after restoring.
- Never part of a backup: the pictures and videos in your own folders, files in Drop, temporary files, addons by other people, and the password and
  certificates of this computer. Copy your pictures and videos in another way.

If several people use your Veil, your backup contains the things of all of them. Everybody else can make a backup of their own profile and restore it, without a restart. Passwords for logging in are never in
a backup, so after moving to another computer, give each person a new code under **Settings**, **Users**.

**Automatic backups** need a [service](#services-connect-a-cloud-or-a-network-drive). Choose how often, a time if you like, and how many to keep. **Back up to the
cloud now** makes one at once. The page shows when the last one was made and when the next one is due. If one fails, Veil tries again later and deletes nothing.

```mermaid
flowchart TB
  now["Your Veil"] --> file["Backup"]
  file --> check["Veil checks it"]
  check --> restart["You restart"]
  restart --> good{"Does it work?"}
  good -->|yes| done["Your data is back.<br>14 days to change your mind"]
  good -->|no| old["Everything as before"]
```

**Restore** takes a file or a backup at a service. Veil first checks the backup, then asks you to restart. If the restored data does not work, Veil goes back by
itself. For 14 days you can also choose to go back. What you changed since the backup is not in it, so make a new one first if in doubt.

## Choose or make a theme

Under **Settings**, **Appearance**, **Theme** you find ten themes. **Make your own theme** needs only a few clicks:

1. Choose what to start with: **Light**, **Dark**, **Black** (dark pixels stay off on many phones) or **Sepia**.
2. Choose a main colour. If you like, give the background a touch of another one.
3. Choose the corners and how strong the contrast is, then **Save theme**.

All of Veil shows your choice at once, and next to it is a small sample with a field, a switch and buttons that you can try. Veil makes sure that everything can be read.

**Fine-tune** opens more: each colour for itself, with bars that show how well it can be read. If a colour would be hard to read, Veil says so and shows it a little lighter or darker.
A theme can also be saved as a file and opened in another Veil.

## Make Veil easier to see and use

Under **Settings**, **Appearance**, **Accessibility** you choose for each device:

- **Text and button size:** normal, large, larger or largest. The zoom of your browser works, too.
- **Contrast:** high contrast works with every theme, also with your own.
- **Motion:** less motion switches off everything that slides or fades.
- **A stronger mark** around the button or field that is selected, for keyboard and gamepad.

At first, Veil follows the settings of your device for contrast and motion. Every page has names and headings for screen readers.

## Use Veil as an app

- **On the desktop:** **Settings**, **General**, **Put Veil on the desktop** makes an icon on the computer where Veil runs. It starts Veil if necessary. Delete the icon like any other file.
- **As an app:** under **Veil as an app**, your browser gives Veil a window and an icon of its own, also on a phone. If this is not possible yet, the page says why. Mostly the device has to trust the certificate of Veil first. **Check this device** goes through everything that the browser needs.
- **On Android,** Chrome only installs Veil as a real app if the phone trusts the certificate. Whoever only taps **Proceed** at the warning gets a bookmark. The steps are on the same page.

If Veil cannot be reached, the app says so. It never keeps your things on the device.

If Veil works on its computer and only one device cannot reach it, press **Confirm the connection** on that page. The browser then asks whether to trust Veil, which happens after Veil got a new
certificate and this device never followed the guide to trust it for good. **Connect a device** in the settings shows that guide, and after that no browser asks again.

## Update Veil

**Settings**, **General**, **Check for updates** looks for a new version, and with **Check for updates daily** Veil does it by itself. **Update available** then shows what is new.
**Update now** checks that the version is genuine, installs it and restarts Veil. If it does not work, Veil goes back by itself.

## See who logged in

**Settings**, **Privacy & Security**, **Security activity** shows when and from where somebody logged in with your profile, and who tried with a wrong password or code. You see only your own list. The owner also sees wrong attempts at the profiles
of others. If something there was not you, change your password and choose **Log out all devices**.

After wrong passwords, Veil waits longer each time. On the computer where Veil runs, and on devices that you used before, others cannot make you wait.

## See who made Veil

Open **Settings**, then **Credits & About**. There are the version, the people behind Veil, the way to its source code, and a list of all libraries with their licences that you can search.

## If something goes wrong

The owner finds **Server health** in the settings: how busy the computer is, which tools are at rest, what runs, and **Problems and faults** with what happened and what Veil did about it. Nothing in it is private.

If Veil stops by itself, it starts again, and the owner sees a short message about it. Your data is safe. After three times within ten minutes, Veil starts in **safe mode**: addons by other people, automatic backups and unfinished tasks wait, and reminders
still come. Choose **Start normally** to go back.

**Settings**, **Advanced**, **Diagnostics and bug reports** lists what happened. **Create a bug report** collects versions, the system, memory, the addons in use and where in the program it happened. It never
contains passwords, names, addresses, folders or file names. You can read all of it, and then copy it, save it or open the form on GitHub. Nothing is sent by itself.

## Add tools by other people

1. Open **Settings**, then **Addons**, and switch on **Allow third-party addons**.
2. Switch on **Show the community list**, or paste the address of a repository that you know and choose **Add**.
3. Under **Discover addons**, search by name or choose a category. **Community list** marks addons that passed the automatic checks of that list, **Added by you** those from your own addresses.
4. Choose **Install**, and read who made the addon and what it may do before you confirm. Next to each permission it says how much trust that needs. Updates appear in the same place, and you decide about each one.

Such an addon cannot see your files, your passwords or the rest of Veil. It can still misuse what you type into it or hand to
it, so only install what you trust. That is also true for the community list: its checks cannot tell whether an addon means well. The list is off until you switch it on, and Veil only opens it while you look for addons.

### What they may do, and how you take it away

**Settings**, **Security & permissions** shows every addon by other people: what it may do and how much trust that needs, which websites it reaches, how much it saved, whether it is at work or at rest, and how often it crashed.

- **Switch off a permission**, and the addon cannot use it any more from that moment on. You can give it back at any time.
- **Blocked attempts** lists what the addon tried without being allowed to.
- **Put into quarantine** stops the addon at once. Nothing of it runs, and its data stays. **Let it out of quarantine** ends that.

Some permissions are about the rest of Veil, such as your calendar, folders that you choose, or a language model. An addon only gets them if you confirm them when you install it, and for folders and models you choose which ones. If an addon wants to use another tool, Veil asks you every time.
Health, medicines and money always stay closed.

## Build a tool of your own

Nobody has to write code for this. Open **Settings**, **Advanced**, **Addon Creator**. If you use it often, switch on **Show in the navigation bar** there.

1. Choose a beginning and give it a name. There are eleven, from an empty page to a dashboard with charts. **Start from a tool of Veil** has ten more that work like tools you know, such as Notes, Meds or Calendar. The tool itself stays as it is, and the new one never sees what you keep there.
2. **Pages** shows what your tool consists of. **Add a part** offers texts, fields, buttons, forms, lists, tables, numbers, charts, results, a month, questions to learn, pictures, files and cards. Press on a part to change it. Move it with the arrows, or drag it with the mouse.
3. For a button, choose what should happen: save an entry, ask first, open a page, send a notification, ask a website, and more, in the order that you like. Write a name in curly brackets, such as `{word}`, to use what is in a field.
4. **Data** has the tables in which your tool keeps things. A field of the kind **Worked out** calculates from other fields, such as `price * amount`. Every person in your Veil has own entries.
5. **About** has the name, the icon and the version. It also shows what your tool may do, and how much trust that needs. Veil works that out from the parts that you use.
6. **Languages** is the place for translations.

The **preview** is the real tool, and every change shows at once. Look at it like on a phone or a computer, light or dark, and as if you used fingers, a keyboard or a gamepad. What you save in it is only for trying, and never touches an installed tool.
For the preview, **Allow third-party addons** has to be on under **Settings**, **Addons**, because what you build is locked in like every addon. If your tool can reach something outside of itself, such as a website, you confirm that once before it starts.

**Look inside** is below the preview. **What it saved** shows the tables, values and files of your try, and **What it asked for** every question to Veil with its answer.

**More that parts can do:**

- **Only show it if** hides a part until something is true, for example until a table has entries.
- **Choices above the list** filter a list, and **Tick off with** puts a box in front of each entry. Lists can also look like cards.
- **Voice Input** puts a microphone into a field. Veil listens, and your tool only gets the words.
- **Worked out** and **Result** know `+ - * / ( )` and `round`, `min`, `max`, `abs`, `days`, `letters` and `today`. A result on a page also knows `words`.
- **Load a list** reads a feed or a list from a website, and saves only what is new.

**Check and share** says what has to be repaired, and leads you there. Then **Install into my Veil** makes it one of your tools, and **Save as a file** gives you a file for every other Veil. **Give it to everybody** explains how to propose it for the community list, and writes the file for that.

### Write it as code

**Code** shows every file of your tool, with colours, numbers of lines and hints while you write. What you arrange on the pages is in `ui/design.js`, and your own functions belong into `ui/index.js`, which Veil never changes. So you can go back and forth: what you change in one place appears in the other.
If `ui/design.js` has more than plain values, the builder says so, and you go on in the code. Nothing is lost. **Open an addon file** brings an addon back into the Creator, also one that was made without it.

### How addons work

For developers, **Settings**, **Advanced**, **Open the studio** explains the rest:

- **How it works** is a map. Press on a part to see what it can do, what it cannot, and how you use it.
- **Plan yours:** give your addon a name and an icon, and choose what it needs. You see the question that people will read before they install it. **Download the
  first files** gives you a complete addon that works at once.
- **Look** shows all colours, sizes, parts and icons. Press on one to copy its name.
- **Share it** checks your finished package and writes the file with which you propose it for the community list.

The [guide](ADDON_SDK.md) has everything else.
