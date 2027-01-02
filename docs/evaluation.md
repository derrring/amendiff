# Evaluation

All papers were last run on 2027-01-02, before version 0.5.0: **69 of 71 pass**. Version 0.4.1 has 64 by the same rules. The marked
file of all 71 compiles with every labelled number right. Two do not pass: most of what 2603.01463 does not show is deleted listings
of code, which are listed only, and 2603.02459 has no list in the PDF.

Of what is marked 0.2% did not change, in 23 papers, and was 1.2% in 43 papers. No paper has more than a tenth of it, where four had.
Of all changes 1.7% is not shown, as before. The count of passes does not tell such a loss, since a paper may lose a tenth, so two runs
are compared by both numbers, and paper by paper.

The run found four faults that no test had. Two were in the check of the pages, which took a float that stands elsewhere for an error when
it went past the number of a step or past a word that a line parts, and good marks went out for it. A dash was read as two signs, so that
a mark could part it. And the caption that the package `float` sets was red on a page that begins in a deleted passage. After their
repair the papers that they can touch were run again, 17 and then 21 of them, and not the others.

Version 0.5.1 changes the marks of ten of the papers, and these were run again on 2027-01-02: nine pass and 2603.01463 does not, as
before. What the other 61 would give was not run, since their marks are the same.

All three sets are development data: the tool was improved on them.

## Rules

They were fixed before the first run of the engine. Later changes have their date.

- A paper **passes** when the marked file compiles without an error, every labelled number is that of the clean new
  version, at most a tenth of the change is not shown, and, since 2026-12-28, the pages are right. Since 2027-01-02 at most a
  tenth of what is marked may be text that did not change: eight words or more in a row that are deleted and added again in one
  place, outside of formulas and tables. A comparison that pairs nothing, deletes all and adds all, passed by the rules before, in
  both papers that it was tried on. Of what it marks, 39% and 40% did not change by this measure.
- The pages are right when the marked PDF prints the words of the clean one beside those in the colour of deletions, no text
  stands off the page that does not in the clean PDF, and the list is there (`proof.Proof`, `report.look()`).
- The papers are taken in listing order from arXiv, with a second version, from math.NA, math.AP, math.OC and math.PR,
  and for the third set from ten other categories, chosen before any paper was opened.
  None is dropped for its result. A paper is left out only when its new version does not compile cleanly here, its
  source did not change, or it has no TeX source.
- The size of a change is its letters and digits, deleted and added ones together. A changed formula counts whole on
  both sides. In a block that is only coloured whole, as a listing is, the changed words count: the added ones as
  shown, the deleted ones as not shown. In a picture that stands at the end in both versions, both count as shown. A changed
  environment name or title of an environment counts.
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
- A label whose number is two more when the new version gets two more pages in front counts pages and is not compared, since
  2026-12-27. The run files name these labels. Compared without this exception, the 71 papers have one label with another
  number: the `TotPages` of 2603.01463.
- A paper that comes without its `.bbl` file gets one from BibTeX or biber, since 2026-12-27. Before, the citations of
  27 of the 51 papers were printed as question marks. No count changed with it.

## Results

The first set is 40 papers, of which 6 are left out by the rules, and were 7 before 2603.03498 came in. The second is 20,
of which 2 are left out, and the third is 20, of which 1 is left out. The files named are in `bench/`, with a line per
paper.

| run | papers | compiles | numbers right too | shown too | pages right too | unchanged text left alone too |
|---|---|---|---|---|---|---|
| latexdiff 1.4.0 as it comes (`results-20261227.txt`) | 33 | 14 | 13 | | | |
| latexdiff with marks taken out until it compiles | 33 | 28 | 22 | | | |
| the engine, first run (`engine-first-run.txt`) | 33 | 32 | 31 | 28 | | |
| the engine, second set, first run (`fresh-first-run.txt`) | 18 | 16 | 16 | 16 | | |
| the engine, third set, first run (`release-first-run.txt`) | 19 | 19 | 19 | 17 | | |
| the engine now, first set (`engine-last-run.txt`) | 34 | 34 | 34 | 34 | 33 | 33 |
| the engine now, second set (`fresh-last-run.txt`) | 18 | 18 | 18 | 18 | 18 | 18 |
| the engine now, third set (`release-last-run.txt`) | 19 | 19 | 19 | 18 | 18 | 18 |

An empty cell was not measured. The first runs were judged without the pages, and "pass" below means that rule where it is
about them.

- **First run, first set.** The count of passes was 29. One of them, 2603.02459, was false: the engine had read its old
  version as empty, and the count of words showed it.
