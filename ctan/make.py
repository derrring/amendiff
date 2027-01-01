"""Write amendiff.zip as CTAN takes it, into a folder outside this repository. Needs uv, zip and pdflatex.

    python3 ctan/make.py FOLDER

It stops when the manual or the man page has other options than the program, or names another version.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parent
LONG = r'(?<![\w-])--[a-z][a-z-]*'  # a long option


def run(*command: str | Path, cwd: Path) -> str:
    r = subprocess.run([str(x) for x in command], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', errors='replace', check=False)
    if r.returncode:
        raise SystemExit(f'{command[0]} failed:\n{r.stdout[-1500:]}{r.stderr[-1500:]}')
    return r.stdout


def check(package: Path, version: str) -> None:
    """The manual and the man page have the options of the program, and its version."""
    told = run(sys.executable, package / 'amendiff.py', '--help', cwd=package)
    options = set(re.findall(LONG, told[told.index('options:'):]))
    manual = (package / 'amendiff-doc.tex').read_text(encoding='utf-8')
    page = (package / 'amendiff.1').read_text(encoding='utf-8').replace('\\-', '-').replace('\\fB', ' ')
    for name, text, found in (('manual', manual, re.findall(r'\\DescribeOption\{(--[a-z-]+)\}', manual)),
                              ('man page', page, re.findall(LONG, page[page.index('.SH OPTIONS'):page.index('.SH EXIT')]))):
        if set(found) != options:
            raise SystemExit(f'the {name} and the program differ in {", ".join(sorted(set(found) ^ options))}')
        if not re.search(rf'(?<![\d.]){re.escape(version)}(?![\d.])', text):
            raise SystemExit(f'the {name} does not name version {version}')


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    out = Path(sys.argv[1]).resolve()
    if out.is_relative_to(REPOSITORY):
        raise SystemExit('the folder is to be outside the repository')
    out.mkdir(parents=True, exist_ok=True)
    found = re.search(r"__version__ = '([^']+)'", (REPOSITORY / 'amendiff' / '__init__.py').read_text(encoding='utf-8'))
    assert found
    with tempfile.TemporaryDirectory() as t:
        d, package = Path(t), Path(t) / 'amendiff'
        package.mkdir()
        run('uv', 'build', '--wheel', '-o', package, '.', cwd=REPOSITORY)
        (package / '.gitignore').unlink(missing_ok=True)  # which uv puts beside the wheel
        for name in ('README.md', 'amendiff.py', 'amendiff.1', 'amendiff-doc.tex'):
            shutil.copy(HERE / name, package)
        shutil.copy(REPOSITORY / 'LICENSE', package)
        for x in ('old', 'new'):
            shutil.copy(REPOSITORY / 'examples' / f'{x}.tex', package / f'amendiff-example-{x}.tex')
        check(package, found[1])
        run(sys.executable, package / 'amendiff.py', 'amendiff-example-old.tex', 'amendiff-example-new.tex', '-o', d / 'marked', cwd=package)
        shutil.copy(d / 'marked' / 'marked.pdf', package / 'amendiff-example.pdf')
        for _ in range(3):
            run('pdflatex', '-interaction=nonstopmode', '-halt-on-error', f'-output-directory={d}', 'amendiff-doc.tex', cwd=package)
        shutil.copy(d / 'amendiff-doc.pdf', package)
        (package / 'amendiff.py').chmod(0o755)
        run('zip', '-r', '-X', 'amendiff.zip', 'amendiff', cwd=d)
        shutil.copy(d / 'amendiff.zip', out)
        shutil.copy(package / 'amendiff-doc.pdf', out)
        print(f'amendiff {found[1]}:', *sorted(f.name for f in package.iterdir()), sep='\n  ')


main()
