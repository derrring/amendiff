# Roadmap

What is not built yet, by the part of the design it belongs to, and the order for it. `docs/architecture.md` describes
what exists.

## Order

Decided on 2026-12-28, after the first run of the two checks. Until then a paper passed when it compiled with the right
numbers, and 69 of 71 did. The checks report a fault on the pages of 34 of these 69, about four of them falsely. A pass did
not look at the page, and every version had been improved against that count.

1. **Two checks in every run** (§ *Checks in every run*): done. The page is part of a pass now.
2. **No change without a word**: done. Before, amentex said "0 marks" of a changed macro, a changed `.bib` file, and
   `\section` that became `\subsection`. Now what the text cannot show is listed, and the words that differ between the PDFs
   of the two versions are reported (decided 2026-12-28, after a look at the whole tool).
3. **Marks that a line can be broken in**: done. A citation with many authors and a long formula in a line were one box each
   inside `ulem`, and ran off the page. 28 of the 71 papers had text off the page, and 3 have it now.
4. **Tables that their marks do not make wider**, with numbers compared whole: done. The old value stands above the new one,
   however many cells changed. The old table stands by itself only where the new one has no place for what is gone.
5. **Documents in several files**: done. Chapters read by `subfiles`, or by a macro of the document, were not compared and
   gave "0 marks" with a message to check the words by eye; `\InputIfFileExists` was not followed and said nothing. The list
   gives the file and the line of each change. A first form guessed from the source which command reads which file. A review
   made up projects on which it was wrong or did not end, so TeX is asked now (2026-12-28).
6. **Pictures and the bibliography**: done. The list names a picture whose file changed under the same name: 105 pictures in
   10 of the 71 papers, and the 100 of them that are PDF or PNG files look different (drawn on 2026-12-28). The `.bbl` file of BibTeX is put in the
   place of `\bibliography` and marked, entry by entry.
7. **Algorithms**, marked in their lines as text is: done. They changed in 14 papers. A deleted line takes no number, so that "line 5"
   still leads to its line. Where a block such as `\If` went, the old algorithm stands below the new one.
8. **TikZ and other pictures, old and new side by side** at the end of the document, with a bar in the margin at their place: done. No
   colour of ours goes into a picture, which has its own. Each version ships its pictures as pages of their own, since the styles
   and data of the old one may be gone from the new one.
9. **Tests of the command line, and a run of all tests on Linux** for each push: done (`tests/test_cli.py`,
   `.github/workflows/tests.yml`). The first run on Linux, on 2026-12-29, passed.
10. **What the use on documents of our own shows.** It goes on beside all that follows. The ledger below is closed: an item of
   it is taken up when it is met in use, and the three of item 14 are the exception.
11. **The bibliography of `biblatex`** (§ *Input*): first a study of what can be marked and how others do it, then the decision.
12. **The answer to the referees** (§ *Output*): the changes grouped by the comment that they answer.
13. **A sentence rewritten throughout** (§ *Comparison*). It is counted first, on manuscripts of our own: when fewer than one in
   twenty of the changed sentences have most of their words changed, this is dropped.
14. **What a release for everybody needs first.** Three items of the ledger are wrong and say nothing: a changed short title, the
   second list of `multibib`, and a number that changed in the PDF alone. All tests run on Windows once. Slides and lecture
   notes of our own are compared, and one or two other people use amentex for a revision.
15. **CTAN** (§ *Packaging*).
16. **Moved text** (§ *Comparison*), when it is met in use, and after it regions that the user chooses.

What changes the output or the command line comes before CTAN where it can, since a change after it reaches people who rely on
the old form (order decided 2026-12-29). The facts that one compile can give (§ *Facts asked of TeX*) are no step of their own:
the item that needs one asks for it. The comparison stays in Python, since TeX forgets blanks, comments
and places when it reads a source. For facts that only TeX has, as the arguments of a command or the place of a picture on its page,
the primitives of TeX and LaTeX3 may be asked. Lua may not be needed for anything, since only LuaLaTeX has it (decided 2026-12-28).

## Open work on what exists

- **An option of one word is taken for a title.** In an added `\begin{theo}[breakable]{Title}{label}` of `tcolorbox` the
  option gets a mark that does not compile, and the repair takes the mark of the title out with it. All of it is listed.
- **A deleted `\href{address}{text}` prints "??" before its text** when the new version has no `\href`. `CALL` in `engine.py`
  takes every name that ends in `ref` for a reference to a label (review of 2026-12-28).
- **The keys of `\footcites{b}{c}` after the first are read as text**, and printed as that when they are deleted.
- **From right to left under XeLaTeX** a mark that goes over the end of a line colours words that did not change, and a long
  formula in a mark leaves a hole in its line. One box for every piece where `bidi` is loaded was tried and taken back: notes
  lost their text, and long formulas ran off the page.
