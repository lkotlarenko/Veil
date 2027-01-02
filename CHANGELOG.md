# Changelog

## 2.9.1 — Small things put right

### Added
- **Media Downloader:** a saved video or song now says which page it came from. Look at the **Details** of the file in the Gallery. Compressor and Converter keep this address as long as **Keep details** is on.

### Better
- **Compressor and Converter** go on after a restart of Veil, and do not do finished files again.
- **Folio: Search all sites** also says how many sites it did not ask, and one press asks all of them.

### Fixed
- **Chat** could not download a model if llama.cpp was missing or came from an older version of Veil. It only said “Unknown program.”
- **Folio: Search all sites** found no site to ask if all your extensions have content for adults.
- **Speaking instead of typing** stopped hearing soft voices after the first time. Live Mode in Chat had the same problem after an answer.
- **The microphone** now says within a few seconds that it hears nothing, and why that may be.
- **Addon Creator:** a list could show the entries from before a filter if somebody ticked a box and filtered at once.
- **Addon Creator:** the next draft could start while the preview was still loading or asking, and its page got an error for it.
- **Cards:** the button for the deck had no name until the deck was there.
- **Meds:** whoever went to another page while a medicine was saved was taken back to the start of Meds.
- **Text** did nothing in Firefox and browsers made from it, and only said “This did not work. Please load the page again.”
- **Scan** did not find the edges of a page in these browsers.
- **Text** showed some words in English, although Veil spoke another language.

### Good to know
- Everybody who gets a downloaded file can also read the address in it. To take it out, open the file in the Editor and remove its details.

## 2.9.0 — From anywhere

### Added
- **Use Veil away from home.** Three steps in the settings under **Phone & Remote Access** connect your phone over mobile data, or in a Wi-Fi that keeps devices apart. Veil uses Tailscale for this. No port of your router is opened, the address is never public, and everybody still has to log in. One press turns it off again.
- **Seek**, a new tool. Search the web in private, with the search engines that you choose. Veil asks all of them at once and puts what several of them found first. Look for pages, pictures, videos, news, technology and science, and read a page here without adverts. Move websites up, down or out for ever, build lenses for one purpose, and keep results in collections.
- **Seek: answers at once.** Sums, units and colours are worked out on your own computer.
- **Chat: search the web.** Press **Web** below your question. Veil looks things up first, and the answer has numbers that lead to its sources. This works with every model. An agent has a tool for it, and asks you first.

### Better
- **Settings:** your devices have a page of their own, **Phone & Remote Access**.
- **Services:** connect a search server of your own, or a search service with a key.

### Good to know
- Seek brings no search engine. You add the address of a website with a search, a wiki or a news feed, or you connect a service. Some websites do not allow programs to read their results, so look at their terms first. Veil leaves those alone that refuse.
- Search engines see the address of your internet connection, but not your device, and get no cookies.

## 2.8.0 — Say it, make it

### Added
- **Speak instead of typing.** A microphone waits in the search fields of Veil, in Chat and on the keyboard on the screen. Your browser can listen, or your own computer, which sends nothing anywhere.
- **Read aloud.** Press the loudspeaker below an answer in Chat, and Veil reads it to you. Choose a voice of your browser, a natural voice that runs on your own computer, or a service that you connect. Save an answer as a sound file.
- **Live Mode in Chat.** Talk with a model like on the phone. You speak, it answers, and you can interrupt it. Characters can have a voice of their own.
- **Addon Creator: seven more templates,** for pictures, habits, lists, feeds, calculations, charts and talks with a model.
- **Addon Creator: begin with a tool of Veil.** Ten templates work like Notes, Meds, Health, Kana, Text, Calendar, Finances, Feeds, Books and Drop. Change them as you like.
- **Addon Creator: more parts.** Fields that are worked out, parts that only show when something is true, filters, a month, questions to learn, small lines next to numbers, and a microphone in any field.
- **Addon Creator: Look inside.** Next to the preview, you see what your tool saved and what it asked Veil for.
- **Media Downloader: History.** Find what you saved, load it again, choose another quality, or clear the list with one press.

### Better
- **For developers:** SDK 3.2 has a microphone for the fields of addons. An addon only gets the words, never the sound.

### Fixed
- **Chat** could show **Writing…** for ever, if the end of an answer arrived before the answer.

### Good to know
- Many browsers send your voice to their maker when they listen. Veil says so before you choose. With your own computer as the listener, nothing leaves your home.
- Natural voices are for English, Spanish, Portuguese, French, Italian and Hindi. They need 350 MB. The fast voices for English and Spanish need about 63 MB each.

## 2.7.0 — Read and learn

### Added
- **Feeds**, a new tool. Follow websites by RSS, Atom or JSON Feed and read them in one calm place, with folders, stars, search and whole articles. Trackers and invisible pictures are left out. Bring your feeds from another reader as an OPML file, or take them with you.
- **Kana: a path through Japanese.** 140 short lessons lead from the first sign to whole texts, with words, kanji, grammar and eight kinds of questions. Everything is part of Veil and works without the internet.
- **Gallery: videos that move.** Point at a video, and it shows some of its moments. Before you switch that on, Veil says how much space it needs, and you choose the limit. Any moment of a video can be its small picture.
- **Editor: notes.** Put arrows, boxes and texts on a picture, for example on a screenshot.
- **Text: Compress.** A text becomes as few characters as possible, and one press brings back exactly the same text. Choose between rare characters, ordinary letters, emoji and the signs of a plain keyboard.
- **Text: patterns from blocks.** Build a regular expression without knowing one, read in plain words what it does, see every match in colour, and keep your patterns with names and tags.

### Better
- **Editor on a phone.** The tools are at the bottom, in reach of your thumb, and the picture stays in view while you move a slider. New shapes: 1:1, 4:5, 16:9 and 9:16.
- **Gallery** shows wide cards at first. You can go back to squares in the settings.
- **Restart Veil** with one press: in the settings under **Performance**, or next to **Quit Veil**.

### Fixed
- **yt-dlp** no longer offers an update all the time. Veil looked for a file that has another name since 2.6.0.
- If a website refuses the **Media Downloader**, the message now has a button that updates yt-dlp, if there is a newer version, and tries again.
- In the list of tasks, a long title no longer pushes the buttons out of the window.
- After the update to 2.6.0, a phone could show **Veil cannot be reached** although Veil was running. The update gave Veil a new certificate, and Veil's own page then hid the question of the browser whether to trust it. Updates now keep a certificate that still works, and that page has a button, **Confirm the connection**. If your phone is still stuck, delete the saved data of Veil's address in its browser once, and open the address again.
- **Gallery:** a video that moves below your finger goes on when Veil finds new files at that moment.
- On Windows, stopping a program that hangs could leave an error behind, when Windows needed longer than two seconds to end it.

### Good to know
- Compressing is not encrypting: whoever has Veil can open such a text. Use **Encrypt & Decrypt** for secrets.
- The levels N5 to N1 in Kana are an estimate. Strokes are shown for hiragana and katakana, not for kanji.

## 2.6.0 — Easy to reach

### Added
- **Chat: characters.** Make somebody to talk to, with a portrait, a story and a first message, or add a character card that you have as a PNG picture or a JSON file. Nothing in a card can run or load anything from the internet. Share a character with others in your household, or save it as a card.
- **Chat: instructions for each chat,** and a library with ready ones for writing, programming, learning, pictures, stories and translation. Change them as you like.
- **Chat: the graphics card.** Models now use your graphics card where that is possible, and answer several times as fast. If a model does not fit, Veil puts a part of it there and lets the processor do the rest. You choose how much, and **Unload model now** frees the memory. Describing pictures gets faster, too.
- **Chat: open models** that refuse nothing, in four sizes and clearly marked.
- **Chat: help with Veil.** Ask how something works. The answers have buttons that lead to the right place.
- **Fetch: a link collector.** Links wait in batches, with their names and sizes, until you start them. The list of downloads shows the speed as a line and every connection in its own part of the bar. Fetch remembers a folder for each site.
- **Tunes: Import songs.** Paste the address of a song, an album or a playlist. The Media Downloader loads it, and Tunes gets it with a square cover, clean names and tidy folders, and at once into a playlist if you like. From the Media Downloader, sound also goes straight to the library of Tunes.
- **Boards: favorites as files.** If you want, Veil also stores what you mark with the star in the folder **Board Favorites**. Every post is stored once.
- **Gallery: tags by themselves.** One look at a picture finds its description and its tags. Change the tags of many files at once, compare two pictures side by side, and turn a picture while you look at it.
- **Server health.** A page in the settings for the owner: processor, memory, tools at rest, tasks and helper programs, and a history of problems with what Veil did about each of them.
- **Homepage:** music to go on with, a random picture, your days in a row with Kana, medicines and health at a glance.
- **Bar:** it can hide itself, sit at the bottom, and go without names, lines or signs.

### Better
- **Veil as an app on Android.** A check in the settings shows step by step what Chrome still needs before it installs Veil as a real app.
- **Scan** shows its text recognition at the first look. **Extract text** reads a photo right away, and new pages can be read by themselves.
- **Viewer:** the controls stay hidden while you go from picture to picture with the keys or a gamepad. The star on a card has its right shape again.
- **Boards** asks each site less: small pictures come from memory, the same question is never asked twice at once, and a site that wants a rest gets it.

### Fixed
- After an update, a tab that was still open could show **This page could not be opened** until it was loaded again. Veil now renews the page by itself.
- Opening or reloading **Saved** in Boards no longer jumps to **Posts**.
- On some computers, Veil took its own answer for a game and unloaded the model after every question.
- On Windows, describing a picture could fail although the description was complete. Veil now keeps it.

### Good to know
- Chrome on Android only installs Veil as an app if the phone trusts its certificate. Whoever only taps **Proceed** at the warning gets a bookmark.
- The help for the graphics card is a free part of llama.cpp with about 37 MB. It works with cards of all makers.

## 2.5.0 — Make your own

### Added
- **Addon Creator.** Build a tool of your own without writing code. Arrange texts, fields, forms, lists, charts and buttons, choose what each button does, and watch the real tool grow next to it. Find it in the settings under **Advanced**, and show it in the navigation bar if you like.
- **Four examples to begin with:** a list of things, a diary with numbers, something from the internet, and an empty page.
- **A preview that is real.** Your tool runs locked in, like every addon. Look at it as on a phone or a computer, in light or dark, with fingers, a keyboard or a gamepad.
- **Code whenever you want.** Every file has an editor with colours and hints. What you arrange and what you write stay together, and your own functions are never changed.
- **Permissions that explain themselves.** Veil works out what your tool needs, and shows how much trust that asks of others.
- **Check, install, share.** Mistakes are listed with the place where you repair them. Install your tool with one press, save it as a file, or let Veil write what the community list needs.
- **SDK 3.1:** addons can use the charts of Veil and its fields for days and times.

