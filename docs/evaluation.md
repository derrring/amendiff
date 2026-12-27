# Evaluation

The state of 2026-12-27: **17 of 19 papers that were not looked at before pass**, in the first run on the third set. Of
the first set 33 of 34 pass and of the second all 18. Those two are development data, so their counts say what the tool
does on papers it was improved on. So is the third set since that run: version 0.1.1 was improved on it, and 18 of its
19 papers pass now.

## Rules, fixed before the first run of the engine

- A paper **passes** when the marked file compiles without an error, every labelled number is that of the clean new
  version, and at most a tenth of the change is not shown.
- The papers are taken in listing order from arXiv, with a second version, from math.NA, math.AP, math.OC and math.PR,
  and for the third set from ten other categories, chosen before any paper was opened.
  None is dropped for its result. A paper is left out only when its new version does not compile cleanly here, its
  source did not change, or it has no TeX source.
- The size of a change is its letters and digits, deleted and added ones together. A changed formula counts whole on
  both sides. In a block that is only coloured whole (TikZ, `algorithmic`), the changed words count: the added ones as
  shown, the deleted ones as not shown. A changed environment name, title of an environment or graphics file counts.
  Labels, spacing, punctuation alone, macro definitions and the preamble do not, except title, authors and date. Nor do
  the other arguments of `\begin{...}`, such as a width, although the tool lists them.
- Two checks do not use the pairing of the engine. With every mark out, the marked file is the new source, byte for
  byte, apart from the definitions of the marks. And the words of the new source, less the added, plus the deleted, are
  the words of the old source.
- The work was to go on only if at least 30 of the first 33 passed.
- A set that the engine has been improved on is development data. A decision to publish rests on papers not looked at
  before.
- TeX may call three programs on a source, to convert `.eps` pictures, to colour code and to find files (`tex.PROGRAMS`).
  Until 2026-12-27 it might call none, and a paper with such a picture was left out. One paper of the first set, 2603.03498, came in with
  this change.
- A label whose number is its own page in both files counts the pages, and is not compared, since 2026-12-27. Of the 71
  papers one has such a label, 2603.01463.
- A paper that comes without its `.bbl` file gets one from BibTeX or biber, since 2026-12-27. Before, the citations of
  27 of the 51 papers were printed as question marks. No count changed with it.

## Results

The first set is 40 papers, of which 6 are left out by the rules, and were 7 before 2603.03498 came in. The second is 20,
of which 2 are left out, and the third is 20, of which 1 is left out. The files named are in `bench/`, with a line per
paper.

| run | papers | compiles | numbers right too | passes |
|---|---|---|---|---|
| latexdiff 1.4.0 as it comes (`results-20261227.txt`) | 33 | 14 | 13 | |
| latexdiff with marks taken out until it compiles | 33 | 28 | 22 | |
| the engine, first run (`engine-first-run.txt`) | 33 | 32 | 31 | 28 |
| the engine, second set, first run (`fresh-first-run.txt`) | 18 | 16 | 16 | 16 |
| the engine, third set, first run (`release-first-run.txt`) | 19 | 19 | 19 | 17 |
| the engine now, first set (`engine-last-run.txt`) | 34 | 34 | 34 | 33 |
| the engine now, second set (`fresh-last-run.txt`) | 18 | 18 | 18 | 18 |
| the engine now, third set (`release-last-run.txt`) | 19 | 19 | 19 | 18 |

- **First run, first set.** The count of passes was 29. One of them, 2603.02459, was false: the engine had read its old
  version as empty, and the count of words showed it.
- **First run, second set.** The two failures, 2603.04365 and 2603.04065, used up the 60 rounds of the repair with
  errors left. In both, one cause sat in many edits: a package that the new version no longer loads, and `\proof ...
  \endproof` read as two commands. The repair now ends for any input (`docs/architecture.md`, § *The repair*).
- **First run, third set.** What is not shown is 1.6% of the change in the median paper, against 0.4% and 0.3% in the
  other two sets, and the repair takes 265 rounds for the 19 papers. In 2603.01463 every edit was given up. Its new version has
  the class `acmart` in place of `llncs`, so addresses, `CCSXML` and `\ccsdesc` are new, and no mark can stand in them. TeX
  reports most of these errors at `\maketitle`, where no edit is, and the 60 rounds were used up there. In 2603.01381
  16.2% is not shown: the Korean package `kotex` has a reading of its own for labels, which wants the five entries that
  LaTeX writes today, and the old references got two. Both were repaired after this run, in version 0.1.1.
