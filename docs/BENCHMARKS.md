# Measurements

*This describes Veil 2.1.0.* What Veil needs, under which conditions, and how to measure it yourself. Numbers without conditions say nothing, so no other
document claims any without pointing here.

## Measure it yourself

On Linux, in the folder of the source code, with the packages of `requirements-dev.txt` and `requirements-ui.txt`:

```bash
python -m tests.benchmark --page --gallery 50000
```

It works in a temporary folder and prints the conditions together with the numbers. `--program /usr/lib/veil/veil` measures an installed Veil instead, `--starts` and `--idle` choose how often and how long.
Close other programs first.

## 2.0.0

| Condition | |
|---|---|
| Veil | 2.0.0, source code |
| System | Linux 6.18, x86_64 |
| Processor | AMD Ryzen 5 4600G with Radeon Graphics, 12 threads |
| Memory of the computer | 16 GB |
| Python | 3.14.10 |
| Addons switched on | 24 of 24 |
| Profiles | 1, without files |
| Icon next to the clock, start with the computer | neither, only the server |

| Measured | |
|---|---|
| Start until the first answer, median of 21 | 308 ms |
| Memory (RSS) 20 seconds after the start | 50.1 MB, of that 32.6 MB only for Veil |
| Idle for 60 seconds, no page open | 0 ms of processor time, 0 wake-ups |
| JavaScript of the homepage | 32 files, 216 KB |
| Styles of the homepage | 6 files, 77 KB |
| Homepage ready in the browser | 80 ms |
| Memory after 10 tools were open | 65.9 MB, of that 46.4 MB only for Veil |
| Idle for 60 seconds after use | 0 ms of processor time, 0 wake-ups |
| Gallery: first look at 50,000 files | 6994 ms |
| Gallery: complete look again | 808 ms |
| Gallery: look when it opens, nothing changed | 158 ms |
| Gallery: list of all files | 42 ms |
| Gallery: search for a name | 15 ms |

These numbers are from a computer in use, with a browser, a chat program and a screen recorder open. The comparison below was made on a quieter day, which is why its start is a little faster.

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

## Other numbers

- **Cards**, with 30,000 notes and 90,000 answers on the computer above: 8 seconds for an import and 3 for an export. The next card, the decks and the search then answer within 25 ms. Measured with 0.19.0 from the source code.
- **Drop** passes on a file of 96 MB with less than 6 MB of additional memory for Python, on every system. `tests/test_drop.py` checks this.
- **On the disk**, an installed Veil takes about 111 MB on Linux, and an update about 35 MB to download. Each release lists the exact sizes of its files.
- The libraries for encryption and for pictures are only loaded when they are needed, and add memory from then on.