### Fixed
- Subtitles keep the first words of a video that repeats, also on a slow computer.

### Good to know
- To try and install your own tools, the owner of Veil allows addons by other people first. What you build gets no more rights than any of them.

## 2.4.0 — Talk about it

### Added
- **Chat.** Ask a language model that runs on your own computer, so that nothing you write leaves it. Veil downloads the model and the program for it with one click, and tells you beforehand what fits on your graphics card or into your memory. Attach pictures, PDFs, documents, tables and code.
- **Chat: change and compare.** Change a question or let it be answered again. Every version stays, and you switch between them. Save a chat as a file, put chats into folders, search in them, and turn a table into cards for learning.
- **Chat with your own services.** Connect a program such as Ollama or LM Studio, or a cloud with your key. Nothing is sent before you agree.
- **Agent.** Switch it on, and the model works in steps with the tools of Veil: notes, documents, books, calendar, cards, downloads, exact sums, files and web pages. Before it changes something, you see what, can correct it, and decide. This works with every model, also with those that never learned to use tools.
- **More tools for the agent** from servers that speak MCP. You are asked before each use.
- **Security & permissions.** A page in the settings shows everything that addons by other people can reach, how much they saved, how often they crashed, and what they tried without being allowed to. Take away a permission or put an addon into quarantine with one press.
- **SDK 3.0 for addons.** With your permission, addons by other people can use a language model, look into folders that you choose, read dates, numbers and captions, write down speech, read text in pictures, find files behind links, offer tools for the agent and ask to use other tools. Older addons work as before.

### Better
- **Services & Cloud** is arranged by what a service is for, and says what you can do with it after connecting.
- **Large downloads** of models go on where they stopped, also after Veil was closed.

### Good to know
- Models can be wrong, and a web page can try to trick them. Read what you allow.
- A model needs between 1 and 20 GB on the disk. Nothing of this is part of the installer.
- Health, medicines and money stay closed for the agent until you switch them on in a chat, and always for addons by other people.

## 2.3.0 — Quick and kind to your files

### Added
- **Compressor: a whole folder.** Veil makes its videos and pictures smaller, one after another, and looks closely at every result. Then you see how much space you would save. **Replace originals** puts the smaller files in their place, after one more question. The originals wait in the recycle bin of the Gallery for 30 days. **Save copies** keeps both.
- **Compressor: help when something fails.** Every file that failed is listed with the reason and a fix that you can apply with one press, such as converting the sound or leaving the work to the processor. If the first files all fail in the same way, Veil stops early and asks.
- **Gallery: blur everything** with one press of the new button, the key B or the right stick of a gamepad, in the list and in the viewer. You can hide the button in the settings.
- **Gallery: more order.** Sort by length, resolution, date taken or date changed, or shuffle. Quick filters for portrait, landscape, pictures, videos, descriptions and subtitles. Small, medium or large previews.
- **Folders in the settings.** One page shows all folders, where you add, name and arrange them, decide who may use them, and choose a **default folder** in which the tools save.
- **Fetch: pages of videos.** Paste the address of a page instead of a file, many at once, and Fetch finds the file behind it. This works with more media services than before.
- **Fetch: sign in to a site.** If a site only gives its files to members, **Sign in to site** opens a browser of your computer with an empty profile. You sign in there yourself, and Fetch goes on with the whole list. Veil keeps the login encrypted and never sees your password.
- **Calendar: date calculators.** How long until a day, how old somebody is, the days between two dates, and a date later or earlier, also in working days. Pin a day as a countdown, and see it on the homepage.
- **Calendar: Google Calendar,** explained step by step. Veil shows it and keeps it up to date, without your password.
- **Text: Encrypt & Decrypt.** Lock a text with a password or a key. The methods are AES-256-GCM and ChaCha20-Poly1305, and everything happens on your device. **Codes and ciphers** has Base32, Base58, Hex, Morse, Caesar, Vigenère and more, clearly marked as not for secrets, and **Token** looks inside a JWT.
- **Health: tips for you,** if you ask for them. From what you wrote down, Veil works out the usual range for your height, how your weight changes, how much to drink, and how you sleep. You can take a suggestion as your goal and change it. It is general information and no medical advice.
- **Programs on this computer.** Ollama, LM Studio and similar programs on the same computer can describe pictures, if the owner of Veil allows it for this one service. Veil itself can never be reached that way.

### Better
- **Boards** works with more kinds of sites that need a key, a name or a header. **Test source** says plainly what is wrong.
- **Choosing a date that is far away,** such as a birthday: press the month, and choose the year first.
- **Arabic, Hebrew, Persian, Thai and Hindi** are shown correctly in names, cards, notes, links and lists, also next to English words.
- **The sign of Veil in the tab of the browser** has the colours of your theme.

### Fixed
- **Subtitles that Veil writes were early or late** in videos whose sound does not begin together with the picture, or that begin with silence. They fit now. In the player, you can still move them by a tenth of a second.
- **The model “Detailed and frank” of Caption could not be set up.** Its download ended after 4 GB. Large downloads also go on by themselves now when the connection breaks, instead of starting again.
- **Compressing some videos never ended** when their sound became AAC.
- **Slideshow** says for videos that it goes on when the video ends.
- **Import in Finances** stands in line with the other buttons.

### Good to know
- Google can take some hours until a new event is in the address that Veil reads. Changes go from Veil to Google as a file.
- A password that you forget cannot be recovered. Nobody can open an encrypted text without it, not even Veil.

## 2.2.1 — Said and seen

There is no release 2.2.0. A check of its files failed, so everything that was meant for it is in this version.

### Added
- **Subtitles for videos.** Veil listens to a video and writes its subtitles, on your own computer. You find this in Caption, in the details of a video in the Gallery, and in the player under **Subtitles**. Make them for one video, for many at once, or for every video that you open. Correct a line, lock the text, save it as SRT or VTT, or put it next to the video.
- **Translated subtitles.** Each language is a track of its own, and every line keeps its time. A small model for translations is set up with one click.
- **Media Downloader** can write subtitles after a download. That is off at first. Subtitles of the website stay, too.
- **Compressor: check the quality first.** Veil compresses three short parts of a video, or the whole video if you want, and compares every picture with the original. You see a score from 0 to 100, the worst moment, the new size and the speed, and the same picture before and after with a line that you can move. If your settings lose too much or save nothing, Veil suggests better ones. You always decide.
- **Compressor: more formats and settings.** H.264, HEVC, AV1 and VP9, a slider for the quality, the size of the picture, the pictures per second, and the sound: as in the original, new, or none. Pictures can become JPG, WebP or AVIF.
- **Compressor: help from the graphics card** of AMD, NVIDIA, Intel or Apple, much faster. Veil first lets it write a small video and looks at the result, so you only see what really works on your computer. If the card fails later, the processor does the work and Veil tells you.
- **Caption describes much more.** Choose between short, rich and complete descriptions, or write your own question. Two larger models are new. One of them also describes plainly what other models leave out, such as nudity. Nothing of this is set up unless you choose it.
- **Meds:** a photo of the box or the tablet, chosen, pasted or dropped. It is shown large when you tap it.
- **Folio: Search all sites.** One search asks all your extensions, and the answers appear as they arrive. A site that does not answer holds nobody up.
- **Folio: pass a browser check yourself.** Some sites ask for a check before they let anyone in. **Open in verification window** opens a browser that you have, with an empty profile. You pass the check there, the window closes, and Folio goes on. **Clear source cookies** forgets it again. On another device, you can enter the cookies by hand.
- **Settings in clear groups:** Personal, Tools and data, People and safety, and System. Each part says in one line what is there, and the search finds everyday words such as *tray*, *port* or *whisper*. Old links still work.
- **More ways to make Veil yours:** the bar from A to Z, with labels, only icons, or by itself; descriptions of tools on or off; the style of cards; animations; and how the time and the first day of the week are written. All of it belongs to you, counts on all your devices and is part of a backup.
- **Cards:** drop packages from Anki, or tables as CSV and TSV, anywhere on the page. **Find decks** has five small decks that work at once, and links to decks that other people share. Search, sort, filter and pin your decks.
- **Boards:** if a site needs a user ID and an API key, a field for it is where you add or edit the site, and Veil checks the key right away.
- **Fetch:** folder, speed and connections for a whole group of links at once. Files that you have already are left out if you want.
- **Editor, Compressor and Converter:** download the result, save it in a folder, or both. Several files come as one ZIP or one by one.
- **Gallery:** videos show a play sign and how long they are.
- **For addons:** `createSplit`, and `both` for the choice of a folder.

### Better
- **Clearer words everywhere,** in English, Spanish and Portuguese: usual names such as **Import**, **Archive** and **Speed limit** instead of long descriptions.
- **A calmer look:** softer lines in lists, a slight depth for cards, clear signs for empty pages, and buttons that answer when you press them, in all themes.

### Fixed
- **On a phone, a tap always hides the controls of a video again,** and they go away by themselves while it plays.
- **Descriptions of pictures were short and vague.** Veil itself asked for one short sentence. The new questions ask for people, clothes, places, light and words in the picture.
- **Fetch** keeps a pause that you choose in the very first moment of a download.
- **Pressing Escape twice** in a hurry closed a whole book or video instead of only the panel in it.
- **On Windows,** opening a small book or picture for a moment took as much memory as the largest one that Veil allows.

### Good to know
- **Folio does not get around browser checks.** It never solves one, never disguises its connections, and never uses services that do. After your check, it sends the cookie together with the name of the browser in which you passed it, because sites expect both. Some sites refuse programs such as Veil even after a check that you passed. Then read there in your browser.
- **How good are translated subtitles?** We compared four models. The one that Veil offers keeps every line in its place and is good from English into Spanish, Portuguese and Japanese. From Japanese, you can follow the story, but there are real mistakes. The models that describe pictures were too weak for this, so Veil does not use them.
- **How good are the descriptions?** The usual model needs 5 to 11 seconds for a picture and makes some mistakes. The larger ones need 20 to 65 seconds without a graphics card, and see clearly more. Read a text before you publish it.
- A graphics card is fast, but its files are larger for the same quality. For the smallest files, leave the work to the processor.

## 2.1.1 — The whole picture

A small version that repairs what did not work.

### Fixed
- **Pictures and videos fit the screen again.** The viewer showed many of them too large and cut off, above all on phones and in narrow windows. Now you always see the whole picture first.
- **Whisper and llama.cpp work on every Windows computer.** In the installed Veil, Whisper did not find its own parts. Both also need a library of Microsoft that a new computer does not have, which Veil now fetches together with them. If it did not work for you, open **Settings**, **Advanced** and set it up again.
- **Choosing files begins with your downloads,** and no longer in the folder in which Veil is installed. Later, browsers such as Chrome and Edge begin where you chose something the last time.
- **Tasks at a certain time,** such as deleting an old file in Drop, could happen a minute late now and then.

