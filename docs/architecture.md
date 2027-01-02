# Architecture

amendiff never alters the new source. A change is shown by text inserted at positions of the new source, and every
insertion can be made simpler or left out by itself. With all of them out, the marked file is the new source plus the
definitions of the marks. The rest of the design follows from this property:

- The repair ends. A mark that does not compile is lowered or taken out, and the file with every mark out is one that
  compiled before amendiff touched it.
- The numbers of the new version stay. The number of every label is compared with the clean compile of the new
  version, and a deletion that shifts one is taken out.
- The result can be checked without trusting the comparison (§ *Checks*).

latexdiff rewrites the text between its marks. In five of the 33 papers of the first evaluation its output did not
compile even with every mark removed, so no choice of marks could repair it (`docs/evaluation.md`). That is why
amendiff is an engine of its own and not a repair of latexdiff's output.

## Program flow

`python3 -m amendiff old.tex new.tex` runs these steps, in `amendiff/pipeline.py`. The evaluation and the build tests
call the same functions: `prepare()` is the rows down to the pairing, `build()` the last two, and `run()` both in a
temporary folder.

| step | module | runs TeX |
|---|---|---|
| Compile each version by itself, in a new work folder, until its numbers stay, and put its files in their places | `pipeline.py`, `begin()` and `gather()`, with `files.py` | yes |
| Ask which commands of the old text the new document does not define | `tex.py`, `undefined()` | yes, one run of the preamble |
| Read both sources into atoms | `reader.py` | no |
| Pair the atoms, and turn the pairing into edits | `engine.py`, with `formula.py` for a formula that changed in a part, `table.py` for a table and `biblatex.py` for its references | no |
| Write the marked source | `engine.py`, `render()`, with the definitions of `marks.py`, and of `pictures.py` if a bar stands in the margin | no |
| Compile each version once more for its changed pictures, if there are any | `pictures.py` | yes |
| Lower the edits until the file compiles with the right numbers and its pages hold two rules against those of the two versions | `repair.py` and `pages.py`, with `proof.py` and `pdf.py` | yes |
| Find the page and the line of each change, write the list of changes, run the last passes, and say what is left to check by eye | `report.py`, with `check.py`, `ruler.py` and `pdf.py` | yes |

The time goes into the runs of TeX, and of these into the ones that wait for each other. A manuscript of 40 pages took 70
seconds in 5 such rounds, after 104 in 8 (2026-12-29). Five things keep them few:

- A run follows another only when it would read something else than that one did (`steady()`). LaTeX asks for one run more
  when any number of a page is another one, but a number of a page is another one in the marked file anyway.
- The first run of a version begins with what the last run of its author left beside the main file, such as the `.aux` and
  the `.toc` file. One run is enough then. They are copied, and left out when TeX finds an error with them.
- Independent steps run at the same time: the two versions and the question to the new preamble, and then
  the repair, the run that numbers the pages, and the last run of an old version whose contents were not whole yet. Only biber
  waits for another biber (`tex.ALONE`): on Windows, of two that started for the first time together one failed (2026-12-31).
- The last run of a repair that found no fault writes the PDF and is the one that is measured for the numbers of the lines.
  When it was the only one, the run with the list tells whether a mark stands at another height (`stayed()`), as behind a
  number of a page that became longer, and only then it is measured again.
- Quotations are tried before the list is printed (`number()`). A change that compiles in its place can fail away
  from it: a command without its argument, half of a formula, a command that ends a group. The run that numbers the pages
  sets each change behind the text, in a box that is thrown away, as it is and as source. In 7 of 8 papers the list had
  such a change, and the whole document ran again for it, once or twice.

A document that writes a file under a name of its own, as the package `comment` and `\include` do, runs once at a time
(`Tex.shares()`), since two runs would write it together. The question which labels count pages (`fixed_labels()`) takes a
run too, and is asked only when a number is another one.

Before the first step, `git.fetch()` writes a version that is given as a revision to a temporary folder, with all files
of that revision. It uses an index file of its own, so the repository stays as it was.

Only `tex.py` and `git.py` start processes. The comparison is a function of two strings and of what TeX answered, so it
is tested without TeX.

