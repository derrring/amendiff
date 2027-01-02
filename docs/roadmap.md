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

Left as they are: a right mark that stays out where three causes meet, since a mark comes back once; numbers that a document counts
with `\newcount`.

**0.5.0**, no mark on what did not change (decided 2027-01-02), is built. Words in a row that both versions
have are not marked, whichever paragraphs they are in, a paragraph that was split or joined has a bar in the margin and a line in the
list, and a label says which formula or table it is. It goes out after 0.4.1.

Left as it is: where both sides of a break changed, only the marks show that there was one. A `\\` that came or went by itself is told
nowhere, 20 times in 12 of the 71 papers, most of them in the addresses of the authors.

**0.5.1**, the same program in better parts, and only the parts that 0.6.0 works on (decided 2027-01-01), is built: `marked.tex` and
`changes.md` of all 71 papers are those of 0.5.0, letter for letter. The repair by pages is apart from the repair of errors, where the
faults that three reviews found in a row were. A review comes before the merge. It gets a tag and is not sent to CTAN.

The definitions of the marks stay in Python strings, and the rest of `Marker` and `pipeline.prepare()` stay as they are: they
stand in the way of nothing.

**Two trials before 0.6.0**, once 0.5.1 is reviewed (decided 2027-01-02). Both come from a look at how other tools compare, and take their
ideas only, no code.

- **Words before paragraphs.** Now the paragraphs are paired first (`match_blocks()`), and then the words that stayed while their
  paragraph did not (`kept()`). The other way round, rows of words that each version has once are paired in the whole text, and where
  most of them went says which paragraphs belong together. One step would do for two, and the time that a long text takes could go as
  well. That it marks as well as now is not known. It is tried on the 71 papers without TeX, and dropped if more is marked than now, or
  if more than 0.2% of it did not change.
- **The faults that users report of other tools.** Of wikidiff2 and of Word it was told that the rest of a paragraph came out deleted
  and added when the paragraph was split, as it did here before 0.5.0. Their lists of reported faults are read, and each that could
  occur here is tried on a small text of our own. What goes wrong is repaired by the two rules above.

**0.6.0**, marks that are right the first time. A mark that fails costs runs of TeX, and is left out when its cause is not found, so
the same repair makes the result faster and more complete. 42 of the 71 papers need a repair. The 12 with the most runs have 40%
of all runs, and one of the 2 papers that fail is among them (the run of `docs/evaluation.md`).

- **What texdiff does to compile at once** is looked at first. It compares syntax trees, lets no change go beyond a node, and says that
  its output always compiles, which we did not try. It is run on the papers that need the most rounds here. If it holds, the errors
  that its rule keeps out are set against those of our marks. If it does not, this item is dropped.
- **A mark that is known to fail is lowered before the first run.** A deleted command that nothing can print as the old version
  did is printed by its name, and the check of the pages takes the mark out again, a round for each of its levels.
- **No file is compiled twice.** Of 163 trials in six papers with many, 10 had a file that one before them had, and cost up to 19 s
  of 111. Their results are kept.
- **Only the pages that changed are read again.** Outside of TeX the same papers take 10 to 35 s each, most of it for the reading.
- **The causes of the repairs, in order of what they cost**, over the 45 papers that needed one before 0.5.0. Of 195
  steps 77 follow a page that reads wrong and 59 an error of TeX. Only a cause that several papers share is taken up. If each paper has
  its own, this item is dropped.
- **A long text in which every sentence changed** is compared in 13 s when it has 50,000 words, and in 1 s before 0.5.0: `kept()` holds each
  row of words against all pairs. In the papers it does not show.

Three numbers tell whether it helped: the runs of TeX for all papers (about 1410), the part of the change that is not shown (1.69%) and
the papers that pass (69). More than half of what is not shown is in 2603.01463, most of it deleted code, which is meant to be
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
- **A deleted theorem whose title ends in a picture** prints the bracket that closes the title in black, which is in neither version.
- **The line numbers of `lineno` in the list.** 13 of the 71 papers load it, and the list gives them the page and the section only.
- **Regions that the user chooses**, where the comparison is off, or whole.
- **Bibliographies of `biblatex` for each chapter** (`refsection`), and with `defernumbers`. None of the 71 papers has one.
