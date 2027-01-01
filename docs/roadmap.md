# Roadmap

What is to be built, in this order (decided 2026-12-30). `docs/architecture.md` describes what exists, and the known limits
are in the README. What was done, or given up, is in the history of this file.

Two rules keep it short. A fault is taken up when it is met in use, or when it has a wide effect. A new item says how often its
case occurs, counted on documents, before it is built.

## Next

**CTAN**, with what it asks for and no more. Version 0.3.0 was sent as `amentex`. CTAN found the package ready and asked for
another name, since the ending `tex` is kept for engines and distributions, and for a contact in the README (2027-01-01). Version
0.4.0 is the same program as `amendiff`, and was sent on 2027-01-01. When it is accepted, GitHub Actions is set up before a later
one goes there. Until then `ctan/make.py` makes the archive by hand.

What changes the output or the command line is kept small from now on, since it reaches people who rely on the old form.

**0.4.1**, repairs and nothing new, goes to CTAN after 0.4.0 is accepted, and is the first that GitHub Actions uploads. What it
repairs was found by reading all of the code again and trying what looked doubtful (2027-01-01).

Left as they are: a year at another place in two references of 2603.01331, whose cause 60 trials did not find; a right mark that
stays out where three causes meet, since a mark comes back once; numbers that a document counts with `\newcount`.

**0.5.0**, no mark on what did not change (decided 2027-01-02). The comparison gives a paragraph to one paragraph at most. An author
who splits one in two changes no word, and half of them are deleted and added again. In 43 of the 71 papers words that did
not change are marked, 1.2% of the whole change, and more than a tenth in 4 papers, most of it where paragraphs were split or joined. No check saw it, since all of them ask whether a change is
missing or printed wrongly. `bench/evaluate.py` measures it now (`unchanged()`).

- **The pairing of paragraphs only says where to look.** Words that stand in both versions, in the same order and many in a row, have
  not changed, whichever paragraphs they are in.
- **A paragraph that was split or joined is told** by a bar in the margin and a line in the list. A sign in the text would print what
  the new version does not have. How it looks is shown on a page before it is built.
- **A label says which formula or table it is**, as the key of an entry does. Of 2563 that both versions have, 133 are not paired
  with themselves. 41 of these stand where they stood. One that moved stays deleted in one place and added in the other.

**0.5.1**, the same program in better parts, and only the parts that 0.6.0 works on (decided 2027-01-01). Nothing else goes into it,
so that `marked.tex` and `changes.md` of all 71 papers can be held against those of 0.5.0: they stay the same, letter for letter.
Each item is a commit of its own, and one run of the papers follows the last. It gets a tag and is not sent to CTAN.

- **`repair.py`: the repair by pages apart from the repair of errors.** One class does both. Of its 24 fields 7 belong to the pages
  alone, and the faults that three reviews found in a row were there. The two should share the marks and their levels and little
  else. If they turn out to need more of each other, the cut is in the wrong place, and it is not made. A review comes before the
  merge.
- **`engine.py`: `deletion()` in two steps**, what was deleted and where it goes. It is one function of about 120 lines.
- **`report.py`: `entries()` in parts.** It finds the place of a change, puts changes together and writes their words, in 147 lines
  with 35 branches. `finish()` takes the `Result` in place of 15 arguments, most of which are its fields.
- **One pairing in order for the rows of a table and of a formula.** `table.chain()` and `formula.by_rows()` have the same one. That
  of the blocks in `engine.py` weighs in another way and stays.
- **One place reads what TeX wrote.** The same reading of a `.log`, `.aux` or `.bbl` file, with its encoding and with what a missing
  file means, stands 26 times in seven modules.
- **The comments of the tests say what holds.** About 100 of them tell when a fault was seen, and in which paper, which belongs in the
  commit messages.

The definitions of the marks stay in Python strings, and the rest of `Marker` and `pipeline.prepare()` stay as they are: they
stand in the way of nothing.

**0.6.0**, marks that are right the first time. A mark that fails costs runs of TeX, and is left out when its cause is not found, so
the same repair makes the result faster and more complete. 45 of the 71 papers need a repair. The 12 with the most runs have 43%
of all runs, and 2 of the 3 papers that fail are among them (the run of `docs/evaluation.md`).

- **A mark that is known to fail is lowered before the first run.** A deleted command that nothing can print as the old version
  did is printed by its name, and the check of the pages takes the mark out again, a round for each of its levels.
- **No file is compiled twice.** Of 163 trials in six papers with many, 10 had a file that one before them had, and cost up to 19 s
  of 111. Their results are kept, after `repair.py` is in two parts.
- **Only the pages that changed are read again.** Outside of TeX the same papers take 10 to 35 s each, most of it for the reading.
- **The causes of the repairs, in order of what they cost**, over the 45 papers. Of 195 steps 77 follow a page that reads wrong and
  59 an error of TeX. Only a cause that several papers share is taken up. If each paper has its own, this item is dropped.

Three numbers tell whether it helped: the runs of TeX for all papers (about 1520), the part of the change that is not shown (1.67%) and
the papers that pass (64). More than half of what is not shown is in 2603.01463, most of it deleted code, which is meant to be
in the list only.

**When TeX Live 2027 is out**, all tests run with it once on Linux and on Windows, and the 71 papers once. The weekly run is on Linux
only, and the one on Windows keeps TeX Live 2026 until its cache gets another name.

## What CTAN asks for

Through CTAN the tool comes into TeX Live. Read on 2026-12-27 from `ctan.org/help/upload-pkg`, `ctan.org/license` and
`tug.org/texlive/pkgcontrib.html`:

| asked | where amendiff stands |
|---|---|
| a name that says what the program does, and does not end in `tex` | `amendiff`, not yet judged |
| a contact in the README | met: `ctan/README.md` |
| a free licence, stated in the README | met: MIT |
| as few modules beyond the language's own as possible | met: the standard library only |
| `--help` and `--version` that do something reasonable, and a man page | met: `ctan/amendiff.1` |
| one archive with every file in a directory named after the package, and no file that can be generated from another | `ctan/make.py` makes it |
| documentation beyond the README as a PDF, with its source | met: `ctan/amendiff-doc.tex`, with the example that is in `examples/` |
| the script itself, with `#!/usr/bin/env` in its first line and no step such as `setup.py`, which finds its own files from `texmf-dist/scripts/amendiff/` behind a link in `bin/` | met on macOS: `ctan/amendiff.py`. TeX Live on Windows starts it in another way, which was not tried |
| auxiliary files with the name of the package as a prefix | met: the modules are in a wheel beside the script, as in `scripts/minted/` |

TeX Live brings no Python, so on Windows amendiff needs one that the user installed. Neither
TeX Live 2026 nor the catalogue of CTAN has a package named `amendiff` (2027-01-01).

## After it, when it is met in use

- **Short deletions in Japanese with `luatexja`** have no mark and no message, and are in the list only: all 6 of a made-up
  document. With XeLaTeX and with `CJKutf8` they are marked.
- **The line numbers of `lineno` in the list.** 13 of the 71 papers load it, and the list gives them the page and the section only.
- **Regions that the user chooses**, where the comparison is off, or whole.
- **Bibliographies of `biblatex` for each chapter** (`refsection`), and with `defernumbers`. None of the 71 papers has one.