The work folder holds the two versions, each as one file, and what TeX writes. The other files of a document, such as pictures
and classes, stay where they are. TeX runs in the folder of the main file, so that a path in the source means what it means
when the author compiles it, and writes to the work folder only (`-output-directory`). TeX looks there first, so the names of
our runs begin with `TC`, but for the two that draw the pictures at the end: with a picture named `clean` a document read our
own page. The results get their plain names when all is done. A run of the marked file is given three times the seconds that
the new version took by itself, and 90 at least.

TeX writes down which files it read (`Tex.inputs()`). One that both versions read under the same name, with another content, and
that is not in its place in the source, is named in a message, whatever it is and whichever package reads it.

`python3 -m amendiff` ends with status 0 when the marked file compiled, 1 when an error is left in it, 130 when it was
stopped from the keyboard, and 2 when the input could not be worked on: a file that is missing or has no `\begin{document}`, a new version that does not compile
by itself, a Python older than 3.12. Each of these is a `reader.Failure` with a sentence for the user.

## Atoms, edits and levels

An **atom** is a piece of source that the comparison treats as one thing: a word, an inline formula, a command with
its arguments, a displayed formula, a block that is only compared whole, or a piece of structure such as
`\begin{theorem}`.

An **edit** (`engine.Edit`) is a list of pieces. A piece is a position in the new source and the text to insert there
at each level. Level 0 is the full mark, each further level is simpler, and at the last level nothing is inserted. A
formula marked in parts has the levels *in parts*, *as a whole*, *as a whole in colour only*, *out*. A deleted
displayed formula has *one box crossed out*, *as it was, in colour*, *out*. `Edit.lower()` goes one level down and
`Edit.drop()` to the last.

**The pairing** goes from large to small (`engine.align()`): first the paragraphs, formulas and other blocks that each
version has once, then the blocks between them by the words that they share, then the words of two blocks. It gives a
paragraph to one paragraph at most, so it only says where to look. An author who splits a paragraph changes no word, and
half of it was deleted and added again. So eight words in a row that each version has once are paired at last, whichever
paragraphs they are in (`kept()`). A row that crosses more letters than it brings is text that moved, and so is one that
went into a footnote, a caption or a heading, or out of it (`elsewhere()`). The rest between such rows is paired as two
paragraphs are. A formula, a table, an algorithm or a picture that has a label, or stands in a float with one, goes with
the one of the same label (`by_label()`), and with one of another label only when the two are nearly the same: an author
can give a label to another formula (decided 2027-01-02).

**A paragraph that was split or joined** has a bar in the margin, as high as a line, and an entry in the list (`breaks()`). A sign in
the text would print what neither version has. The text on one side of the break has to be the old one. Where both sides changed, the
marks show it: added text goes on in the next paragraph, and deleted text over two paragraphs is printed as two. The bar is that of the pictures
(`pictures.BARS`), blue for a new paragraph and red for one that is gone. An empty line that came or went before a displayed formula,
behind a list or in a footnote is in `missing`, as `\par`. One beside a figure or a table that stands within a paragraph is told nowhere.

A change that no edit can show goes to the list `missing`. An edit that the repair took out is no longer `shown`. Both
are in the list of changes under *Other changes, shown as LaTeX source*, as source with `-` and `+`. So is a block
that is coloured whole, such as a listing: under the name of its environment, by the lines that changed when two thirds of
them stayed, and else by its beginning. The lines of the preamble that changed come first (`report.in_preamble()`). `changes.md` has them always, and the PDF with
`--source-changes` only (decided 2026-12-28). With `--no-list` nothing stands behind the last page of the document, so no
picture is taken out for the end, and a changed one counts as shown when its bar is there (`Edit.at_end`). The command line says how many changes have no mark.

Text that TeX does not read is no change, so it is neither marked nor listed nor counted: a comment, a `comment` environment
unless the document defines its own, `\iffalse` with its text up to its `\else`, and what stands behind the `\end{document}`
at which TeX stops (decided 2026-12-29). Of the preamble only the comments are left out. `reader.end_document()` finds it by reading. One inside a conditional, or between
the bars of a short `\verb`, is passed over: only TeX knows whether it is read. The marked file keeps all of it, since the
new source is not altered.

Where nothing but structure changed, as with `\section` that became `\subsection` around the same words, no mark can stand,
and both forms are in `missing` (`Marker.run()`). The end of a group, a column or a row, and a label are not listed. In the
71 papers of the evaluation this gives 1966 places without a mark in place of 1672.

