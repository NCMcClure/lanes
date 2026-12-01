import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import privacy_scan  # noqa: E402


def kinds(text: str, terms=frozenset()) -> str:
    return "\n".join(what for _, what in privacy_scan.scan_text(text, set(terms)))


class PrivacyScan(unittest.TestCase):
    def test_shapes_that_must_never_ship(self):
        self.assertIn("home folder", kinds("see /home/" + "rosalind/notes"))
        self.assertIn("private network name", kinds("at box.tail0abc12.ts" + ".net"))
        self.assertIn("chat workspace ID", kinds("channel C0" + "EXAMPLE99"))
        self.assertIn("email address", kinds("write to rosalind@" + "franklin.name"))
        self.assertIn("Google API key", kinds("key=AIza" + "B" * 35))
        self.assertIn("private key", kinds("-----BEGIN OPENSSH " + "PRIVATE KEY-----"))

    def test_a_secret_is_not_repeated_in_the_report(self):
        self.assertNotIn("B" * 10, kinds("key=AIza" + "B" * 35))

    def test_ordinary_text_passes(self):
        text = ("Files live in knowledge/home/kettle.md and /home/user/notes. Write to sam@example.com or "
                "https://user:pw@intranet.example.org/page. A nickname is fine. Run npx shadcn@4.23.0 add.")
        self.assertEqual(kinds(text, {privacy_scan.term_hash("ni" + "ck")}), "")

    def test_listed_words_match_whole_words_in_any_case_and_stay_masked(self):
        terms = {privacy_scan.term_hash("rosalind")}
        found = kinds("Thanks, Rosalind!", terms)
        self.assertIn("listed private word", found)
        self.assertNotIn("osalind", found)

    def test_words_for_one_run_come_from_the_environment(self):
        os.environ["LANES_PRIVATE_TERMS"] = "franklin, crick"
        try:
            self.assertIn(privacy_scan.term_hash("crick"), privacy_scan.load_terms())
        finally:
            del os.environ["LANES_PRIVATE_TERMS"]

    def test_a_line_can_be_allowed(self):
        self.assertEqual(kinds("ssrf check for 100." + "64.0.1  # privacy-scan: allow"), "")
        self.assertIn("private network address", kinds("ssrf check for 100." + "64.0.1"))


if __name__ == "__main__":
    unittest.main()