- **Now.** What is not shown, as a share of the change:

  | set | median paper | worst paper | all papers together |
  |---|---|---|---|
  | first | 0.4% | 13.0% | 1.3% |
  | second | 0.3% | 3.6% | 0.7% |
  | third | 0.8% | 32.6% | 5.3% |

  Two papers do not pass. Most of what 2603.03498 does not show is the old form of TikZ pictures and algorithms, and most
  of what 2603.01463 does not show is deleted listings of code. Both are listed only. The repair takes 125 rounds for the
  52 papers of the first two sets and gives up 25 of 27,994 edits. For the 19 of the third set it takes 118 in place of
  265, and gives up 77 of 11,635 edits in place of 967. The aim was fewer than 100 rounds. One paper of the 71 shows
  less than before: in 2603.04190 one more deleted formula is only listed. 1727 formulas are marked in parts, and each
  gives its old formula back. The new source comes back from all 71. The words differ by 705 of 457,418. The list of
  changes is at the end of 69 of the 71 PDFs. 2603.02459 and 2603.04190 have it only in `changes.md`, although the
  line "lists in the PDF" of their run counts it: that line looks at the marked source.
- **A pass does not look at the page.** 2603.02474 passes, and five columns of a table that its marks made wider are off
  the page. 2603.01367 passes, and its references print "Section A" for "Appendix A". Both were found on 2026-12-27 by a
  comparison of the printed words, which is not part of the evaluation yet (`docs/roadmap.md`, § *Checks in every run*).

Two more checks on these papers, both of 2026-12-27, with their output kept outside git as
`data/visible-last-run.txt` and `data/damage-last-run.txt`:

- `bench/visible.py` reads the marked PDFs of the three sets back. Of 6,299 marked passages of plain words with 12 letters
  or more, 6,190 are printed in the colour of their mark. 23 are printed in another colour, most of them addresses that
  the class sets from its own store. The other 86 were not found on the page and were not looked at one by one. An
  earlier count, 12,061 of 12,138, took in the list at the end, which repeats the changes in their colours.
- `bench/damage.py` cuts each of the 59 prepared sources at random places, 12 times, and compares the damaged copy with
  the source both ways. The 1416 pairs give no exception, and the new source comes back from every one.

latexdiff's failures are not all repairable. In five of the 33 papers its output does not compile with every mark
taken out. Four were traced in its output with default options:

| paper | what latexdiff did to text it should have left alone |
|---|---|
| 2603.02360 | left its internal token `\MATHBLOCKDOLLARDOLLAR` in place of some `$$` |
| 2603.03019 | replaced the `$$` before an unchanged `aligned` by a brace |
| 2603.02067 | moved a closing brace from after `\end{picture}` to before it |
| 2603.01430 | left a deleted footnote in the text, unmarked, with a macro that the new version no longer defines |

The count of unmarked changes for latexdiff reads its own output, so its share of changes not shown is not comparable
with that of the engine and is not in the table.

## Made-up papers

`python3 tests/made.py 40` builds forty papers and marks them: 844 of 846 planted changes are printed in the colour of
their mark (2026-12-27). The other two are in formulas of paper 26 that run off the page, in the new version without marks
as well. This page said 846 before, when the check took the list at the end for text in some papers.

23,206 letters are coloured in these papers, and the words in which the two versions differ have 18,053. The rest is
what is marked beyond the change itself, mostly formulas marked whole.

## Running it

`bench/papers.json`, `bench/fresh.json` and `bench/release.json` are the three sets, as `bench/select_papers.py` picked
them.

```bash
python3 bench/download.py                      # the sources of papers.json to data/src/; download.py fresh.json for the second set
python3 bench/evaluate.py --save NAME          # the first set; papers named on the command line run in its place
python3 bench/evaluate.py --against NAME       # after a change: the papers that got worse
python3 bench/visible.py                       # the marked PDFs, read back for their colours
python3 bench/damage.py                        # damaged copies of every prepared paper
python3 bench/errors.py PAPER                  # what fails in a paper before any repair
```

`data/` is not tracked. The sources belong to their authors.