The list is compiled with the marked file, and each entry is one line of it. A change that failed in the trial before is printed
with the commands of the document as source, or in words only. A fault that the trial did not find costs the entry that it stands in,
in the same two steps. Until
2026-12-28 one such entry turned every formula of the list into the word "formula", in 26 of the 71 papers, and nothing
said so (`report.finish()`).

An `\item` is in `missing` only when its text carries no mark, and a heading or a caption when it has a short title for the list of
contents. An argument of `\begin{...}` that is not text, such as a
width or a placement, and an overlay of `beamer` are left out of the key of their atom, so that the text around them is
paired as if nothing had changed there; when they differ in a pair, both forms are listed (`Marker.arguments()`).

**A document in several files** is joined into one source first, and each place keeps its file and line for the list
(`files.py`). Which line reads which file is not guessed from the source. TeX says it in the first run of each version, which
begins with a few hooks of LaTeX (`files.WATCH`). The command at that line that names the file is replaced by the text of the
file: `\input`, `\include`, a macro of the document, or a command of a package such as `\subfile`. So an `\input` in `\verb` or in
a branch that is not taken stays as it is, and so does a chapter that `\includeonly` leaves out. TeX does not say where a file ends
before its last line; `\endinput` is looked for in the text (`files.body()`). The joined source has to print the
same letters in the same sizes and colours, with no more errors, and to read the same other files (`pipeline.same()`). If it does not,
each file that a package reads gets a group and its own folder around it; if that fails too, only what LaTeX itself reads goes in, or
nothing. Both versions are joined in the same way, and a file that stays out of one stays out of the other, since it would be new or
deleted text there otherwise. A message names the `.tex` files that TeX opened, that stay out, and that changed. When TeX stops at
an error in the old version, nothing is known of what comes after it, and the files are put together by their names (`files.guess()`).

Each version runs in its own folder, writes to its own work folder, and does not look into those of the other. A chapter that only one
version has, or a file that a document writes for itself, was taken from the other version before (review of 2026-12-28). Two old
versions are lent the files of the new one: one with no chapters beside its main file, which may have been put away alone, and one
at which TeX stops without them, such as a revision in git without a style that git does not follow. A message names what TeX took,
but for pictures; a `.bib` file, which BibTeX takes, is not named. Pictures that
only the old version has are copied to `TCgone/` in the work folder, since an old table that is printed again can hold them.

**The bibliography** that BibTeX writes is one more file that TeX reads, so it is put in the place of `\bibliography` as a
chapter is, with the same check. If one version cannot have it there, it stays out of both, and a message names the entries that
differ. An entry is known by its key: the old ones are put into the order of the new ones first (`engine.same_order()`), since
an entry that only got another number has not changed, and two with the same key are compared whatever they say. By their words
alone, a gone entry was taken for its neighbour from the same journal.

**The bibliography of `biblatex`** has no text that could be compared: biber writes fields, and the style makes the text of them
while TeX runs. So `biblatex.py` compares the fields of the two `.bbl` files, and puts the marks into them where the list is
printed, before the document does what it asks for with `\AtEveryBibitem`, so that a field that it clears stays away; the style
sets them with the rest. Authors are paired by their names, so that a new one is marked
alone. Each keeps the place that it has in its own version (`places()`), since the style takes the comma, the "and" and the
"et al." from the place and the number of names. A change in any field is in the list, with a mark or without, but for those that biber counts for itself and a few that
hardly a style prints (`INTERNAL`). Those of them that print are found on the pages, as any other word that nothing tells
(`check.silent()`). The marked document gets a `.bbl` file of its own, that of the new version with the old entries that it
needs under other keys (`TCold:`). An entry that went is printed from there with its old number, and a deleted citation cites
it, whatever its command, so no label is written out. The new entries are not touched, and keep their numbers. A date or an
edition is computed by the style, which prints it twice, first with the old entry. A mark that does not compile costs its entry
only, since the log says which one was printed last, and when nothing helps the file of the new version is taken. Eight styles
were looked at on the pages, and about 80 of the example entries that come with `biblatex` were compared in each, with some 50
of them changed, new or gone at random: all marks compiled (2026-12-30).

**A picture** that both versions read under one name is compared by what its file holds, without the dates and the programs that it
names (`pdf.picture()`), so that one that was drawn again from the same data is the same.

