"""A release must not silently undo changes already merged to main."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from publishing import publish_release as publisher


class OverwriteGuardTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.repo, self.build = Path(folder.name)/'repo', Path(folder.name)/'build'
        self.repo.mkdir(); self.build.mkdir()
        self.git('init', '-q')
        self.commit(**{'app.py': 'one', 'old.py': 'x', 'version.json': '1'})
        self.git('tag', 'v1.0.2')

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c', 'user.email=t@example.com',
                        '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True)

    def commit(self, **files):
        for name, text in files.items(): (self.repo/name).write_text(text)
        self.git('add', '-A'); self.git('commit', '-qm', 'x')

    def check(self, **built):
        for name, text in built.items(): (self.build/name).write_text(text)
        return publisher.at_risk(self.repo, self.build, built)

    def test_new_work_on_development_is_allowed(self):
        self.assertEqual(self.check(**{'app.py': 'two', 'old.py': 'x', 'version.json': '2'}), [])

    def test_merged_changes_missing_from_development_are_reported(self):
        self.commit(**{'app.py': 'fixed', 'new.py': 'y', 'README.md': 'docs'})
        self.assertEqual(self.check(**{'app.py': 'one', 'old.py': 'x'}), ['app.py', 'new.py'])

    def test_development_matching_main_is_allowed(self):
        self.commit(**{'app.py': 'fixed'})
        self.assertEqual(self.check(**{'app.py': 'fixed', 'old.py': 'x'}), [])

    def test_file_deleted_on_main_is_not_brought_back(self):
        (self.repo/'old.py').unlink(); self.commit()
        self.assertEqual(self.check(**{'app.py': 'one', 'old.py': 'x'}), ['old.py'])


if __name__ == '__main__': unittest.main()