### Added
- **Size on the screen:** a new button in the viewer shows a picture or a video whole, filling the screen, stretched, or in its original size.
- **Playback speed** from 0.25 to 2 times, next to the other controls of a video. With a keyboard, press < or >.
- **For addons:** `openFiles` opens the window for choosing files in the right folder.

## 2.1.0 — In your words

### Added
- **Caption**, a new tool that describes pictures in words. It writes a short description, an alternative text for posts and websites, or words to search for, in English, Portuguese and Spanish. Everything is done on your own computer, with a free
  program and a model that you set up with one click. The installers did not grow for it.
- **Descriptions in the Gallery.** Every picture and video has them in its details. If you want, Veil describes each picture that you open and shows the text below it. That is off at first.
- **Many pictures at once:** describe what you selected, or a whole folder, album or search. This waits while you play or record, and you can stop it at any time.
- **Find pictures by what they show.** The search of the Gallery and of the homepage also looks into descriptions, search words and your own notes.
- **Your words stay.** What you write or lock yourself is never overwritten. Texts belong to the content of a picture, so they are still there after you rename or move the file.
- **Your own model:** a program such as Ollama or LM Studio on another computer, or a cloud with an API key, can describe pictures, too. Connect it under **Settings**, **Services & Cloud**.
- **Lists of sources for Rakuyomi in Folio.** Paste the address of such a list, or several at once. Veil recognises by itself whether a list and its extensions are of the older or the newer kind. As always, Veil brings no list along.

### Good to know
- A model can be wrong, so read a text before you publish it. It takes about ten seconds for a picture on a usual computer, and longer on an old one.
- Extensions of the older kind run in the same closed box as all others, without access to your files or the network. Lists for other programs, with extensions written in Kotlin, Dart or JavaScript, cannot be used.

## 2.0.0 — Polished

No new tools this time. Everything that is there was looked at again, in English, Spanish and Portuguese, on small phones and large screens, with large letters and with a gamepad.

### Fixed in the installed app
- **Previews, and pictures in Notes and Scan, work again.** The installed Veil said "veil-app could not be started", because some of its helpers looked for a folder that an installed copy does not have. PDF, spreadsheets, animated pictures, text
  recognition, speech and backups had the same problem.
- **On Windows, a helper that fails** cannot open a box with technical words any more, for which Veil then waited. Veil says itself what happened.
- **Websites are trusted on every kind of Linux and on macOS.** On Arch and Fedora, for example, Veil did not find the list of trusted authorities and called every certificate wrong, so nothing could be added to Boards, no helper program could be
  set up, and Veil could not find its own updates. **If you use such a system, please download 2.0.0 once from the website.**
- **Connecting a phone** explains the warning of each browser next to the code. Firefox on Android calls it "Secure Connection Failed", which looks like a fault and is none. Firefox gets its own steps to remove the warning for good.
- **The Gallery opens at once.** It shows the files that it knows, and reads only the folders that changed, not all files again on every visit. **Refresh folder** reads the open folder completely when you want it.
- **Small pictures in the Gallery** no longer all wait for one that failed. The ones on the screen come first. The others are made while the computer has nothing else to do, never during a game or a recording. Films whose picture
  could not be made because of the problem above get another chance.
- **Choosing folders and files** works with long lists: a search stays at the top and the buttons at the bottom, and only the list between them moves. More than 500 folders in one place can be reached now.
- **Videos without anything in front of them:** the controls disappear after three seconds while a video plays, also when you have just pressed one of them. **Hide controls** puts them away until you want them again: click or tap the video,
  press H, or press the menu button of a gamepad.
- **Clicks and taps leave no frame** around buttons and links any more. With a keyboard or a gamepad, the frame is as clear as before.
- Every installer is now tried on Linux, Windows and macOS with pictures, certificates and a second device before it is published.

### Better
- **Private notifications:** messages of Meds, Health and Finances outside of Veil only say something calm, such as "Medicine reminder", and not even which tool they come from. That is on from the start. You can change it for each tool with **Hide sensitive
  details** in **Settings, Notifications**. Inside of Veil, you still see everything.
- **Spanish and Portuguese everywhere:** units, doses, amounts, numbers of cards and the names in the statistics are translated now, too. Many sentences sound more natural, and each word is the same in every tool.
- **More room for long names and large letters:** headings, lists, buttons and dialogs keep their shape with the longest words and the largest text on the smallest phone. A switch moves below its text if a long word needs the room.
- **Numbers on the on-screen keyboard:** fields for numbers show large number keys. Amounts such as 1.5 could not be typed there before.
- **The homepage opens faster.** It is ready in about a third of the time of 1.7.0, because answers do not wait any more and nothing is loaded twice.
- **The website** shows Books, Docs, Finances, Health, the statistics and Credits in the demo, in three languages. The download page explains each step and answers the most common questions.
- **Reports about problems** remove more private things before you see them: paths with spaces, all kinds of addresses and long keys, also from what you write yourself.

### Fixed
- **Damaged backups, books, comics and packages** always say what is wrong, instead of "Something went wrong".
- **A habit that you delete** in Health no longer leaves a message about a fault behind.
- **The controls of videos** are never cut off on a small phone with large letters.
- **The player of Tunes** fits on small phones, and the list of folders no longer covers the button below it.
- **New books and songs that arrive together** are listed by name on every computer, not in the order of the disk.
- **An addon that did not ask for files** cannot be given any.

### Good to know
- Data of every version since 0.11.0 can be used. Veil makes a copy before it changes anything.
- For people who write code: large files were split, so that each has one purpose. `ARCHITECTURE.md` is a short overview now, with the details in `docs/architecture`. `docs/MAINTAINERS.md` says how to check, change and release Veil, and `docs/BENCHMARKS.md` how its
  numbers were measured and how to repeat that.

## 1.11.0 — Together

### Added
- **Discover addons:** if you like, Veil shows a list of tools that people made for each other. Search by name or choose a category, see who made something and what it may do, and install or update it with one click. The list is off until you
  switch it on under **Settings, Addons**, and Veil still asks before every installation.
- **Propose your own addon** for this list without a terminal. **Share it** in **Build an addon** checks your package and writes the file, and a check on GitHub answers after a few minutes.
- **Addons can do more:** those by other people can now send notifications and reminders, put dates into your calendar, be found by the search, show numbers in the statistics, and let you share things with the people who use your Veil. Each of these is a permission that you see first.
- **Credits & About** in the settings shows who made Veil, where its source code is, and every library with its licence, with a search.
- **Give what you made to somebody here:** downloads, scans, videos, texts and everything else that a tool makes can go straight to another person who uses your Veil, with **Use in another tool**.
- **Share a medicine or a habit.** A relative can see whether you took everything today, or how many days you managed. Your notes, reasons and all other medicines stay with you.

### Better
- **Health** takes the export of your phone straight from Drop.
- **Text** can hand a saved text to another tool.
- **Tunes** shows new songs on its first page right away, also when they belong to no album.

### Good to know
- Shared copies have a limit of 100 MB. Share larger videos from the Gallery.
- For people who write tools: the SDK is 2.0. Everything that was made for an older one works as before.

## 1.10.0 — Life and learning

### Added
- **Finances** keeps your accounts in any currency, with income, expenses, transfers, tags, receipts and entries that are split into several categories. Bills and subscriptions remind you, budgets warn you, and savings goals and debts show how far you are.
  Charts show where the money goes. Veil never talks to your bank.
- **Health** keeps you company every day: one tap for a glass of water, a check-in of ten seconds for sleep, mood and energy, weight and other measures, and trackers of your own. Trends show the average of seven days, and what you took in Meds beside it.
  Habits count the days you stay away from something or keep something up. Starting again never takes away the days before.
- **Meds** knows medicines that you take once every few days, such as every 10 or 14 days, and tells when the next dose is. Refills have their own list and take two presses. The history shows only what was missed or late if you like, and compares
  times of the day and days of the week. Veil can ask once more when a dose stays open.
- **Kana can always be heard:** without a Japanese voice on the device, Veil now calculates one itself, without the internet. A voice that stays silent is replaced, too.
- **More to learn in Kana:** reviews that bring each character back in time, drills for marks, joined characters, long sounds and short stops, loanwords, sentences with only the characters you know, and typing in Latin letters.
  Words and sentences can go to Cards, and your weakest characters can stay there by themselves.
- **Look closer at each tool:** Settings, Statistics now has a page for every tool, for 7 days, 30 days, a year or all time, with the time before to compare. Tunes shows your genres, Books the pages you read and your goal, Finances your budgets and savings,
  and Health, Meds, Cards, Kana, Gallery, Drop, Fetch, Docs and Notes have their own numbers. Amounts of money stay hidden until you allow them.
- **Better reminders to learn:** Cards and Kana remind you on the days you choose. Cards says how many wait and about how long they take, and stays quiet if there are only a few.
- **Health data from your phone:** Health reads the exports of Apple Health and Health Connect, and tables. It shows what is new before anything is written, and can take everything back. Save all of it as CSV, for Excel, or as an open JSON file.
- **CSV and Excel:** bring entries from your bank or another program. Veil guesses the columns, shows what would happen, leaves out what is there already, and can take everything back. Exports go to CSV and Excel, and texts in them can never run as formulas.
- **Share a budget** with another person who uses your Veil. Both can write down what they spent, and nobody sees the accounts of the other.

### Fixed
- **Pages answer faster:** the end of each answer waited up to 40 milliseconds without a reason, on every device.
- **Cups in Health** have the same height next to each other, also with long names and large letters.

## 1.9.0 — Listen, read and write

### Added
- **Tunes** plays the music in your folders: albums, artists, genres, favorites and playlists, also `.m3u` files of other players. Lyrics move along with the song, an equalizer and a sleep timer are there, and songs can blend into each other.
  Mixes such as **On repeat** and **Forgotten gems** come from what you hear, and nothing of that leaves your computer. **Podcasts** have chapters, speeds and downloads. You add them by their address, Veil suggests none.
- **Books** reads EPUB, FB2, MOBI, AZW3, PDF, CBZ, text and Markdown files. Mark passages in five colours, write notes, make learning cards of them, search, or let your device read aloud. Shelves, series, ratings, your place on every device, and a goal for the year.
  Books that a shop has locked stay locked.
- **Docs** writes documents: headings, colours, lists, tables, pictures, pages as on paper, and older versions that you can go back to. It opens and makes Word (`.docx`), OpenDocument (`.odt`), web page, Markdown and text files, and makes PDFs.
- **Edit PDFs** in Docs: put texts, pictures, signatures, highlights and shapes on the pages, move, size and turn them, fill in forms, and sort, turn, add or delete pages. The PDF that you opened never changes.
- **Media Downloader:** the cover, title, artist and album go into songs, and subtitles and chapters into videos. Choose videos of a playlist or channel and number them, keep your own choices, and send the result to Tunes, the Gallery, the Editor or Drop.
- **Share** playlists, songs, books, shelves and documents with another person who uses your Veil.