**A picture that changed has no mark inside**, since it has colours of its own. This holds for a file and for one that is
drawn, as by TikZ. Both versions of it stand at the end. The old one cannot be drawn there, since its styles, macros and data
may be gone from the new document. So each version is compiled once more (`pictures.take()`): its pages are thrown away, and
each picture that is wanted is shipped as a page of its own size. In the text a bar stands in the margin, as high as the
picture. TeX writes where the picture is on the page, and draws the bar in the next run, so that it
takes no room and the size of the picture does not matter to it. A turned picture has no bar, since TeX tells its place as if
it were not turned. A deleted picture leaves some words in small type, with the page at the end. This costs up to three runs of
TeX, two of them at the same time as others.

**The numbers of the lines** are put on finished pages. SyncTeX tells the place of every box of the last run before the list,
and `ruler.py` takes the lines from it. Each numbered mark writes its place to the log, `TCAT`, and the first line that
reaches down to it is the one in the list. The last run, which adds the list, draws the numbers when it ships a page. So they
need no other run and move nothing. For this the run before it ends the text with `\clearpage` as well (`\TClist`, which the last run does not have), since a class
that balances the last two columns does it only at the end of the document. Where the pages of the PDF are not those that TeX
counted, as with four on one sheet, there are no numbers (`TCEND`), nor on a page where they would stand on other text or off
the paper. A box is entered when it is nearly as wide as the text or higher than 72pt, and is one line otherwise. So is what
is turned or scaled, since TeX tells the places in it as if it were not. A line that prints no letter has no number.

**A table** is one atom that holds the atoms inside it. It is known by its cells and rows, `&` and `\\` at the top level
of an environment that is no formula, and not by the name of the environment. `table.py` pairs the rows of two tables,
then their columns, and says whether the new table has a place for what the old one had. If so, the old value of a cell
stands small above the new one, a deleted row stands between the new ones, on its side of a line such as `\midrule`, and
the table is no wider than the wider of its two versions; a cell of `dcolumn` can be, since the two values are one box
there. Of a cell with more words the changed ones are stacked in the same way (`\TCswap`), and stand side by side in a
column that sets paragraphs. If the new table has no place, it has its changes in colour and the old one stands below
it, crossed out, or in a paragraph of its own when the two are too tall for a page or go over pages. This is so when a
column is gone, when more than a third of the rows were replaced by others, when the old values would make a table
higher than a page, and when a deleted row would move what is set by the number of a row, as `row{5}={yellow}` of
`tabularray` and `\multirow` are. The number of changed cells does not matter. The list has one entry for a table that
stands below, and one with the number of cells for a table with more than eight changed ones. A change around the cells
of a row that stayed, as a colour or the number of columns that a cell takes, is in `missing`. Old cells and old tables
give the counters back as they found them (`\TC@hold` in `marks.py`).

**An algorithm** is one atom that holds the atoms of its lines (`Marker.algorithm()`). With `algorithmic` and its successors a
command begins each line, and with `algorithm2e` `\;` ends it; `Reader.lines` says which. The commands of the first kind are a table,
with the macros of the document whose text begins with `\item`. The second kind is known by a `\;` outside of formulas, and there a
command that holds lines, or stands alone at the beginning of one, is a block. The lines are paired and marked as text is. A deleted line
begins as the package begins its own (`\TColdstep`, `\TColdend`) and has no number, so "line 5" still leads to its line. An added line such as `\If` has the
colour from its first word to its last, those that TeX prints for the command included: `\TCpush` and `\TCpop` set it without a
group, since the command can begin a block that ends lines later. When a line went that is more than text, the lines around it had
another meaning, so the old algorithm stands below the new one, crossed out, or as a paragraph of its own.

**Marks leave a line its breaks.** The line through deleted words is drawn by `\ULset` of `ulem`, since a class can make a box of
`\sout`. A paragraph gets more stretch, which TeX uses only where it finds no other way to set it. A deleted displayed formula that is
wider than the line is set as a paragraph, and made smaller only when it has no place to break. The heads and feet of pages print
the new title alone: with both, one change would stand on every page and be wider than some.

## Reader tables

