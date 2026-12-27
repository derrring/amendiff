"""A version of a document that is a revision in git, written as git writes it: REVISION:PATH."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .reader import Failure


def git(*command: str, at: Path, index: Path | None = None) -> str:
    """What a git command prints. index: the index file to use in place of the one of the repository."""
    env = dict(os.environ, **({'GIT_INDEX_FILE': str(index)} if index else {}))
    try:
        run = subprocess.run(['git', *command], cwd=at, env=env, capture_output=True, text=True, errors='replace', check=False)
    except FileNotFoundError:
        raise Failure('git was not found') from None
    if run.returncode:
        raise Failure((run.stderr.strip().splitlines() or [f'git {command[0]} failed'])[0])
    return run.stdout


def fetch(version: str, to: Path) -> Path:
    """The main file of a version. A file is itself. REVISION:PATH is taken from the repository of the current folder:
    all files of that revision are written below `to`, since a document reads more than its main file. PATH counts from
    the current folder, or else, as in git, from the top of the repository. The repository is left as it is."""
    revision, colon, path = version.partition(':')
    if Path(version).exists() or not colon or not revision or not path:
        return Path(version)
    here = Path.cwd()
    try:
        top = Path(git('rev-parse', '--show-toplevel', at=here).strip())
    except Failure as e:
        raise Failure(f'{version}: no such file, and no revision either: {e}') from None
    try:
        commit = git('rev-parse', '--verify', '--quiet', '--end-of-options', f'{revision}^{{commit}}', at=here).strip()
    except Failure:
        raise Failure(f'{version}: no such file, and git has no revision {revision} here') from None
    files = set(git('ls-tree', '-r', '-z', '--name-only', '--full-tree', commit, at=here).split('\0'))
    below = os.path.relpath(Path(os.path.abspath(here / path)).resolve(), top.resolve())
    main = next((x for x in (below, os.path.normpath(path)) if x in files), None)
    if main is None:
        raise Failure(f'{version}: the revision has no file {path}')
    to.mkdir(parents=True)
    index = to.with_name(to.name + '.index')
    git('read-tree', commit, at=top, index=index)
    git('checkout-index', '--all', '--quiet', f'--prefix={to.resolve()}/', at=top, index=index)
    return to / main