### Better
- **Choosing several files:** a tool waits until all of them have arrived, and no longer begins without the last ones.

### Fixed
- A file that you gave the Editor while its page was still loading could disappear. Now it stays.
- Pictures that Veil makes anew no longer keep a hidden remark that some cameras and programs write into JPEG files.
- The page that says that Veil cannot be reached now goes away by itself as soon as Veil is back, also after a restart.

### Good to know
- Letters on a page of a PDF can look a little different while you edit than in the finished file, because your browser and Veil use different fonts.
- A filled box in a PDF covers what is below, but does not remove it from the file.
- Joined cells, colours and alignment have no form in Markdown, so they are left out there.
- For people who write tools: the SDK is 1.7. Files can have the kinds `ebook` and `document`.

## 1.8.0 — In your language

### Added
- **Português and Español:** all of Veil, its tools, its messages and its search speak English, Brazilian Portuguese and Spanish. Veil begins with the language of your browser, and everybody can choose another one under **Settings, General & Appearance**.
  Dates and numbers look as they do at home. [You can help with more languages](docs/TRANSLATING.md) without programming.
- **A friendlier start:** the first page asks for your language, a look, your name and a password, and then shows good first steps: a picture, a phone, an icon on the desktop, or a backup from before.
- **Share single things** with another person who uses your Veil: a note, an event, a file in Drop, a deck of cards, or an album or file of the Gallery. You choose whether they may only look, copy it or change it with you, and can take it back at any time.
- **Your own name, picture and greeting** under **Settings, Users**, which was called Household before.
- **Make your own theme** from one colour in a few clicks, with a sample to try. Whatever you choose stays easy to read. **Fine-tune** has every single colour.
- **Veil as an app:** give it its own window and icon on a phone or computer, and put it on the desktop with one click.
- **Security activity** shows who logged in, and who tried and failed.
- **Diagnostics and bug reports:** if Veil stops by itself, it starts again and tells you calmly what happened. After several times in a row it starts in a **safe mode**. **Create a bug report** collects what helps to repair it, without passwords, names, addresses or
  file names, and you read it before you give it to anybody.
- **Notifications for each kind of news:** choose for every tool whether something pops up, only goes to the list, or stays away. New are reminders to practise Kana and news about finished downloads. While a game runs, you can let only reminders through.
- **Get my favourite tools ready:** if you like, your three most used tools open at once after you log in.

### Better
- **Boards** is the new name of the Booru Explorer, and **Media Downloader** of the Video Downloader. Bookmarks, settings and everything you saved stay.
- **Protection against guessing:** waiting times double with each wrong password, for the person as well as for the address. Nobody can lock you out of your own computer, or of a device that you used before. Passwords that everybody tries first are refused with a reason.
- **Updates** show what is new before you install them, and need one click.
- **Uninstall Veil** is only in **Settings, Advanced**, no longer in the menu of the icon. It offers a backup first and asks once more.
- Every text was read again. Many are shorter and clearer.
- The programs for Windows, macOS and Linux say who made them, in three languages.

### Fixed
- **Compare** in Text always said that two texts are very different and that only the first lines are shown. Now it only says so when it is true.

### Good to know
- The update changes nothing about your data. Your language stays English if your browser speaks English or a language that Veil does not know yet.
- Addons by other people can bring their own translations since this version. Those that do not stay in English.
- A shared thing stays in the data of whoever gave it. A copy that somebody made is theirs, also after you take the original back.
- In safe mode, addons by other people, automatic backups and unfinished tasks wait. Reminders still come.

## 1.7.0 — Quiet and quick

### Added
- **Settings, Statistics:** which tools you open and what you finish with them, how much room your things take, and how it goes with Cards, Kana and Meds. Every graph is also a table. Everybody only sees their own numbers,
  can switch counting off, and can delete what was counted.
- **Settings, Server health** for the owner: memory, processor, disk and tasks right now, which tools are awake, who is connected, and the helper programs. It only measures while the page is open. You can put
  tools to rest at once, or pin those that should stay warm.
- **Settings, Memory and speed** for the owner: when unused tools go to rest, and when Veil steps back because the computer is busy. You can name programs that need the whole computer, such as a game or a recorder.
- **Subtitles next to a video:** the Editor puts what it heard next to the video in your Gallery with one click. It never replaces a file that is there.
- **A photo as the picture of a medicine:** send it from the Gallery, Drop or Notes to Meds.

### Better
- **Tools load when you need them.** Veil starts a third faster and needs about 11 MB less memory after the start. The homepage loads less than a third of the code. The first opening of a tool loads its part.
- **Tools hibernate.** What nobody used for a while closes, and so do the data of people who are not there. Reminders and automatic tasks still come in time. Veil learns how you use a tool, and waits longer if you often come back.
- **Room for games and recordings.** While other programs need the computer, what Veil does by itself waits, such as looking for new files in folders it knows. Tasks that you start run one after the other with fewer processor cores, and messages do not pop up on the screen of the computer. The list of tasks says so, and **Start now** does not wait.
- The search only wakes tools that have something to find.
- The website shows all tools, has a demo of the statistics, and can remember the address of your own Veil in your browser.

### Good to know
- Statistics begin with this version. Only the day, the tool and how often are counted: no names, no words and no times of the day. Nothing leaves your computer.
- Veil recognises a busy computer in different ways: on Linux also by the graphics card where the system tells its load, on Windows also by a program in full screen. For everything else, name the program in the settings.
- Hibernating gives back the memory for what a tool had open. The parts of the program that were loaded once stay until Veil restarts, so the largest gain is in what is never loaded at all.

## 1.6.0 — A Veil for the household

### Added
- **Profiles:** several people can use one Veil, each with an own password and own things: notes, cards, medicines, dates, books, files in Drop, sources, lists, looks, homepage, gamepad and
  notifications. Nobody sees what belongs to somebody else, not even in the search. If you use Veil alone, nothing changes: nobody has to choose a profile until there is a second one.
- **Settings, Household** for the owner of Veil: add people with a QR code or a short code, change a name and colour, give somebody a new password, switch a profile off, or delete it with everything in it.
- **Folders for others:** a new person sees none of your pictures. You open single folders of the Gallery, each one **only to look** or **to look and change**.
- **Household Drop,** if you switch it on: a second Drop that everybody shares, with its own room. Everyone sees who added a file, and only this person and the owner can delete it.
- **Backups per person:** the owner's backup contains the whole household. Everybody else can save and restore their own profile, and nothing more.

### Better
- **Uninstall Veil** also takes the keys of Veil out of the key store of the system when you delete everything, and says that this concerns the whole household.

### Fixed
- A task that was stopped, or that took too long, while Veil was still reading a file said that the file was damaged. Now it says what happened.
- Programs that Veil starts, such as the Video Downloader, sometimes lost the last answer of a server that closed the connection at once. That happened mostly on Windows.

### Good to know
- The update makes everything you have the profile of the owner. Your password stays the same.
- The owner looks after the computer: network, certificate, updates, helper programs, addons by other people, services and backups at a service. Others do not see these settings, and Veil refuses them.
- Whoever can use the computer or its user account can reach all files on it, also those of other profiles. Profiles are walls inside of Veil, not a lock for the disk.
- As soon as there is a second person, the page for logging in shows the names of everybody to devices in your network.
- Passwords are never part of a backup. People who come back on a new computer choose a new one with a code from the owner.
- Files in the household's Drop stay when the person who added them leaves. Like all files in Drop, they are not part of a backup.
- Installing an older Veil by hand is not a way back: it does not know where the settings of the network and your services are now.

## 1.5.0 — Day by day

### Added
- **Meds**, a calm logbook for medicines and supplements. Plan fixed times, every few hours, some days of the week, days with a pause, or only when needed. Tick what you took, say
  that it was later, or leave it out on purpose. See how well you kept your schedule, count what is left, and print a summary for your doctor or save it as a table. Reminders come at the time of a dose,
  with a button that says you took it.
- **Calendar** with a month, a week, a day and a list. Colours, reminders, and events that repeat in every way people use: change one of them, this and all later ones, or all. Move and copy
  events with `.ics` files, follow the address of a calendar, or connect an account with **CalDAV**, for example a Nextcloud, also one at home.
- **Dates of your tools in the calendar**, if you want them: doses and refills from **Meds**, days and tasks in **Notes**, cards that are due, and the next automatic backups. A click opens the place they come from.
- **Guide:** what each of your tools does and how to begin, first steps to tick off, ways through several tools at once, all keys and buttons as you set them on your gamepad, and how Veil keeps your things
  private. Tools by other people are explained there, too.
- The search and the homepage know all three: the next event, the medicines of today, and every step of the Guide.
- The demo on the website has **Meds**, **Calendar** and **Guide**.

### Better
- Notes have a button that writes a day into the text, such as 2026-03-31 or 2026-03-31 14:30. Calendar can show it.
- The homepage has a new group, **Everyday life**.

### Fixed
- With the largest text on a small phone, the list of helper programs in the settings was squeezed next to its buttons.

### For people who write addons
- SDK 1.5 adds `tips`, short texts that the Guide shows next to your addon, the category `life`, and the kind of files `calendar`. Everything from before works the same way.

### Good to know
- Meds repeats what you wrote down. It gives no medical advice and does not check whether medicines go together. What you leave out on purpose neither helps nor hurts your numbers.
- “Every 8 hours” follows the clock on the wall, so it moves by an hour when the clocks change.
- Notifications outside of Veil never name a medicine. The titles of events are only shown there after you switch that on.
- Veil only talks to calendars over an encrypted connection. One at home needs your permission, and a certificate that this computer trusts.
- If an event was changed in Veil and at the server at the same time, both versions stay, next to each other.
- Calendars elsewhere are only updated by themselves if you choose how often.
- Days in notes are found when they are written like 2026-03-31.
- What you tick off in the Guide belongs to the browser that you use.

## 1.4.0 — Find it, see it, hear it