- **Two blanks for one** where a macro that ends in a blank stands in a mark before a blank, as in `\ie the`: TeX drops the
  second one after a command, and not after the end of a mark.
- **With `\DocumentMetadata{tagging=on}` no text beside a formula or a citation in a mark has a line of `ulem`.** It has the
  colour. The tagging puts something behind every paragraph, and the mark takes that for a second line.
- **An absolute link in a git repository leads to the file of today.** For the main file it is refused. A file that the
  main file reads through such a link is taken as it is now, also for an old revision.
- **A document that ends by a macro of its own has no list in the PDF** (`\endddoc` in 2603.02459). The list is in
  `changes.md`. With the list in a file that `\AtEndDocument` reads, the place of the end would not matter.
- **Addresses in the title block can be printed without the colour of their mark**, as in 2603.01555, 2603.04724 and
  2603.05271, where the class sets them from its own store. The list has them.
- **One file that cannot be put in its place keeps all of them out**, but for those that LaTeX itself reads: a chapter read by a macro
  with an optional argument is one (review of 2026-12-28). The message names the files. The first page that prints something else
  could tell which file it is.
- **An added passage that goes from one file into the next** is one entry of the list, under the first file (same review).
- **The list can give the page before**, for a change in the paragraph at which a page breaks: `tex.pages()` counts what TeX puts
  around the page to the line that it reads then. In a made-up document 6 of 60 entries were one page too low (review of 2026-12-29).
- **The second list of references of `multibib` is not compared**, and nothing says so (same review).
- **In REVTeX an entry that went and one that came can be shown as one that changed**, since each word of an entry has a command, and
  these count as words that both have (same review).
- **A number that changed in the PDF alone is not reported.** `check.silent()` compares words. A table of data that `filecontents`
  writes, with 0.12 that became 0.77, is one case (same review).
- **`\input{gen}` of a file that `filecontents` wrote** is refused, and `\input{gen.tex}` works: TeX does not add the ending in the
  folder where it writes (same review).
- **An old version that lacks a file without which TeX goes on** is compared as it prints: a `.bib` file leaves [?] for its
  citations, and a picture that git does not follow leaves its name in a frame, which is then reported as a word that only the old PDF
  prints. Only a version without chapters is lent these files (same review).
- **An old version at which TeX stops, with chapters read by `\subfile`**, has them as new text: `files.guess()` knows `\input` and
  `\include` (same review).
- **A word directly after `\\`, as in `\\Old line`, is read as a command** by the count of the words, which then reports words that are
  marked (same review).
- **An added command that sets something for the rest of the text loses its effect** when `HIDDEN` in `reader.py` does not
  name it, since the mark puts it in a group. With `\crefalias{section}{appendix}` added, the marked file prints
  "Section A" where the new version prints "Appendix A" (2603.01367, 2026-12-27). It is reported. The kind of a
  reference is the first field of its `@cref` entry.
- **Some environments for code are read as text**, and the marks are printed as code: those that a package of the author
  defines, and those whose definition calls the environment around it by `\csname` (seen on 2026-12-27). `CODE_ENV`,
  `CODE_DEFINED` and `BEGINS_CODE` in `reader.py`.
- **A changed short title is neither marked nor listed**: the option of `\title[...]{...}`, or `\runtitle`, in six papers of
  the evaluation (found by the check of the source, 2026-12-28).
- **The engine is not known when a class wants LuaLaTeX and there is no `.log` file beside the document.** pdfLaTeX is taken,
  and the message that follows does not name `--engine` (2026-12-28).
- **Many separate faults take long.** Each one is sifted by itself, and only the number of edits bounds the trials. A
  made-up deck of 40 slides, with new columns in 28 of them, took ten minutes where version 0.1.0 took one, and it keeps
  316 of 353 marks where that kept 195. A made-up paper of 300 paragraphs with `lineno` and `\linelabel` took 655 runs of
  TeX (2026-12-27).
- **Documents other than papers are not measured.** The 58 prepared sources of the evaluation all have a class for
  articles, and `tests/made.py` makes up papers only. A made-up book and a letter came out right on 2026-12-27.
- **Names of the work files.** The work folder is searched before the folder of the document, so a picture named like
  one of the files that amentex writes there is not found: with `\includegraphics{clean}` and a `clean.pdf` beside the
  source, the tool says that the new version does not compile by itself (tried 2026-12-27). The files of the work
  folder need names that a document does not use.
- **An option after a command that takes no argument.** `\pagebreak[3]` and `\linebreak[4]` are read as the command
  and the three words `[`, `3`, `]`, so a changed option would get a mark where TeX wants a number (checked on
  2026-12-27). Such commands need an entry in `OPTION_ONLY` of `reader.py`.
