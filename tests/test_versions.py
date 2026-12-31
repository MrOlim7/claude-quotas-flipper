"""One release, one version number everywhere."""
import re
import unittest

from support import ROOT

from quotas import __version__


class VersionTests(unittest.TestCase):
    def find(self, path, pattern):
        found = re.findall(pattern, (ROOT / path).read_text())
        self.assertTrue(found, f"{pattern} is missing in {path}")
        return set(found)

    def test_every_part_has_the_same_version(self):
        self.assertEqual(self.find("devboard/src/main.cpp", r'kVersion\[\] = "([^"]+)"'), {__version__})
        self.assertEqual(self.find("relay/compose.yaml", r"RELAY_TAG:-([^}]+)}"), {__version__})
        self.assertEqual(self.find("CHANGELOG.md", r"## (\S+)")
                         & {__version__}, {__version__})
        short = __version__.rpartition(".")[0]
        self.assertEqual(self.find("flipper/application.fam", r'fap_version="([^"]+)"'), {short})
        self.assertIn(short, self.find("flipper/catalog/changelog.md", r"## Version (\S+)"))

    def test_the_tested_claude_code_is_the_default_one(self):
        versions = self.find("relay/Dockerfile", r"CLAUDE_CODE_VERSION=(\S+)")
        self.assertEqual(len(versions), 1)
        self.assertEqual(self.find("relay/compose.yaml", r"RELAY_CLAUDE_VERSION:-([^}]+)}"), versions)
        self.assertEqual(self.find("relay/.env.example", r"RELAY_CLAUDE_VERSION=(\S+)"), versions)


if __name__ == "__main__":
    unittest.main()