The reader does not run TeX. Its knowledge of commands and environments is in the tables at the top of
`reader.py`: which environments are mathematics, which are compared whole, which commands take text, which hide their
argument from the reader, which take a length or a file name. `marks.py` holds the LaTeX side: the definitions of the
marks, all `\protected`, since classes expand their title blocks.

Chinese characters and Japanese kana are written without blanks between words, so each character is a word of its own
(`CJK`), and no blank is put beside deleted text there.

Three conventions have one definition each in `reader.py`, which the other modules use: where a comment begins
(`COMMENT`, with `without_comments()`), which commands are headings (`HEADINGS`), and how a letter with an accent is
written. `letters()` has one word for `Zo\"e`, `Zo\"{e}` and `Zoë`, and `spelled()` does it for a whole source. The
keys of the atoms and the checks that count words use them, and the source keeps what the author wrote. `\u{i}` and
`\u{\i}` stay two words, since the first prints a dot. `\i` by itself is a command, since documents give this name to
`\item`. TeX skips the blank behind `\o`, so pieces of a source are put together by `engine.side_by_side()` only. The
first two were written out in several places before, and the copies disagreed: a percent sign after `\\` was not a
comment in the patterns and was one in the scanners, and `\chapter` began a block for the list of changes and not for
the comparison.