- **A deleted citation under `biblatex` in a style that is neither numeric nor alphabetic.** It prints its key when the new
  version does not have the entry, on the page and in the list. In the two other styles it has its old label, read from the
  `.bbl` file, since `biblatex` writes no `\bibcite`. Every other command than `\cite`, `\citep`, `\parencite`
  and `\autocite` prints the key in every style.
- **pdfLaTeX, XeLaTeX and LuaLaTeX only.** Documents for upLaTeX, or for LaTeX with `dvips`, are not supported. The two
  engines beside pdfLaTeX were tried on made-up documents only.
- **Seen on the pages and not in the counts.** A deleted heading runs into the paragraph after it. A changed
  environment of code is coloured whole.
- **Tables, less common cases** (review of 2026-12-28). In `threeparttable` an old table that should stand below does not compile and is
  only listed. `TALL` in `table.py` counts rows and not their height, so that two tables of 14 rows in large type can run off the page. A column that
  numbers its rows by a counter counts a deleted row too. The caption of an old `longtable` prints the number of the next table.
  The note of a deleted row of a `longtable` prints in black.
- **Text that runs over the other column is not reported.** `Page.holds()` knows the edge of the paper only. The overfull
  lines in the logs of the two versions show it (review of 2026-12-28).
- **No test sees a wrong old number.** With the prefix `TCold:` taken out, deleted references print the new number, and
  every test passes (review of 2026-12-28).
- **False alarms of the page check**: with `[cmyk]{xcolor}` every deleted word, since `check.printed()` knows the colour
  of deletions in RGB only, and links with `ocgcolorlinks`, which are printed twice (review of 2026-12-28).
- **Code that changed in more than a third of its lines** is listed by its first 90 characters, which can be the same for
  the old and the new form (review of 2026-12-28).
- **Not decided**: for the release on CTAN, the layout of the modules (§ *Packaging*).

## By part of the design

### Checks in every run

Built on 2026-12-28 (`docs/architecture.md`, § *Checks*). Conjecture, written down before: they report more than half of the
ten items of the ledger that were wrong without a word, and with five or fewer the direction is wrong. Tried on a made-up
document or a paper for each:

| item | expected | outcome |
|---|---|---|
| a table off the page; an added setting that loses its effect; marks printed as code; no list, for either reason | reported | reported, all five |
| an address without its colour | not reported | reported, when the address block prints the names of commands |
| text in `<...>` on slides | reported | the item was wrong: such a change is listed, in version 0.1.0 too |
| a command around text that stayed; an added block without a place in the list (it has one since); the key of a deleted citation | not reported | not reported |

That is six of the nine that were real. On the 71 papers they found three faults that nobody had seen, each with one cause
in many papers: text off the page in 29, a heading in the line of its text printed as deleted in 12, and names of
commands printed in the address block in 3. The second is repaired.

What they do not see is a fault of the list itself. The first marked document of our own showed one, by reading it: references
made by a command of the document were missing in the list.

Open: whether the repair can act on what the check of the pages finds, as it does on a wrong number.

### Input

A version is a file, or a revision and a file in it (`git.py`), which is written to a temporary folder with all files of
that revision. The comparison itself takes two strings, so other inputs are a matter of what comes before it.

- **Bibliography with biber.** Its `.bbl` file has another format, which the reader does not know yet, and is read at the
  beginning of the document and not at the place of the list.

### Facts asked of TeX

`tex.undefined()` asks one question in one run of the preamble. The same run can answer more:

- which engine and which packages are loaded, so that the marks can use what is there (`lua-ul` under LuaLaTeX,
  `soul` when it is loaded) and avoid what conflicts,
- how many arguments a macro that the document defines takes, read from `\meaning`, so that `\norm{x}` and
  `\pair{a}{b}` are read as commands with arguments and not guessed by their looks,
- and the line width, which the check for formulas that became too wide needs.

The tables of `reader.py` stay. Of the 206 commands in `TEXT` and `HIDDEN`, 177 were defined in a test on 2026-12-27.
`\meaning` gives the right number of arguments for 117 of them and a wrong one for 21. The other 39 look for an option or a
star first, and their definition does not say. The macros of a document were not tried.

### Comparison

- **Moved text.** A paragraph that moved is shown as deleted in one place and added in another. Pairing a deleted block
  with an added one that reads the same gives a third kind of edit, with its own colour and a pointer to the other
  place. latexdiff issues #162 and #259 ask for it.
- **A sentence rewritten throughout.** When most words of a sentence changed, the word-by-word marks are harder to read
  than the old sentence crossed out and the new one after it. The threshold has to be found on examples.