### Added
- **One search for everything**, on the homepage and from any page with **/** or **Ctrl+K** (**⌘K** on a Mac), or with the search button of a gamepad. It finds tools and what is inside
  them, settings, notes, cards, books, files, folders, albums, tags, and the text of scanned pages, and opens exactly what you chose.
- **Notifications, if you want them.** They are off until you switch them on in the settings. A bell in the bar shows what your tools have to say, and the list is the same on all your devices.
  Messages can also come from the computer itself, or from the browser of each device. **Cards** reminds you once a day, only if cards are waiting. **Fetch** tells you when everything is
  loaded. Quiet hours, **Do not disturb** and a switch that hides details keep them calm.
- **Folders in the Gallery:** go through your files folder by folder, with up to four pictures on each folder and a tree at the side of wide windows. Make new folders, choose from a tree when you move or
  copy files, and take a move back with **Undo**.
- **Text recognition in Scan:** turn pages into text that you can search and copy, in 23 languages. Everything is read on your computer. Make a PDF that can be searched, open the text in other
  tools, or turn lists of words into cards.
- **Moving pictures everywhere:** GIF, animated WebP, APNG and AVIF play in Veil's viewer, with Play and Pause, single frames, five speeds and a frame counter. The Gallery marks
  them, finds them under **Moving pictures**, and lets them move while you point at them. **Converter** makes GIF, WebP, APNG, MP4 or WebM from them, and moving pictures from videos.
  **Compressor** makes them smaller, and **Notes** keeps them moving.
- **Moving pictures in the Editor:** cut, sort, double and time single frames, play backwards or forth and back, crop, colour and mark all frames at once, and save any frame as a photo. Make one from
  photos or from a part of a video.
- **More for photos in the Editor:** tint, clarity, structure, vignette, film grain, and single ranges of colours. Compare before and after side by side. **Hide** covers what nobody should see, and the finished file
  never contains it.
- **Details inside of files:** the Editor shows what a picture, video or sound says about itself, such as place, camera and names. Change it, or remove everything, without a loss of quality.
- **Voice memos in Notes:** record on the phone or the computer, listen, and find them on every device. Sound files can be added, too.
- **Speech to text**, on your computer and in 99 languages: turn a voice memo into text, and make subtitles for a video in the **Editor**, which you can correct line by line.

### Better
- **Everything in line:** buttons, fields and signs have the same height and stand on one line, on every page and size of window. The bar of a phone always has places of the same width.
- **Tidier settings:** nine clear parts with a search of their own, which finds every choice also by other words for it.
- A search in a folder of the Gallery also finds what is in the folders inside it. **Show this folder** in the details of a file opens its folder.
- Before Veil downloads a helper program, it says how large it is and which website it comes from. Programs can have parts, such as languages, that you set up and remove one by one.
- **Clean up** in the Editor works for the sound of videos, too: background noise, rumble, hum, even loudness, tone and fades, in the same export.
- With a gamepad, up and down stay in the tools of the Editor instead of jumping into the picture.

### Fixed
- A file that was moved into a new folder exactly while the Gallery looked for files could be missing until the next look.
- When Veil moves files, names that differ only in capital letters no longer meet in one folder, because Windows and macOS cannot hold both.
- In Scan, the names of the pages were squeezed on narrow phones with large text.
- The sound of a mono video became quieter when the Editor joined parts or made them anew.
- The Editor refused phone photos that contain a second picture. GIFs could not be chosen from this device.
- The preview of a moving picture stayed empty if its first frames show nothing.
- **Back** could close a window that asks you to decide something, such as the one for logging in again.

### For people who write addons
- SDK 1.4 adds `shortcuts`, the places of your addon that the search finds, and `short_name` for the bar of a phone. Everything from before works the same way.

### Good to know
- **/** used to go to the search field of the open page. Now it opens the search over everything. Press it once more for the field of the page.
- Messages of a browser only arrive while Veil is open in the background. Phones often stop such pages.
- Reading text needs macOS 15 or newer on a Mac.
- Writing down speech needs macOS 13.3 or newer on a Mac, and on Linux a system from about 2022 on. Long recordings take time, and a larger model makes fewer mistakes but takes longer.
- Phones only allow the microphone if they trust the certificate of Veil. The settings show how that works.
- What the Editor wrote down is kept until Veil ends. Save the text or the subtitles before.
- Moving pictures lose comments and colour profiles when they are saved again. AVIF pictures that move can be played and converted, but not written.

## 1.3.0 — Your own Veil

### Added
- **Your own homepage**, in **Settings** under **Home**: four layouts, your own greeting, an order with pins, a tool to begin with, a quiet
  background, and small summaries such as cards that are due, the chapter where you stopped, or the space on your disk. Corners, spaces and the bar at the side can be chosen for all of Veil.
  It is the same on all your devices.
- **A pointer for gamepads:** the right stick moves it, the left one scrolls, and it clicks and drags like a mouse, everywhere in Veil.
- **Gamepad & Input**, a new part of the settings: every action on the button that you want, speed and rest area of the sticks, the letters of your gamepad, and a
  test that shows everything it sends.
