# Measurements

*This describes Veil 2.6.0.* What Veil needs, under which conditions, and how to measure it yourself. Numbers without conditions say nothing, so no other
document claims any without pointing here.

## Measure it yourself

On Linux, in the folder of the source code, with the packages of `requirements-dev.txt` and `requirements-ui.txt`:

```bash
python -m tests.benchmark --page --gallery 50000
```

It works in a temporary folder and prints the conditions together with the numbers. `--program /usr/lib/veil/veil` measures an installed Veil instead, `--starts` and `--idle` choose how often and how long.
Close other programs first.

## 2.6.0

| Condition | |
|---|---|
| Veil | 2.6.0, source code |
| System | Linux 6.18, x86_64 |
| Processor | AMD Ryzen 5 4600G with Radeon Graphics, 12 threads |
| Memory of the computer | 16 GB |
| Python | 3.14.10 |
| Addons switched on | 27 of 27 |
| Profiles | 1, without files |
| Icon next to the clock, start with the computer | neither, only the server |

| Measured | |
|---|---|
| Start until the first answer, median of 21 | 268 ms |
| Memory (RSS) 20 seconds after the start | 50.3 MB, of that 34.1 MB only for Veil |
| Idle for 60 seconds, no page open | 0 ms of processor time, 0 wake-ups |
| JavaScript of the homepage | 35 files, 238 KB |
| Styles of the homepage | 6 files, 88 KB |
| Homepage ready in the browser | 95 ms |
| Memory after 10 tools were open | 71.9 MB, of that 53.6 MB only for Veil |
| Idle for 60 seconds after use | 0 ms of processor time, 0 wake-ups |
| Gallery: first look at 50,000 files | 1677 ms, see below |
| Gallery: complete look again | 727 ms |
| Gallery: look when it opens, nothing changed | 175 ms |
| Gallery: list of all files | 49 ms |
| Gallery: search for a name | 23 ms |

The first look at 50,000 files and the homepage depend mostly on what else the computer has to do, so they say little about the version. 2.5.0 needed 5.0 and 8.0 seconds for the files in two runs, and 69 and 185 ms for the homepage.
Everything else differs from 2.5.0 by less than two runs of the same version do, apart from the homepage, which has 13 KB more to load.

These numbers are from a computer in use, with other programs open. The comparison below was made with 2.0.0 on a quieter day.

What the words mean: *Memory* is what the system counts for the process of Veil (RSS), with parts that it shares with other programs. *Only for Veil* is what would be free again without it. *Wake-ups* are how often one of
its threads did anything at all. The browser is not included, and neither is a helper that reads a picture or a PDF and ends 20 seconds later.

**Not included in these numbers:**

- The **icon next to the clock** and the small program behind it: 27 MB more, 16 MB of them only for it, and 36 ms at the start. Measured once with 0.16.0 on the same computer.
- **Starting with the computer** changes nothing about the numbers. The same program runs without a window.
- **Automatic backups** and a calendar that is compared by itself wake Veil a few times a day. Both are off at first. Reminders wake it at their moment.
- **More people:** each one who is logged in adds about 3 MB. Measured with 1.6.0, three people and no files.

## Compared with 1.7.0

Both versions were started in turns with the same data on the computer above: source code, Python 3.14, all tools switched on (19 in 1.7.0, 24 in 2.0.0), one profile without files, neither icon nor automatic backups.
Tools went to rest after three minutes without use, and idle time was measured for 60 seconds, before the first use and 330 seconds after the last. This was done by hand with `git worktree` for the older version and the same steps as the program above.

| | 1.7.0 | 2.0.0 |
|---|---|---|
| Start until the first answer, median of 21 | 257 ms | 282 ms |
| Memory 20 seconds after the start | 47.3 MB | 49.9 MB |
| Of that, only for Veil | 29.6 MB | 31.7 MB |
| After 10 tools were open | 61.3 MB | 68.0 MB |
| After they went to rest | 60.6 MB | 66.9 MB |
| Homepage ready in the browser | 307 ms | 89 ms |
| Idle for 60 seconds, before and after use | 0 ms, 0 wake-ups | 0 ms, 0 wake-ups |

The homepage is ready earlier because each answer once waited up to 40 ms for the system, and because nothing is loaded twice any more. Resting gives little memory back, because Python keeps the parts of a program that it
has loaded once.

## Chat with a graphics card