- **Regions that the user chooses.** A comment in the source that switches the comparison off or to "whole" for a
  stretch, and a way to add entries to the tables from the command line. "Is there an option in latexdiff to ignore
  whole environments?" has 45 votes.

### Marks

Bars in the margin, for journals that ask for them. The definitions in `marks.py` assume `ulem` and `xcolor`. For Chinese
and Japanese they load what lets a marked passage break between characters: `xeCJKfntef`, `CJKulem`, or `lua-ul` under
LuaLaTeX. Thai, Lao and Khmer are written without blanks too and are not provided for: a clause is one word there, and a
marked one can run off the page.

### Build

The engine, the bibliography and the number of runs follow the document (`tex.engine_of()`, `Tex.bibliography()`,
`steady()`). Compiling the preamble once into a format would shorten every run with pdfLaTeX: a page with TikZ and
biblatex took 0.6 seconds in place of 2.2. LuaLaTeX ends with a fatal error on such a format when the preamble loads
OpenType fonts (both tried on 2026-12-29). `latexmkrc` files are not read.

### Output

- **The line numbers of `lineno` in the list**, for a document that uses it. The list gives the page and the section there,
  and in every other document the line, by numbers of our own.
- **Changes tied to referee comments.** A comment in the source, such as `% R1.3`, names what a change answers. TeX does not read
  it, so the document stays as it is. The list is grouped by these, with the page, the line and the new words, to be put
  into the letter. The form of the comment is not decided.

### Packaging

The aim is a release on CTAN, and through it in TeX Live (stated 2026-12-27). The lowest Python is 3.12 (decided the
same day): an older one is refused with one sentence and is not supported. The system Python of macOS was 3.9.6 on
that day, so a user there needs a newer one.

What CTAN and TeX Live ask of a package with a script was read on 2026-12-27 from `ctan.org/help/upload-pkg`,
`ctan.org/license` and `tug.org/texlive/pkgcontrib.html`:

| asked | where amentex stands |
|---|---|
| A free licence, stated in the README. CTAN's list has the LPPL, the MIT and BSD licences, Apache 2.0 and the GPL family | met: MIT |
| One archive with every file in a directory named after the package, a `README.md` in English, and no file that can be generated from another | to do at a release |
| Documentation beyond the README as a PDF, with its source | `docs/` is Markdown; a manual in LaTeX is to write, see below |
| A Unix man page, and `--help` and `--version` that do something reasonable | both exist; there is no man page |
| The runnable script itself in the upload, with no step such as `setup.py`, and `#!/usr/bin/env` in its first line | to do: a script `amentex` |
| A script that finds its own files from where it is installed, which is `texmf-dist/scripts/amentex/` behind a link in `bin/` | to do in that script |
| Auxiliary files with the name of the package as a prefix | the modules are `reader.py`, `engine.py` and so on |
| As few modules beyond the language's own as possible | met: the standard library only |

**The manual** (planned 2026-12-27, for the release on CTAN and not for 0.1). The class is `ltxdoc`, which puts the name
of a command in the margin beside its description, as the manuals of most packages have it. It works for a plain `.tex`
file: the `.dtx` format, which joins the code of a package with its description, is for LaTeX code and does not concern a
Python tool. `\NewDocElement` of the package `doc` makes a `\DescribeOption` for the options of the command line; `--` in
the margin has to be kept from becoming a dash. The examples use `tcolorbox`: the old source, the new one, and the marked
result.

The examples are our own, since the papers of the evaluation belong to their authors. Beside `examples/` there are to be
one of slides, one with code and one in Chinese. Each runs as a test, so that the manual shows what the tool does.

TeX Live provides Perl and texlua, on Windows too. For Python its page says that it is up to the users to install
what is needed, so on Windows amentex needs a Python that the user installed.

Two packages of TeX Live 2026 show how a Python tool of several files is laid out there. `scripts/minted/` holds
`latexminted.py` and the wheels that it puts on its path; `scripts/pythontex/` holds modules named with the prefix,
such as `pythontex_engines.py`. Which of the two amentex follows is not decided.

The marked file carries the definitions of its marks, so it compiles where amentex is not installed. No `.sty` goes
with the tool.

The package database of TeX Live 2026 on this machine has no package named `amentex`. CTAN's own catalogue was not
asked.

Before a release: `pyproject.toml` for the checks of the code, the three layers of tests as they are
(`docs/architecture.md`, § *Checks*), and a CI run that has TeX for the build tests.

## Other tools

Two tools appeared in October 2026. texdiff compares syntax trees and replaces a changed formula whole. redlatex
compares two compiled PDFs and shows them side by side, so macros and environments do not matter to it. Their
descriptions and source were read on 2026-12-26. Neither was run on the papers of the evaluation, so nothing is known
here about how often their output compiles.