- **Build an addon**, in **Settings**, **Program**, **Advanced**: a map of how an addon works, a plan that shows the question people will read and gives you
  the first files with one click, and all colours, parts and icons to copy. The map is in the [demo](https://lkotlarenko.github.io/Veil/#/settings/studio), too.
- **Addons by other people can do much more**, if you allow it: a database and files of their own, long tasks, FFmpeg, a folder at your cloud service, giving
  files to other tools and taking some, a sign next to their name, summaries on the homepage and buttons of the gamepad.
- Next to each permission, Veil says how much trust it needs. You see it before you install an addon and later in the settings.

### Better
- The demo has the new homepage and its settings.
- Drawings show how Veil works, where its walls are, and how updates, backups and addons work.

### Fixed
- After using a gamepad, the first tap or click at the end of an addon's page could miss.
- A list that changed exactly between pressing and releasing a button swallowed the click.
- Leaving a page while an addon was still opening showed a message that blamed the addon.
- A task of an addon that ran out of time counted as a crash.
- The small signs next to the names of tools were not renewed after a phone or a tab was asleep.
- A backup that somebody changed on purpose could contain an order of the bar that Veil could not read, and then no page opened. Veil now ignores what makes no sense.
- What an addon saved, and what came back from a backup, now only returns to an addon from the same address.

### For people who write addons
- SDK 1.3 adds `db`, `library`, `service`, `ffmpeg`, `badge`, `widget`, `onGamepad`, longer tasks and more. Everything from before works the same way. The
  [guide](docs/ADDON_SDK.md) explains each part, and the example uses most of them.
- `scripts/addon.py new` makes the same first files as Veil itself, with a style, questions for tests and a `README.md`.

### Good to know
- The choices for a gamepad belong to one device, because devices differ. Those for the homepage are the same everywhere.
- A pointer moved by a gamepad works on pages of Veil and of addons, but not in windows of the browser itself, such as the one for choosing a file.

## 1.2.0 — Pictures, downloads and sound

### Added
- **Pictures in Notes:** paste a screenshot, drop a picture or take a photo, in a note or in what you share with all devices. It appears on the others
  at once. Look at it large, copy it, save it, put it on a card, or open it in the Editor and other tools. Those can hand their result back to Notes.
  Veil writes every picture again, so the place, the camera and everything hidden are gone. A backup contains the pictures if you want that.
- **Fetch**, a new tool for downloads: paste any text, and it finds the links, shows names and sizes, and downloads what you choose. Large files come over
  several connections. Downloads can be paused, put in order and limited in speed, and they go on after a restart. Fetch compares checksums, unpacks ZIP
  and TAR files, and never replaces a file. A page with a video can be handed to the Video Downloader.
- **Sound in the Editor:** cut on a picture of the sound, move and join parts from several files, and take out noise, hum, rumble and long
  silences. Make loudness even, change tone, volume and speed, fade in and out, and write title, artist and album. Listen to a few seconds with all changes
  before you export. If you only cut an MP3, M4A or Opus file, nothing is compressed again.
- **Eleven more tools in Text:** patterns with groups and a preview, JSON, YAML, TOML and tables turned into each other, Markdown and HTML, parts of a web
  address, lines and lists, statistics, checksums, schedules, UUIDs, and passwords or passphrases with their strength. **Recipes** do several steps with one press.
  A search finds each tool, and you pin the ones you use. All of it works without the internet, and in the [demo](https://lkotlarenko.github.io/Veil/) too.

### Better
- **A calmer Editor:** pictures, videos and sound share one layout. Four tools at a time, the rest behind a line that opens, and undo, redo, before and
  export always in the same place.
- A finished file can be opened in the next tool right away.
- Files from outside lose hidden signs in their names that can make a program look like a picture. Until now, only Drop did that.
- Making a backup takes less time on a slow disk.

### Fixed
- Bookmarks and the history in Folio, decks and statistics in Cards: a late answer no longer brings back for a moment what was removed or changed.

### For people who write addons
- `accepts` can have a text of its own for each kind of file, and `markdown` can begin with a larger heading. There are six new icons.

### Good to know
- Fetch also loads from public addresses without encryption, because some old servers have no other. It marks them. Compare the checksum of
  such a file if the website shows one.
- If a server says nothing about the version of a file, Fetch can only compare its size before it goes on with an old download.

## 1.1.0 — Paper, notes and a safe place for everything

### Added
- **PDF**: join PDFs and pictures in any order, move, turn and leave out pages, split a PDF into parts, turn its pages into pictures, and
  make it smaller. It also shows what a PDF tells about you, such as names, dates, the place of a photo or older notes, and makes a
  copy without that. Your original files never change.
- **Notes**: a text, a link or some code that you share on one device appears at once on all others, with a button to copy it. Shared texts can
  delete themselves after an hour or a day. Below are notes that stay, with folders, tags, search, and lists to tick off while you read.
  They save themselves, and two devices never overwrite each other. Notes also works in the [demo](https://lkotlarenko.github.io/Veil/).
- **Scan**: photograph a letter, a receipt or a page of a book with your phone. Veil finds the paper, makes it straight, removes the shadows,
  and shows the page on every device at once. Correct the corners later on the computer, choose colour, grey or black and white, put pages in order,
  and make a PDF. Everything happens on your own devices. Scan also works in the [demo](https://lkotlarenko.github.io/Veil/).
- **Your own navigation bar**, in **Settings** under **Appearance**: choose which tools are in it and put them in order, or let the ones that you
  use most come first and pin your favourites. It is the same on all your devices. On a phone, the bar shows as many tools as fit with
  their whole name, and **More** leads to all others. On a large screen, **Home** and **Settings** always stay in place.
- **Services**, a new part of the settings: connect a cloud or a device at home that stores files. S3 storage works, such as Amazon S3, Cloudflare R2,
  Backblaze B2 or MinIO, and so does WebDAV, such as Nextcloud and most network drives. Veil fills in what it knows, tests the connection and says
  in plain words what is wrong. Passwords are stored encrypted, and no page ever shows them again.
- **Drop in the cloud:** choose a service in the settings of Drop, and how much room it may take. A file arrives on your computer first and moves by
  itself. Without a connection it waits. Every device downloads it like before, and other tools can use it.
- **Backup**, a new part of the settings: one file with everything that belongs to Veil. An encrypted backup needs a passphrase and contains your
  passwords and keys too. One without encryption contains none of them. Veil shows what goes in and how large it gets before you start.
- **Automatic backups** to one of your services, every day, every 3 days, every week or every month. They are off until you want them. Veil keeps as many as
  you say, and deletes an old one only after a new one has arrived safely. If the computer was off, the backup is made when it is back.
- **Restore** a backup from a file or a service. Veil checks it first, restarts, and goes back by itself if something does not work. You can also
  go back yourself for 14 days.
- **Controls that belong together:** scrollbars, boxes to tick, sliders, lists, switches and progress bars now have the colours of your theme, also
  a theme of your own. Numbers have large buttons for less and more. On a gamepad, left and right change a list or a number.

### For people who write addons
- Files can be limited by their ending, lists can be put in order by dragging or with buttons, and there is a safe view for Markdown, a way to
  copy and to save texts, and a helper that keeps a page up to date. Addons made for earlier versions work as before.
- A page can hand a file that it made to another addon, read many saved values at once, and ask which functions this Veil has.
- `scripts/addon.py try` opens an addon in a private Veil, and `test` asks its program questions. `check` also mentions what a browser will block.
- Scrollbars and all usual controls match the theme by themselves, also in the frame of an addon by others.

### Fixed
- A picture, video or sound in **Drop** could not be opened any more after another file had arrived.
- A message could lie over the button that a dialog asks for. Messages now appear at the top of a dialog.

## 1.0.0 — Ready for everybody

The first complete version of Veil: twelve tools for pictures, videos, comics, files, words, numbers and learning, on your own
computer and on every device at home. This version adds nothing new. It went through one long check instead.

### Checked
- **Security:** the login, the connection, files, downloads, packages, extensions, addons by others and updates were attacked again.
  About 350 protections were taken out one at a time, to see that a test or a second protection notices.
- **Damaged requests:** Veil got about 200,000 requests full of nonsense. The few that ended in an unexplained error are corrected.
- **Every page:** about 14,000 random taps, keys and words on a phone, a small window, a large screen and with zoom, in light, dark and
  high-contrast themes.
- **Updates:** data of version 0.11.0 went through 0.16.0, 0.20.0, 0.21.0 and 0.24.0 up to this version, and nothing was lost.
- **Speed:** a Gallery with 50,000 files opens in half a second, and Veil uses no processor time while nobody uses it.

### Fixed
- **Math** ignored the sign of a number system in the middle of a number, so `10x5` counted as `15`. Now it says what is wrong.
- **Editor:** after a short break in the connection, a video counted as one that the browser cannot play. Now it is loaded again.
- **Gallery:** while files are selected, a press on a file whose picture was still loading got lost. Now it counts.

### New around Veil
- A new [front page](README.md) with pictures of the tools, a page for [getting help](docs/SUPPORT.md), and
  [discussions](https://github.com/lkotlarenko/Veil/discussions) for questions, ideas and addons that you made.

### Good to know
- Veil has no paid signature from Microsoft or Apple yet, so your system asks once before it opens the installer.
- The [security page](SECURITY.md) also says what Veil does not protect against.

## 0.24.0 — Easy on the eyes

Every screen was looked at again, on phones, small windows and large displays. Veil can be made easier to see and use, and
everybody can try it in the browser before installing it.

### Added
- **Easier to see and use**, in **Settings** under **Appearance**, for each device: four sizes of text and buttons, high contrast for every
  theme, less motion, and a wide frame around what is selected. At first, Veil follows the settings of the device.
- **A demo on the web:** [the real pages of Veil](https://lkotlarenko.github.io/Veil/) with Text, Cards, Kana, Math and the themes, and a page with the
  right download for your computer. Nothing you type there leaves your browser.
- **Guides:** [how to use every tool](docs/USER_GUIDE.md), and [how to help with testing](docs/TESTER_GUIDE.md).

### Changed
- All pages of the tools have the same width, headings and spaces. Short learning cards are shown larger, and the question stays where it is when the
  answer appears.
- With large text or a very small phone, the menu shows fewer tools instead of breaking their names. The homepage always has all of them.
- Screen readers hear every message, and find a main heading on every page.

### Fixed
- An address that does not exist showed an empty page. Now it says so and leads back.
- A fault inside a page could show its technical text. Now it says in plain words what to do.
- The styles of the Gallery changed the pages of other tools after it was opened once.
- On phones, the video editor was a little wider than the screen.
- With large text, Text, Math, Kana and Cards squeezed their parts next to each other. Now they go below each other in time.
- On systems with wide letters, the menu broke the names of some tools in the middle. It is a little wider now.
- The page of an addon by others was white for a moment in dark themes.
- On Windows, the locked-in program of an extension or addon rarely ended right after its start. Veil now starts it a second time.
- Damaged requests, such as numbers that are far too large or half of an emoji, ended in an unexplained error.

## 0.23.0 — Addons by others

Veil can be extended now. With your permission, it installs addons by other people, and keeps them locked in. Nothing
changes until you allow that, and Veil comes with no addresses.

### Added
- **Addons by other people**, in **Settings** under **Addons**, or with **Manage addons** on the homepage. The switch is off at first.
  - Paste the address of a repository on GitHub, see what it offers, and install or update with one click. Or install from a file.
  - Before anything is installed, Veil shows the author, the version, the licence, the exact address and everything that the
    addon wants to do. An update shows what it wants in addition.
  - Look for updates, try an addon again, see its details, or uninstall it and choose whether to keep its data.
- **Locked in.** The page of such an addon lives in a frame that cannot reach Veil, your files or the internet. A program that it
  brings runs in Deno without any permission. Both can only ask Veil for what you confirmed.
- **A broken addon never stops Veil.** One that cannot be loaded, does not open or keeps crashing is switched off, with a note.
- **For authors:** a [guide](docs/ADDON_SDK.md), an example, and a script that starts, checks and packs an addon.

### Changed
- Every addon of Veil describes itself in the same file, `veil-addon.json`, that addons by others use.
- The settings mark the addons of Veil as **Built-in**.
- Buttons that appear several times, such as **Details**, tell screen readers which addon they belong to.

## 0.22.0 — Kana and Math

Two new tools: one teaches the Japanese scripts, and one calculates what comes up in everyday life. Both work without the
internet.

### Added
- **Kana** teaches hiragana and katakana, row by row or as you choose.
  - Tables of all characters, also side by side, with colours for what you know already.
  - The strokes of each one, step by step, and a field to draw them in with a finger, a pen or the mouse. Veil says what to do
    differently. If you cannot draw, you choose the strokes in their order.
  - Questions in both directions, listening, matching the two scripts, writing, and the characters that look alike.
  - Memory aids for each character, and 300 words that open as soon as you can read them.
  - **Practise in Cards** makes a deck of the characters you want, or of your weakest. Doing it again updates the same cards.
- **Math** has 17 tools that show each step.
  - The rule of three, direct and inverse, and the compound one with as many quantities as you need.
  - A calculator for whole expressions with exact fractions, names for results and a history on all your devices.
  - Percentages, units, equations up to x², systems of equations, prime factors, fractions, statistics, combinations,
    binary and hexadecimal numbers.
  - Aspect ratio, file size and bitrate, compound interest, loans, splitting a bill, and dates.
  - Pin what you use, hide what you do not, and change the order.
- For people who write addons: an addon can give cards to Cards through the core, without knowing it.

### Changed
- The group on the homepage is now called **Words, numbers and learning**.

## 0.21.0 — Your Veil, your way

Veil gets a new Gallery, themes, subtitles and settings that are easier to find. Nothing changes by itself: after the
update everything looks and works as before.

Version 0.20.0 was built but never published, because its archive with the source code was incomplete. So Folio
arrives with this version too.

### Added
- **Folio**, a new tool for comics, manga and books. Read CBZ, ZIP and PDF files and folders with pictures, from right to
  left, from left to right or as one long strip. Your place is the same on every device. Catalogues in the OPDS format and
  extensions made for Aidoku are up to you: Veil brings none, and extensions run locked in. Chapters can be downloaded
  for reading without the internet. [All about Folio](CHANGELOG.md) is in the notes of 0.20.0.
- **Gallery: find and collect.** Albums across all folders, tags and up to five stars. Filters for tags, stars, date,
  folder, shape and size. All of this is kept in Veil, and your files do not change for it.
- **Gallery: tidy up.** Rename, move, copy and delete, for one file or up to 1000 at once. Veil never replaces a
  file, and a deleted one can come back for 30 days.
- **Gallery: from the web.** Paste the address of a picture or video. Veil saves it into your folder, or keeps only the
  link and opens it for you, so the site never sees your device.
- **Gallery: details** of each file, such as its size in pixels, format, camera and length. Videos show a small picture if
  FFmpeg is set up.
- **Subtitles** in the Gallery, in Drop and in the preview of the Editor. Veil finds files next to a video, or you open one.
  SRT, VTT, SSA and ASS, with size, colour, background, place and timing.
- **Ten themes**, light and dark, and a studio for your own. Choose four colours, how round things are and how much
  fits on the screen. Veil corrects colours that would be hard to read. Themes can be saved as a file.
- **Switch addons off** that you do not need. They are gone from every page and do no work. Their data stays.
- **Choose the port**, and hide the icon next to the clock. Open pages follow to the new port by themselves.
- A folder can also be chosen by typing or pasting its address.
- Drop shows pictures and plays videos and sound.

### Changed
- The settings have four parts: Program, Addons, Appearance and Security.
- The text about your files is more exact: the Gallery can now change them, but only when you ask it to.

### Fixed
- In a low window, the settings could not be reached in the menu at the side. Now the tools scroll and the settings
  always stay visible.
- The archive with the source code has all files that its tests need.
- On a slow computer, the details of an open picture could belong to an entry that was replaced meanwhile. Renaming it
  then showed the old name.
- A hostile page could keep the Booru Explorer busy for minutes while it checked a new source.

## 0.20.0 — Folio

This version was never published. Everything here arrived with 0.21.0.

Read comics, manga and books in Veil, on the phone in bed or on the TV with a gamepad. Your place is the same on
every device. Everything works with your own files. Online catalogues and extensions are up to you.

### Added
- **A library** of the CBZ, ZIP and PDF files and the folders with pictures that you choose. Veil reads their titles,
  people and covers, and never changes them.
- **A reader** from right to left, from left to right, two pages at once, or as one long strip. Fit to width or
  height, or zoom freely. Four backgrounds, bookmarks with notes, and the next chapter without a pause.
- **Keep track**: shelves of your own, a state for each work, unread chapters, **Continue reading** and a history.
- **Catalogues** in the OPDS format, versions 1.2 and 2.0, such as those of free libraries. They can have a login.
- **Extensions made for Aidoku**, from repositories or files that you add. They are off until you switch them on, and
  Veil brings none. They run locked in, without your files and without a connection of their own.
- **Downloads** of chapters for reading without the internet, with progress and a real stop. You choose how much room
  they may take. Chapters can be saved as CBZ files, put into Drop, or saved as pictures into a folder of the Gallery.
- **Check for new chapters** when you click. Veil never looks by itself.
- **Backups** of the library as one file. Veil also reads backups from Aidoku.
- Folio works with touch, mouse and keyboard, or a gamepad alone.

### Changed
- The installers contain one more library, PDFium, which draws the pages of PDF files.

### Fixed
- A hostile page could keep the Booru Explorer busy for minutes while it checked a new source. It now reads any page
  in one pass.
- If the computer was shut down in the first moments after an update on Linux or macOS, the new version could be left
  running alone. It now ends too, and the next start tries it again.

## 0.19.0 — Cards

Learn words, facts and pictures with cards. Veil shows each card again right before you would forget it.
Your decks are on your own computer, and every device that is logged in sees the same state at once.

### Added
- **Cards** with four kinds of cards: a question and its answer, both directions, gaps in a text, and
  answers that you type. Veil then shows letter by letter what was wrong.
- **FSRS**, a modern way to plan reviews. It needs fewer of them than older methods to remember the same.
  Each button shows when the card would come back.
- **Decks inside decks** with their own options: new cards and reviews a day, steps, longest pause, and what
  happens with cards that you forget again and again.
- **Pictures and sound** from your device, the Gallery or Drop, and simple formatting with a preview.
- **Packages from Anki**, old and new, with everything you learned so far. Veil also makes packages that Anki
  can open.
- **Finding and changing many cards**: search, filter by deck, tag and state, then move, tag, flag, pause or
  delete them together. The last 200 answers can be taken back.
- **Statistics**: a calendar of the last year, days in a row, how much you remembered, and what comes back in the
  next 30 days. Everything can also be read as a table.
- **Made for the sofa**: learning, typing answers and writing cards works with a gamepad alone.

### Changed
- The first button of a page now gets the focus even if another one is hidden, for gamepads and keyboards.

### Fixed
- After a quick click while a tool was still opening, Veil sometimes showed the wrong part of it.

## 0.18.0 — Videos and text

The Editor now edits videos, too. And a new tool finds what is hidden in a text, cleans it up and does
the small jobs for which you otherwise look for a website.

### Added
- **Videos in the Editor**: cut the beginning and the end, cut out the middle, split a video into parts,
  and join several in your order, also from different phones and cameras.
- **Shape, speed and sound**: crop to a free or fixed shape, turn and mirror, play from a quarter of the
  speed up to four times as fast, and make the sound louder, quieter or silent.
- **Without any loss if possible.** If you only cut or join, Veil copies the picture as it is. It
  tells you before the export which way it goes and about how large the file will be.
- **Only the sound, or a single picture**: save the sound as MP3, M4A, Opus or WAV, and any moment of a
  video as PNG or JPG.
- **Text**: paste a text and see every hidden character with its code, such as those that AI chats
  and websites leave behind. One click removes them. Emoji, accents and line breaks stay.
- **More tools for text**: tidy up spaces and lines, sort, change capital letters, make names for files,
  find and replace, compare two texts, and read or write Base64, web addresses, HTML and JSON.
  Your text stays in your browser, unless you save it.
- **Text files between devices**: open a text from Drop, and save it there.

### Changed
- The Image Editor is now called **Editor**. Your presets are still there.
- The homepage shows the tools in groups with one more: **Words and learning**.

### Fixed
- With a fast connection, Drop sometimes showed too little progress for a large file.

## 0.17.0 — Drop

Put a file in on one device and get it on any other. No cable, no cloud and no account: files go
straight to your own computer.

### Added
- **Drop**: choose files or drag them onto the page. They appear at once on every device that is
  logged in, ready to download. Every kind of file is welcome.
- **Large files** go in small parts. If the Wi-Fi breaks off, sending continues where it stopped. You
  see the speed and the time left, and can stop at any moment.
- **Your disk stays safe.** You choose how much Drop may hold, 2 GB to begin with. Veil always leaves
  at least 1 GB of the disk free, and a bar shows how full Drop is.
- **Cleaning up**: delete single files or all of them, or let Veil do it after 24 hours or 7 days.
- **Go on with a file:** save pictures, videos and sound from Drop into a folder of your Gallery, or
  open them in the Compressor, Converter or Image Editor. The other tools can also choose from Drop.

## 0.16.0 — Veil as an app

Veil is now a normal program: download, install, done. It updates itself when you want, goes back
by itself if a new version does not work, and can be removed completely.

### Added
- **Installers** for Windows, macOS and Linux with everything Veil needs. Nobody needs Python or a
  terminal any more. On Windows, no administrator is needed.
- **An icon next to the clock** opens Veil, shows whether it runs and who can reach it, and starts,
  stops or restarts it. It also connects a phone, looks for updates and removes Veil.
- **Updates** with one click under **Settings**. Veil looks for new versions when you ask, or
  once a day if you switch that on. Every update carries a digital signature, which Veil checks first.
- **A way back:** Veil copies its data before an update. If the new version does not start or does
  not answer, the old version and the data return, and Veil tells you what happened.
- **Newer yt-dlp without a new Veil:** under **Helper programs**, Veil can look for a version that
  passed all of its tests. The one before stays, and one click brings it back.
- **Remove Veil** in the settings, the icon or your system. It asks whether to keep your settings
  and saved items. Your pictures and videos are never touched.

### Changed
- Starting Veil a second time opens the one that already runs.
- If another program uses the port of Veil, it takes the next free one and says so.
- Running in the background can be switched on from the icon, too.

### Fixed
- A new tag to avoid in the Booru Explorer was sometimes ignored until the next search.
- If a file was chosen right after opening the Converter, the formats sometimes did not appear.
- In the Image Editor, the frame for cropping sometimes jumped back while it was being moved.
- On Windows, Veil waits a moment if another program, such as a virus scanner, has one of its files open.

## 0.15.0 — Image Editor

Edit one picture or up to 100 at once. Your originals always stay as they are, and the preview
shows what the finished file will look like.

### Added
- **Image Editor**: crop to a free or fixed shape, straighten, turn and mirror, change brightness,
  contrast, highlights, shadows, warmth and colours, sharpen, and set a largest size.
- **Presets**: seven looks to start with, and your own, which you can name, rename and delete.
- **Watermark** with a text or a picture of your own, with position, size and opacity.
- **Many pictures at once**: a change counts for all of them or only for the one you see. Copy
  the edits of one picture to another. **Before** shows the original, and every step can be undone.
- **Remove location & camera info** is on by default, so that shared pictures do not tell where
  they were taken.
- The export runs in the background as JPG, PNG, WebP or AVIF, into a folder of your Gallery or
  as a download. It never replaces a file.
- **Select** in the Gallery: choose several files and use them in another tool.
- Everything works with touch, mouse, keyboard and gamepad. The shoulder buttons go to the next
  tool or picture, and the triggers move a slider in fine steps or zoom.

### Changed
- Stopping a task of the Compressor or Converter now also stops a large picture in the middle.

### Fixed
- If nothing had the focus, a press of a gamepad button closed the open window.
- New results in the Gallery and in the window for choosing files took the focus away.

## 0.14.0 — Video Downloader, Compressor and Converter

Veil grows from two tools to five. They share one look, one list of tasks and your Gallery. The
free programs they need are set up with one click.

### Added
- **Video Downloader** saves videos or only their sound from web pages: paste the address, choose
  the size, and find the file in your Gallery. It is off until you switch it on, never gets
  around copy protection and uses none of your accounts. It works in a locked-down process that
  can reach neither your home network nor your files.
- **Compressor** makes videos, pictures and sound smaller: for sharing, balanced, in high
  quality, or down to a certain size. It estimates the size first. If a file would not get
  smaller, Veil says so and leaves it as it is.
- **Converter** changes the format of videos (MP4, WebM, MKV), sound (MP3, M4A, FLAC, WAV,
  Opus) and pictures (JPG, PNG, WebP, AVIF, and HEIC as a source), and explains each format.
- Both take up to 100 files at once, from the Gallery or from your device. Results go into a
  folder of your Gallery, where they appear at once, or become a download. Your files are
  never changed or replaced. You can remove details such as the place from the results.
- **Use in another tool** in the Gallery hands a file to these tools.
- **Helper programs** in the settings: Veil finds FFmpeg on your computer, or sets up FFmpeg,
  yt-dlp and Deno with one click. It checks each download against a fixed checksum, shows
  version and licence, and can remove the programs again.
- The homepage shows addons in groups as soon as there is more than one kind.
- The Gallery can show sound files, if you choose **Sound** under **Sort and filter**.

### Changed
- On phones, the bar shows two addons, and the homepage shows all of them.
- For developers: an addon states its group, the files it accepts and the programs it needs.
  Pages for tools, file choice, uploads, presets and progress are shared parts.

### Fixed
- Names in the navigation and on the on-screen keyboard fit with every system font.
- A dialog that was opened while a page still loaded lost the focus again.
- If Veil was busy, a waiting search for new files could keep the Gallery from starting another one.

## 0.13.0 — Gallery and Booru Explorer

The Gallery stays fast with tens of thousands of files, and the Booru Explorer can save posts
into it. Everything is taken over from 0.12.0 at the first start.

### Added
- The Gallery shows several folders. You choose them by clicking, also from a phone.
- Small previews, so that large photos appear quickly. They are made in separate processes
  that a broken file cannot use to harm Veil, and use up to 1 GB of the cache.
- Sorting by date, name or size, shuffling, and showing only pictures or only videos.
- Photos of iPhones (HEIC) are shown in every browser. Downloads are the original files.
- Videos that a browser cannot play are explained.
- The Booru Explorer can hide explicit posts or show only safe ones, for all sources and
  devices. Posts without a rating are hidden then, too.
- **Save to a Gallery folder** puts one post, or all saved posts, into a folder of your
  Gallery. Veil makes a folder for each source there, checks every file before it appears
  and never replaces a file that exists.

### Changed
- Veil remembers which files exist. A library with 50,000 files opens at once, and Veil looks
  for new files when you open the Gallery.
- Your folder and saved files are taken over from 0.12.0.
- The page never receives real paths of your folders, only their names.
- Veil starts with one file on every system, `scripts/start.py`. If Veil starts by itself in
  the background, that is updated the next time you start it.
- In the viewer on phones, all buttons fit into one row and messages no longer cover them.
- For developers: `python scripts/check.py` runs all checks, and every version becomes a
  GitHub release with these notes, checksums and proof of where it was built.

### Fixed
- If your tags to avoid hid the whole first page of a search, Veil said that there were no
  posts. Now it looks further, and tells you when your filters hide everything.
- **Download all** and **Download** missed files whose preview has another ending, such as
  a PNG or a video behind a JPEG preview.
- A task that ended very quickly could be shown as running until the page was loaded again.
- A page that finished loading took the focus from somebody who was already typing.
- While another source was opening, tags to avoid of the source before could be saved to it.
- Buttons in short messages did nothing while a dialog or the viewer was open.

### Removed
- `run.bat`, `run.sh`, the setup, debug and doctor scripts, `app.py` and `bootstrap.py`.

## 0.12.0 — New interface

The page was written again from the ground up. Everything is an addon with its own page,
and nobody needs a terminal any more, not even for a forgotten password.

### Added
- A homepage with all addons, and a navigation that fits computers, tablets and phones.
- **Connect a phone:** one switch, a QR code or a six-digit code, and one tap. Veil then
  shows the few steps that remove the browser warning on that kind of device.
- Veil can be used with a gamepad alone. The page shows what each button does.
- An on-screen keyboard with accents, for gamepads and touch screens.
- **Run Veil automatically in the background**, off by default, for Linux, macOS and
  Windows. **Quit Veil** ends it.
- Change your password in the settings, or reset a forgotten one on the computer where
  Veil runs. Both log out all other devices.
- Results are shown as a grid. Light and dark colours. A form for an own certificate.
- For developers: types for the page, and tests in a real browser.

### Changed
- "Sources" is now the **Booru Explorer**, and "tools" are now addons.
- Saved items, pinned searches and avoided tags are kept by Veil, so all your devices share
  them. Lists from the browser you use are taken over when you first open an addon.
- Everything that needed holding or a right click has a button.

### Fixed
- While a VPN was running, Veil showed an address that phones could not reach.

### Removed
- The old page and its addresses below `/api`.
- Recent searches, and exporting saved items as text. Use **Download all** for the files.
- Copies of saved pictures in the browser. Saved posts are loaded from their source.

## 0.11.0 — New core

Veil no longer needs a terminal for setup, settings or network access, and traffic to
other devices is encrypted. **Copy your old `sources.json` into the new folder before the
first start.** Everything in it is taken over once.

### Security
- Other devices always use HTTPS, with a certificate Veil makes and renews itself.
- API keys and private keys are encrypted. The key is kept by Windows, the macOS Keychain
  or the Linux Secret Service, or in a file only you can read.
- Passwords and API keys are removed from `sources.json` and its backups after the import.
- Packages are fixed by version and hash.

### Added
- The first start opens the setup page by itself. There is no code to type.
- **Settings** on the start page: folder, name, API keys, network access and certificate.
- Downloads continue after a restart of Veil.
- If the usual port is taken, Veil uses the next free one. Starting Veil twice opens the
  one that is already running.
- The launchers download the packages Veil needs into its own folder.
- For developers: a contract for tools, a job engine, live events and a database with
  numbered updates and backups. See [ARCHITECTURE.md](ARCHITECTURE.md).

### Changed
- Settings and sources are kept in a database in your user folder. `sources.json` is only
  read once.
- Downloads belong to Veil instead of one browser, so all your logged-in devices share them.
- Long lists are sent once instead of again with every update.
- Starting takes about 0.25 seconds longer and Veil uses about 17 MB more memory. Idle,
  it now does nothing at all.

### Removed
- `sources.example.json`.

## 0.10.0 — Secure base

This release makes it possible to use Veil from other devices in a trusted network.
Traffic is still not encrypted. Read [SECURITY.md](SECURITY.md) before using `--lan`.

### Security
- One owner password protects all of Veil. A one-time code from the terminal is needed
  to choose it. Your old Local password is taken over and its plain text deleted.
- Devices can be listed and logged out, one by one or all together.
- Password guessing is slowed down per address and in total.
- Only this computer can connect unless you start Veil with `--lan`, which needs an
  owner password.
- Hostile websites can no longer reach Veil, including through DNS rebinding.
- Sources can no longer lead Veil to private network addresses, not even with
  redirects, changing DNS answers or special address formats.
- Answers from sources are limited in size after unpacking, and in time.
- Remote media goes through Veil. Unexpected file types and SVG are refused.
- Pages have a strict Content Security Policy.
- Settings, backups and temporary files are created readable only by you.
- Passwords, keys and tokens are removed from logs and error messages.

### Added
- ZIP downloads can be cancelled and name the files that failed.
- Veil checks the free disk space before and during downloads.
- `--lan`, `--allow-host`, `--set-password`, `--no-open` and `--version`.

### Changed
- `local_password` in `sources.json` is no longer used.
- Only the five newest backups of `sources.json` are kept.
- A finished ZIP can be downloaded again until it expires.

### Fixed
- Failed ZIP downloads no longer block later ones.
- More than one source can be removed without reloading the page.
- A source can be removed after viewing it.
- Pictures over 128 KB no longer stop a new source from being accepted.
- After a restart or an ended session, log in and continue without reloading.
- **Try again** appears if Veil cannot be reached at the start.
- Opening a source in a new tab no longer reports that the browser blocked it.

### Removed
- `--cors-origin` and `static/config.js`, for pages hosted on another server.

## 0.9.25 — Foundation

**Network use stays unsafe until 0.10.0. See [SECURITY.md](SECURITY.md).**

### Changed
- Veil is now licensed under AGPL-3.0-or-later.
- Veil ships without online sources and starts with none. `sources.json` is created
  on first start and is no longer part of the project or its releases.
- Post APIs are selected with the `api` field instead of being tied to certain sites.
- The Windows launcher stays on this computer, no longer turns on debug output, and
  respects `--host` and `--port`.
- Blur mode is remembered for each source.
- Icons now come from Lucide, and the favicon is new.
- `--open` opens Veil in the browser.

### Fixed
- Releases can no longer contain passwords, API keys, settings backups or Git data.
- Sources added while Veil runs can be used in ZIP downloads.
- Setup checks no longer fail because of missing files.
- The temporary folder is correct on Windows and macOS.

### For developers
- Strict typing, linting, focused tests, CI on three systems and a workflow guard.

## 0.9.24 — Maintainer documentation hand-off (documentation-only refresh)

- Added a maintainer guide describing project goals, feature inventory, module ownership, runtime state, source mutation, Local mode, browser persistence, test strategy, limitations, and safe AI-agent workflow.
- Added a configuration reference for `sources.json`, runtime flags, secrets, and implementation bounds.
- Expanded source-management API documentation, including the current non-cancellable source-add job behavior.
- Added maintainer/configuration references to the documentation index and required-file checks.


## 0.9.24 — Mobile viewer refinements

- Refined the touch viewer into an edge-to-edge media-first presentation for short landscape and portrait devices.
- Landscape touch chrome now uses a single compact row so the search surface and viewer controls do not consume most of the video canvas.
- Landscape video enters a compact cinema presentation when controls auto-hide, with a dedicated fullscreen route for true browser fullscreen when supported.
- Fullscreen requests now try the viewer and document-root standards paths before WebKit-native video fullscreen, with an immersive fallback when the browser denies fullscreen.
- Media taps always perform the expected play/pause action while briefly revealing controls.
- Orientation and viewport changes briefly reveal controls and refit the media canvas without changing desktop behavior.
- Restored and isolated the desktop UI visibility lifecycle after the mobile rework.

## 0.9.23 — Mobile viewer rebuild

- Rebuilt the touch viewer around a full-viewport media canvas instead of reserving layout space for desktop chrome.
- Mobile video/image elements own the full touch canvas; aspect ratio is preserved by `object-fit: contain`.
- Added a compact mobile toolbar, dedicated video HUD, safe-area-aware bottom actions, and mobile sheet behavior.
- Added browser/PWA fullscreen metadata and synchronized native fullscreen events.

## 0.9.22

Source management hardening: client-side booru URL validation, asynchronous add jobs with per-source progress, and touch-safe long-press source removal. The Add Booru workflow never blocks the HTTP request thread while remote validation runs.

## 0.9.18 — Source selector polish and reliable source removal

- Reworked the landing-page source selector to use a constrained, scrollable source viewport so the footer never overlaps source cards.
- Fixed source-name/meta layout so metadata stays on its own line.
- Kept Add Booru as the first source-style card.
- Source pins now use verified browser `localStorage` persistence and give a visible error if storage is unavailable.
- Added clearer pinned-source treatment and an explicit `☆ pin · hold to remove` hint.
- Reworked mobile/landscape landing layouts independently from desktop.
- Hardened touch long-press handling by relying on pointer capture + pointer cancellation instead of `pointerleave`.
- The 5-second destructive hold now shows a live countdown and prevents accidental cancellation from ordinary pointer movement.


## 0.9.17

### Source selector polish
- Moved **Add Booru** into the source list as the first, source-shaped action so the landing page uses space more efficiently.
- Added browser-local source pinning/favorites with a star control on each remote source.
- Pinned remote sources are ordered at the top of the list, directly below Add Booru and before Local Files.
- Source pin state is persisted in `localStorage` and automatically pruned when a source is removed.
- Kept source removal as a separate long-press/context action; the star control never triggers source selection or removal.
- Reworked the landing-page source layout to use a bounded internal scroll area and orientation-aware mobile layouts, preventing tall source lists from overflowing the landing card.
- Preserved desktop source selection/open-in-new-tab behavior and all viewer/source runtime behavior.


## 0.9.17

- Added built-in booru source discovery, validation, atomic persistence, in-process registry reload, and source removal with a five-second hold confirmation.
- Removed the need for a separate URL-list workflow; `sources.json` remains the canonical configuration file.


All notable changes to Veil Media are recorded here. Entries describe user-visible behavior and important operational changes rather than internal commit history.

## 0.9.15

### Mobile viewer refresh

- Reworked the touch layout around safe-area-aware, stable control regions.
- Increased mobile hit targets and removed cramped desktop control assumptions from the touch layout.
- Added a dedicated mobile video control rail with play/pause, mute, loop, seek, and time controls.
- Added a large paused-video play affordance.
- Tapping an active mobile video now toggles playback instead of only toggling viewer chrome.
- Kept the video control rail and bottom viewer actions in separate vertical regions to prevent overlap.
- Improved mobile search/action layout and touch-friendly dialogs.

### Documentation reset

- Rewrote the project documentation around the current architecture and feature set.
- Removed obsolete historical implementation notes from operational documentation.
- Removed legacy product branding from documentation.
- Added clearer quickstart, API, Local mode, source configuration, hosting, security, development, and maintenance guidance.

## 0.9.12

- Local indexing became demand-driven instead of maintaining a permanent indexing loop.
- Local state now distinguishes active indexing from the existence of additional files.
- Local media loading uses bounded lifecycle handling and no longer performs the previous duplicate video probe path.

## 0.9.11

- Hardened Local media lifecycle handling and incremental indexing.

## Earlier releases

Earlier releases established the current source adapter, Local mode, saved-media storage, batch downloads, Windows launchers, client-side media caching, pagination safeguards, and security boundaries. Their detailed historical implementation notes are intentionally not reproduced in the current operational documentation.