Measured with 2.6.0 on the computer above, with llama.cpp b13171, its Vulkan package and an AMD Radeon RX 7600 with 8 GB. The model has 2 billion parameters and a file of 1,056 MB.

| Layers on the card | Words of an answer |
|---|---|
| none, only the processor | 30 tokens per second |
| 9 of 29 | 46 tokens per second |
| all 29 | 167 tokens per second |

Describing a picture took 9.4 seconds with the processor and 3.0 seconds with the card. Other cards and systems were not measured.

## Compressor

Measured with 2.2.0 on the computer above, with FFmpeg 9.1, the options that Veil uses for the quality **good (CRF 25)**, six threads and low priority. The graphics card is an AMD Radeon of the generation RDNA 3 (Navi 33) with Mesa and VAAPI.
The video lasts 10 seconds, has 1920 × 1080 points and 30 pictures per second, and 194 MB: a zoom into a fractal with added noise, which is much harder than a usual film. So the sizes only say how the formats compare.

| Format | Written by | Time | Size | VMAF, mean | VMAF, worst |
|---|---|---|---|---|---|
| H.264 | processor | 8.5 s | 17.7 MB | 88.2 | 84.6 |
| HEVC | processor | 18.6 s | 15.9 MB | 86.8 | 81.3 |
| AV1 | processor | 7.4 s | 20.4 MB | 90.7 | 86.7 |
| VP9 | processor | 22.4 s | 19.4 MB | 89.9 | 86.5 |
| H.264 | graphics card | 2.2 s | 22.9 MB | 94.0 | 92.0 |
| HEVC | graphics card | 2.2 s | 22.8 MB | 91.5 | 90.5 |
| AV1 | graphics card | 2.2 s | 17.6 MB | 86.2 | 84.4 |

The cards of NVIDIA, Intel and Apple, and AMD on Windows, were not measured. Their numbers are translated by what is known about them, and the quality check shows what they really do.

## Descriptions and translations

Measured with 2.2.0 on the computer above, on the processor only with six threads, with llama.cpp b13171 and one picture of 768 × 432 points. The time is for a description with the detail **rich** to **complete**.

| Model | Time for a picture | Memory | What we saw |
|---|---|---|---|
| Usual (Qwen3.5 0.8B) | 5 to 11 s | 1.2 GB | Much detail, some mistakes. Weak search words in Spanish and Portuguese |
| Exact (Qwen3-VL 2B) | 13 to 24 s | 2.8 GB | Good, small mistakes |
| Detailed (Qwen3-VL 4B) | 20 to 41 s | 3.1 to 3.7 GB | Clearly more exact in all three languages |
| Detailed and frank (Qwen3-VL 8B) | 39 to 65 s | 6.0 to 6.4 GB | The most detail, and neutral words |

Subtitles were translated with four small models. We read the results ourselves, and counted whether every line was still there. The one that Veil offers, Hy-MT3 1.8B, kept all lines and needs 16 to 20 seconds for 20 of them.
From English, Spanish and Brazilian Portuguese sound natural, and Japanese is good. From Japanese, one can follow, with real mistakes. Qwen3.5 0.8B could not be used, and Qwen3-VL 2B was poor. This was a small test, not a study.

## Checks on GitHub

The same checks, before and after 2.2.0, from the push until the last check has finished. *After* was measured on the branch with the new checks, shortly before the release:

| | Before | After |
|---|---|---|
| Whole run | 2 h 13 min | 10 min 38 s |
| Tests on Windows, longest part | 74 min | 8 min |
| Tests on macOS, longest part | 47 min | 10 min |
| Tests on Linux, longest part | 41 min | 6 min |
| Tests in a browser, longest part | 30 min | 7 min |

Since 2.3.0, the installers are built once and by hand, at the same time as these checks. The tag takes the finished files instead of building them a second time.

No test was taken away. They run in several processes and parts, hash passwords with less work where the password does not matter, and wait for what happens instead of a fixed time.

## Other numbers

- **Cards**, with 30,000 notes and 90,000 answers on the computer above: 8 seconds for an import and 3 for an export. The next card, the decks and the search then answer within 25 ms. Measured with 0.19.0 from the source code.
- **Drop** passes on a file of 96 MB with less than 6 MB of additional memory for Python, on every system. `tests/test_drop.py` checks this.
- **On the disk**, an installed Veil takes about 111 MB on Linux, and an update about 35 MB to download. Each release lists the exact sizes of its files.
- The libraries for encryption and for pictures are only loaded when they are needed, and add memory from then on.