A command at `\` is read by the first of fourteen forms that fits (`reader.FORMS`): `\begin`, a closing command, a
definition, a conditional, a command with arguments, and so on. Each form is a method that returns the position after
what it read, or 0 when the command is not of its kind. A command that is in no table is read by its looks: its
argument is running text when it holds several words with blanks between them, and one atom otherwise. The first
braced argument of an environment that is in no table is read the same way.

In a `beamer` document, and only there, an overlay specification such as `<3->` belongs to the command or the
`\begin{...}` before it, and the titles of frames and blocks are text. A slide that was deleted as a whole goes behind the one that it
would stand in, since the text of a slide has no other page to go on (`Marker.slides()`).

Source that the reader does not understand becomes a single character and never an error. A wrong reading therefore does not
fail. It gives a mark at a place where TeX does not accept one, the repair takes the mark out, and the paper still
passes with fewer marks. § *Lessons* has the case.

A new command is one entry in one table. When the entry repairs a reading that went wrong without an error, it gets a
test in `tests/test_reader.py` that names the reading and the paper where it was seen.

## Queries to TeX

Whether a command is defined depends on the class and the packages, which no table knows. `tex.undefined()` asks TeX:
one run of the new preamble tests every command that the old text uses and the new one does not.
The question includes a name that no document defines. If that name does not come back as undefined, the run failed
and its answer is not used.

Deleted text keeps its commands when the new document defines them. A command that only the old version defined, in its
source or in a style file of the author, gets its definition back, with those that it needs itself (`engine.meanings()`,
`engine.needed()`), as it is written there, when TeX has told that the new version has no such command: a macro can have
moved into a style file. Old macros that TeX does not take go out together, and the marks that need them go down
(`Repair.spares_macros()`). Of two definitions in the branches of a conditional the second one counts. A command that the new
version defines in another way prints in deleted text as it does now. With one whose name still stands in the new version,
but without a definition, the change is in the list only, since TeX is not asked for that name. Three kinds do not come back:
one of a package no longer loaded, one whose definition needs such a command, and one with an inner command (`@`), which can
need what is set around it. They are printed by their names, `\TCname{...}`. The old version did not print that, so the check
of the pages takes the mark out, and the change is in the list. A reference to a label of the old version prints the number
that the old `.aux` file had for it, under a key with the prefix `TCold:`. The link of the old number leads to where the new
version has that label, and is left out when it has none: the place that the old `.aux` file names is that of another
equation now.

## The repair

`repair.Repair.run()` compiles the marked file in each round and takes one step. The docstring of `repair.py` lists
the steps in their order. The last one, at the differences of the pages, is `pages.Pages.lower()`. It gets a function that compiles
the file with the marks as they are, and knows nothing else of the repair of errors. Three observations are behind the steps.

- An error names a line, and many edits can fail at once. At a new place the round runs the file to its end and lowers
  every edit around an error, not the first one only.
- An error can show far from its edit: in the table of contents, or in material that TeX stores and typesets later, as
  the authors are at `\maketitle`. Then no line helps, and `sift()` looks for the edits by trial. It takes out the ones
  next before the place, four times as many each time, until the error is gone, and puts them back by halves. A mark
  that does not bring the error comes back as it was, and one that does comes back at the first level that compiles.
- A trial stops at the end of the paragraph with the error, which makes it cheap, and an error further down does not count
  in it.
- Of a file that ends inside an argument TeX tells no place. `locate()` finds the paragraph by halves, with files that end
  earlier and earlier. Trials with all edits took more than 140 runs for one such error (2603.01463, 2026-12-29).

A wrong number is a fault like an error, with the place of its label. At a new place the last deletion before the label
goes out, and one that stays is sifted. Some numbers count pages, as that of `totpages` does, and marks add pages.
`tex.fixed_labels()` finds them by a trial and not by their looks: a number that is two more when the new version gets two
more pages in front is not held. The loop also marks a formula as a whole when its marked parts make it wider than the line.

When the rounds are used up, all edits are sifted against any fault at once. So only edits that fail go out, for one cause
or for many, and in the worst case every edit, when the file is the new source with the definitions and the list has every
change. `tests/test_build.py` runs the repair without rounds, without places, and with marks of which none compiles.

A first form of this took out a growing stretch of edits instead. It counted separate faults as one that stayed: on slides
with new columns in 28 frames all 353 marks went, where version 0.1.0 had kept 195 (review of 2026-12-27).

No step knows a class or a package. This form of the repair came from a paper with new front matter for `acmart`
(2603.01463). The other way was a table entry for each command of each class.

Since the sifting ends the repair for any input, a round costs time and nothing else. Each cause of an error that is
removed where it arises (in a table of the reader, in the definitions of the marks, by a fact asked of TeX) saves the
rounds for every paper that has it. In four of five papers with an error that had no place, the cause was a mark that did not
hold its argument: a percent sign in an address begins a comment there (`reader.has_percent()`), and a formula that ends in a
control blank lost the blank (`reader.trimmed()`). `bench/errors.py PAPER` shows the errors of the file with every mark at its full
level, each with the text around it, and is where such a cause is looked for.

## Checks

| check | what it would catch | where | TeX |
|---|---|---|---|
| With every edit out, the file is the new source and the definitions, byte for byte | an edit that altered the new source | `check.source_kept()`, in `tests/test_laws.py` and the evaluation | no |
| A formula marked in parts gives the old formula back, as a bag of symbols, when the added parts go and the deleted ones stay | a part marked on the wrong side, or lost | `check.undone()`, same places | no |
| The words of the new source, less the added, plus the deleted, are the words of the old source | text paired wrongly or dropped by the reader, a change that is neither marked nor listed, an old version read as empty | `check.unexplained()`, in every run | no |
| Few words are deleted and added again in one place, eight or more in a row | a comparison that marks what did not change, which every other check passes | `unchanged()` in `bench/evaluate.py` | no |
| Without the text in the colour of deletions, the marked PDF prints what the clean one prints, with the same signs in the same order | whatever gives no error and no wrong number: a setting without its effect, a mark printed by its name, a name printed the other way round | `proof.py`, in every run, and `pages.py` lowers the marks there | yes |
| The text in the colour of deletions is something that the old PDF prints | the source of a command that the new version does not have, an old formula with other macros | same places | yes |
| No text of the marked PDF runs off its page, and the list is there | a table off the page | `check.off_page()`, in every run | yes |
| The words of the PDFs of the two versions differ only in those that a mark, the list, or the references hold | a changed macro, an address that the class prints, a change that the reader did not see | `check.silent()`, in every run | yes |
| The lists of references have the same entries | a changed `.bib` file | `check.references()`, in every run | yes |
| Damaged sources are compared without an exception | a reader or engine that assumes well-formed input | `tests/test_laws.py` | no |
| Made-up lists of references hold the same rules, written down a second time | an entry of a type, or in a style, that no paper of the evaluation has | `tests/refs.py` | yes |
| A planted word is printed in the colour of its mark | a mark that compiles and prints nothing, or prints in black | `tests/made.py`, read back from the PDF with `mutool` | yes |
| The marked file compiles, every labelled number is that of the clean compile | the two conditions of a pass | `repair.py` during the run, `bench/evaluate.py` after it | yes |
| Marked passages of real papers are printed in their colour | the same as the planted words, on other people's classes | `bench/visible.py` | yes |
| The exit status, what is printed, and what each option passes on | an option without effect, an error that ends with status 0 | `tests/test_cli.py` | no |

Of these, only the second uses the pairing of the engine, and it takes from it only which old formula belongs to which
new one. The word count reads the sources with a few patterns of its own. From the reader it takes only where the body
and the title commands stand, the names of the commands whose arguments are not printed, and the one form of an
accent.

Those that run every time name no class and no package. A finding that no simpler mark repairs is no error: it is
printed on the command line and stands at the end of `changes.md`, and the exit status stays 0. `pdf.py` reads the PDFs
with the standard library, and only those that pdfTeX, LuaTeX and `xdvipdfmx` write. Not reported are a word that a line
breaks in another place, a hyphen at the end of a line, running heads and feet, the numbers of pages and lines, and text
that only stands at another place, such as a float or a footnote on another page.

Which mark is at a difference is read from the log: each mark writes its number and its place there (`\TCat`). A difference
whose own marks are out and that is still there can come from one near it, which `Pages.seek()` finds by halves. That takes
runs of TeX, so their number has a limit, and what is left is told. Each trial writes `marked.tex` with other marks, so the
loop ends only when the marks that are reported, those in the file that was compiled last and those of the last reading are the
same. Without the second the program reported marks that the file did not have, and without the third it told differences that
were mended.

A head or a foot stands outside the text body, whose limits TeX writes at each page (`files.TELL_LIMITS`), and at a height
that comes back on a third of the pages or more (`check.running()`). It takes both. By the heights alone captions, rows of a
long table and formulas were heads; by the limits alone an index that hangs out of the last line was part of a foot. Then text
was called missing, and marks went out that had no fault.

A line that runs off the page in the new version by itself is no fault of a mark, when a mark only moves it, as to the other
column: only a line that is wider than those of the new version is one, by what TeX says of overfull lines.

A command that prints nothing, as a setting, gives an empty box: TeX writes this into the log, and the next round has the
command without one, since its effect would end with the box.

The random tests take some fixed seeds and some new ones in each run. A test that fails says its seed, and `AMENDIFF_SEED`
repeats it.

`check.silent()` takes what is told from the pages: a word that `marked.pdf` prints in the colour of a mark. A first form
took it from the source of the marks, and called a marked `\cref` or macro unmarked, since these print other letters than
the source has (review of 2026-12-28). It says nothing of a change that prints the same words, such as another colour or
font, and it leaves Chinese and Japanese out, where a changed letter makes another word of the whole passage. Letters of
formulas and accents that a font draws by themselves can come out as words.

`tests/made.py` makes up papers from a seed: sections, theorems, displayed formulas of many kinds, tables, pictures
drawn in TeX, lists, footnotes, citations and macros of its own, under `article`, `amsart` or `report`. A second
version comes from a list of planted changes, each with a made-up word that occurs nowhere else. The tests that the
repository carries use only these papers. The papers of the evaluation belong to their authors and stay in `data/`,
which is not tracked.

## Verification of changes

```bash
python3 -m unittest discover -s tests        # the build tests need pdflatex, mutool, biber
python3 -m unittest tests.test_build.Tables  # one subject: Marks, Listed, Lines, Tables, Pictures, Files, Numbers or Repair
python3 tests/made.py 40                     # forty made-up papers through the whole tool
uvx ruff check . && uvx mypy                 # settings in pyproject.toml; both are to end without a finding
```

A rearrangement of the code changes no result. Take the fingerprints before and after it:

```bash
python3 bench/snapshot.py before
python3 bench/snapshot.py after
python3 bench/snapshot.py before after       # prints what differs, and exits with 1 if anything does
```

They cover the atoms of both versions, the edits with every level, what is listed, and the marked source with every
edit in and out, for each prepared paper and for forty made-up ones.

A change of behaviour is run on the papers and set against the run before it, paper by paper:

```bash
python3 bench/evaluate.py --save before
python3 bench/evaluate.py --against before
```

`--against` prints each paper that needs more than one further round, gives up more edits, leaves a further 0.3% of its
change or more unshown, or no longer passes, or is refused or crashes.

Each paper is unpacked again and marked in a new folder, as a document is on the command line, so two runs of the
same code give the same final files.

## Lessons

**The count of passes did not show a step back.** Reading `\x ... \endx` as an environment was added for `\proof ...
\endproof`. It also caught `\bibitem ... \endbibitem`, so marks went into the labels of a bibliography. For arXiv
2603.02117 the repair went from 2 rounds to 44 and gave up 113 edits where it had given up none. The paper still
passed, with 4.5% of its change not shown against a limit of 10%, and the total of passes did not move (run of
2026-12-27, kept outside git as `data/engine-guard-run.txt`). The fault was found by setting the rounds of each paper
beside those of the run before. `evaluate.py --against` does this, and `tests/test_reader.py` pins the reading.

**A check that reuses its folders tests the second run.** The evaluation had a mode that compiled in the folders of
the run before it. They held the table of contents of that run, and the pages in the list of changes came out right.
The command line worked in a new folder, where the run that finds the pages had the references of the clean version
and not its contents, set an empty table of contents, and counted every later page too low. It showed on 2026-12-27,
when all papers were prepared again from their archives: 10 of the 11 papers with a table of contents had other final
files, and a second run in the same folders gave the earlier ones back. The evaluation and the command line had each
put the steps together by themselves. Now both call `pipeline.py`, the evaluation has no such mode, and every run of
a job starts from the auxiliary files of the clean version (`tex.Tex.start()`; `NOT_CARRIED` names the kinds that stay).

**A search path does not reach a path that begins with `./`.** The first form of the work folder was an empty folder
with the folders of the two main files on TeX's search path. `\includegraphics{./pics/a.pdf}` is looked up from the
current folder and nowhere else, so the old version of 2603.03933 lost four pictures and two of its figures moved by
a page; a new version written this way would not have compiled at all. One paper of the first twenty showed it, by
two page numbers in its marked file (run of 2026-12-27). TeX now runs in the folder of the main file.

**A general step can make a special case slower.** The step for an error that comes a third time takes precedence
over the bisection. For an error whose place holds no edit, such as one in stored material that is typeset later, it
finds nothing to lower and the bisection starts late: 21 rounds in place of 9 for 2603.03933 in the same run. In
2603.01463 the 60 rounds were used up this way and every mark was lost. The two steps are one since version 0.1.1.

## Design decisions

- **Tables and looks, not an expansion of macros.** Expanding macros needs TeX itself, and its output no longer maps
  to positions of the source, which the invariant needs. The cost is the tables. § *Queries to TeX* is the way to
  shrink them: a fact that TeX can report in one run is not kept in a table.
- **Python with the standard library only.** The people who would use the tool have TeX and a Python, and nothing
  should have to be installed beside them. The comparison stays there, since TeX forgets blanks, comments and places when it
  reads a source. For what only TeX knows, its primitives and LaTeX3 may be asked. Lua may not be needed for anything, since
  only LuaLaTeX has it (decided 2026-12-28).
- **No precompiled preamble.** With pdfLaTeX a format took 0.6 seconds for a page in place of 2.2, but LuaLaTeX ends with a fatal
  error on one that loads OpenType fonts (tried 2026-12-29).
- **A word that both versions have is no change**, even alone between two long ones. Two paragraphs with little in common are the
  exception: they are not taken for versions of each other. Until 2026-12-30 one or two such words were marked with the changes
  around them. To cross out a sentence with few words left as a whole was tried on twenty sentences and not taken: it says that
  words changed which did not, and where it begins is not for the tool to decide. A lone comma can now part an old formula from
  its new form, so that both are marked whole: 5 of 224 formulas in the eight papers it was tried on.
- **Text that moved is deleted in one place and added in another.** A note such as "moved to page 12" would print what neither
  version has, and every word of the marked PDF is from one of the two (decided 2027-01-01). In 20 of the 71 papers whole
  sentences of 30 words or more in all stand unchanged in another place, 3.5% of all deleted words.
- **No answers to referees.** A comparison finds what changed. Which comment of a referee a change answers only the author knows,
  and to write it down is the work of a system for annotations (decided 2027-01-01). The list gives the page and the line of each
  change.
- **No code from latexdiff**, whose licence is GPL-3. amendiff has the MIT licence.
- **The engine of the document, not one of ours.** `tex.engine_of()` finds it: what the author names in the source, what
  wrote the `.log` beside it, the engine of the other version, what the packages need, in this order. The marks differ
  between engines in one place, the PDF operators of the wave (`\TC@pdf` in `marks.py`).
