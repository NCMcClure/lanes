import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lanes  # noqa: E402

PLUGIN = ROOT / "plugin"


class Repo(unittest.TestCase):
    """The plugin as committed."""

    def test_lint_is_clean(self):
        self.assertEqual(lanes.lint(PLUGIN), [])

    def test_generated_files_are_current(self):
        self.assertEqual(lanes.check(PLUGIN), [])

    def test_every_pack_fits_the_budget_and_ends_with_its_marker(self):
        blocks = lanes.load_blocks(PLUGIN)
        for pack in lanes.load_packs(PLUGIN):
            text = lanes.compose(pack, blocks)
            self.assertLessEqual(len(text), lanes.INSTRUCTION_LIMIT, pack["id"])
            self.assertRegex(text.splitlines()[-1], rf"^\[lanes:{pack['id']} v\d+ [0-9a-f]{{8}}\]$")
            self.assertIn(f"`lanes:{pack['skill']}`", text)


class Scratch(unittest.TestCase):
    """Behaviour on a copy that the test then breaks."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.plugin = self.tmp / "plugin"
        shutil.copytree(PLUGIN, self.plugin)
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_compose_is_deterministic_and_tracks_the_text(self):
        blocks = lanes.load_blocks(self.plugin)
        pack = lanes.load_packs(self.plugin)[0]
        first = lanes.compose(pack, blocks)
        self.assertEqual(first, lanes.compose(pack, blocks))
        pack["_body"] += " More."
        self.assertNotEqual(first.splitlines()[-1], lanes.compose(pack, blocks).splitlines()[-1])

    def test_check_catches_a_hand_edit_and_build_repairs_it(self):
        target = self.plugin / "skills/setup/references/lanes/daily.md"
        target.write_text(target.read_text() + "edited\n")
        self.assertTrue(any("daily.md" in p for p in lanes.check(self.plugin)))
        lanes.build(self.plugin)
        self.assertEqual(lanes.check(self.plugin), [])

    def test_check_catches_a_changed_block(self):
        (self.plugin / "blocks/voice.md").write_text("Voice: terse.\n")
        self.assertTrue(lanes.check(self.plugin))

    def test_build_removes_a_retired_pack(self):
        shutil.rmtree(self.plugin / "lanes/inbox")
        self.assertTrue(any("no pack behind it" in p for p in lanes.check(self.plugin)))
        lanes.build(self.plugin)
        self.assertFalse((self.plugin / "skills/setup/references/lanes/inbox.md").exists())

    def test_lint_catches_an_unknown_block_capability_and_placeholder(self):
        toml = self.plugin / "lanes/daily/lane.toml"
        toml.write_text(toml.read_text().replace('"voice"', '"nope"').replace('needs = ["tasks"]', 'needs = ["telepathy"]'))
        body = self.plugin / "lanes/reflect/instructions.md"
        body.write_text(body.read_text() + "\nHello {{pet}}.\n")
        problems = "\n".join(lanes.lint(self.plugin))
        self.assertIn("unknown block(s) nope", problems)
        self.assertIn("`telepathy` is not in connectors.toml", problems)
        self.assertIn("unknown placeholder {{pet}}", problems)

    def test_lint_catches_an_over_budget_pack(self):
        body = self.plugin / "lanes/daily/instructions.md"
        body.write_text(body.read_text() + "\n" + "x" * lanes.INSTRUCTION_LIMIT)
        self.assertTrue(any("over the" in p for p in lanes.lint(self.plugin)))

    def test_lint_catches_private_data(self):
        (self.plugin / "skills/inbox/SKILL.md").write_text("Post to C0EXAMPLE99 on box.tail0abc12.ts.net.\n")   # privacy-scan: allow
        problems = "\n".join(lanes.lint(self.plugin))
        self.assertIn("chat workspace ID", problems)
        self.assertIn("private network name", problems)


if __name__ == "__main__":
    unittest.main()