- **First run, second set.** The two failures, 2603.04365 and 2603.04065, used up the 60 rounds of the repair with
  errors left. In both, one cause sat in many edits: a package that the new version no longer loads, and `\proof ...
  \endproof` read as two commands. The repair now ends for any input (`docs/architecture.md`, § *The repair*).
- **First run, third set.** The share of the change that is not shown is 1.6% in the median paper, against 0.4% and 0.3% in the
  other two sets, and the repair takes 265 rounds for the 19 papers. In 2603.01463 every edit was given up. Its new version has
  the class `acmart` in place of `llncs`, so addresses, `CCSXML` and `\ccsdesc` are new, and no mark can stand in them. TeX
  reports most of these errors at `\maketitle`, where no edit is, and the 60 rounds were used up there. In 2603.01381
  16.2% is not shown: the Korean package `kotex` has a reading of its own for labels, which wants the five entries that
  LaTeX writes today, and the old references got two. Both were repaired after this run, in version 0.1.1.
- **Now.** Share of the change that is not shown:

  | set | median paper | worst paper | all papers together |
  |---|---|---|---|
  | first | 0.3% | 2.1% | 0.6% |
  | second | 0.3% | 2.6% | 0.5% |
  | third | 0.5% | 28.1% | 5.0% |

  One paper shows less than nine tenths, 2603.01463: most of what it does not show is deleted listings of code, which are listed only.
  The repair takes 138 rounds for the 52 papers of the first two sets and gives up 134 of 30,281 edits. For the 19 of the third set
  it takes 95 in place of 265, and gives up 132 of 12,126 edits in place of 967. Before it read the pages back it gave up fewer, 65 in
  all, and left what was wrong there. 1687 formulas are marked in parts, and each gives its old formula back. The new source
  comes back from all 71. The words differ by 243 of 486,741.
  Definitions and names of colours are left out since 2026-12-28; the count was 705 before. The list of changes is at the end of 70 of the 71 PDFs:
  2603.02459 has it only in `changes.md`.
- **What only a message says.** In 38 of the 71 papers the references from a `.bib` file changed, and in 51 the PDFs of the two
  versions differ in words that no mark and no entry has: dates, addresses, key words and headings that a class prints,
  and beside them pieces of broken or accented words. Before 2026-12-28 nothing said so.
- **What is wrong on the pages.** Text runs off the page in 3 papers: the caption beside a figure in 2603.01331, the title of a
  theorem that the class sets in one line in 2603.04190, and a formula that no page can break, now at the foot of a page, in
  2603.04065 (seen on the pages, 2026-12-28). It was 28 papers while a line could not be broken inside a marked citation or formula,
  13 while a changed cell of a table held its two values side by side, and 9 while the line through deleted words and the head of
  a page could not be broken either. The marked files had 540 lines that run more than 20 pt too wide and that the clean files do not
  have, and have 4 now. In 12 papers words differ. In 3 of them the names of commands are printed in the address block. In 2 the list is not in the PDF. Before two repairs of this day, a heading in the
  line of its text was printed as deleted in 12 papers, and a deleted citation had the colour of links.

Two more checks on these papers, of 2026-12-28, with their output kept outside git as
`data/visible-last-run.txt` and `data/damage-last-run.txt`:

- `bench/visible.py` reads the marked PDFs of the three sets back. Of 27,857 marked passages of plain words with 12 letters
  or more, 27,726 are printed in the colour of their mark. 21 are printed in another colour, most of them addresses that the
  class sets from its own store. The other 110 were not found on the page and were not looked at one by one. There
  were 6,299 passages while a mark went over formulas and citations, and those with a formula were not looked for.
- `bench/damage.py` cuts each of the 78 prepared sources at random places, 12 times, and compares the damaged copy with
  the source both ways. Two of the 1872 pairs gave an exception, both from one copy, in which `\nonumber` stood in a table
  beside a cell. That is repaired, and the 24 pairs of its paper were run again without a failure. The new source came back
  from every other pair.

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

## Synthetic papers

`python3 tests/made.py 40` builds forty papers and marks them: 843 of 846 planted changes are printed in the colour of
their mark (2026-12-28). The other three are in formulas of papers 20 and 26 that are wider than the page or the column in the new
version without marks as well. This page said 846 before, when the check took the list at the end for text in some papers.

23,174 letters are coloured in these papers, and the words in which the two versions differ have 18,053. The rest is
what is marked beyond the change itself, mostly formulas marked whole.

## Reproduction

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
