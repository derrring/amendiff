"""Which file REVISION:PATH names. A wrong one is compared without an error.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff.git import fetch
from amendiff.reader import Failure


@unittest.skipUnless(shutil.which('git'), 'needs git')
class Revisions(unittest.TestCase):
    def test_a_path_counts_from_the_current_folder_in_the_revision(self) -> None:
        # Two documents of one name, one at the top and one in a folder, each with an older text in the first commit; and
        # a link that pointed to another file then than it does now.
        def git(*command: str) -> None:
            subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.org', *command], cwd=top, check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as t:
            top = Path(t) / 'repository'
            (top / 'talk').mkdir(parents=True)
            git('init', '-q')
            for age in ('old', 'new'):
                (top / 'main.tex').write_text(f'{age} paper', encoding='utf-8')
                (top / 'talk/main.tex').write_text(f'{age} talk', encoding='utf-8')
                (top / f'{age}.tex').write_text(f'{age} target', encoding='utf-8')
                (top / 'new.tex').write_text('new target', encoding='utf-8')
                (top / 'link.tex').unlink(missing_ok=True)
                (top / 'link.tex').symlink_to(f'{age}.tex')
                (top / 'away.tex').unlink(missing_ok=True)
                (top / 'away.tex').symlink_to(top / 'main.tex')
                git('add', '-A')
                git('commit', '-q', '-m', age)
            index = (top / '.git/index').read_bytes()
            with contextlib.chdir(top / 'talk'):
                found = [fetch(f'HEAD~1:{x}', Path(t) / str(n)).read_text(encoding='utf-8') for n, x in enumerate(('main.tex', '../main.tex', '../link.tex'))]
                # Not looked for at the top of the repository instead: that could be another document of the same name. And
                # an absolute link leads to the file as it is now.
                for n, x in enumerate(('link.tex', '../away.tex')):
                    with self.assertRaises(Failure):
                        fetch(f'HEAD~1:{x}', Path(t) / f'none{n}')
                with self.assertRaisesRegex(Failure, '^HEAD: a revision in git needs the name of the file too, as in HEAD:paper.tex$'):
                    fetch('HEAD', Path(t) / 'alone')
                self.assertEqual(fetch('none.tex', Path(t) / 'alone'), Path('none.tex'))  # told where the files are read
            self.assertEqual(found, ['old talk', 'old paper', 'old target'])
            self.assertEqual((top / '.git/index').read_bytes(), index)
            self.assertEqual((top / 'talk/main.tex').read_text(encoding='utf-8'), 'new talk')


if __name__ == '__main__':
    unittest.main()
