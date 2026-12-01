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

    def test_vocab_and_budget_reports_run(self):
        self.assertIsInstance(lanes.lint_vocabulary(PLUGIN), list)
        self.assertEqual(lanes.lint_budget(PLUGIN), [])

    def test_reference_files_carry_what_doctor_needs(self):
        blocks = lanes.load_blocks(PLUGIN)
        for pack in lanes.load_packs(PLUGIN):
            composed = lanes.compose(pack, blocks)
            ref = (PLUGIN / "skills/doctor/references/lanes" / f"{pack['id']}.md").read_text()
            self.assertIn(composed, ref)
            self.assertIn(f"**Current marker:** `{composed.splitlines()[-1]}`", ref)
            self.assertIn(f"**Room for `Yours:`:** {lanes.yours_room(composed)} characters", ref)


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

    def add(self, lane, top="", tables=""):
        toml = self.plugin / f"lanes/{lane}/lane.toml"
        text = toml.read_text()
        head, sep, tail = text.partition("\n[[")
        toml.write_text(f"{head}\n{top}\n{sep}{tail}\n{tables}\n")

    def plain(self, pid, icons=("newspaper",), color="red"):
        """Reset a pack to the bare required keys, so a test owns every optional one it adds."""
        import json
        import tomllib
        toml = self.plugin / f"lanes/{pid}/lane.toml"
        old = tomllib.loads(toml.read_text())
        keep = {k: old[k] for k in ("id", "name", "version", "summary", "group", "skill", "needs")}
        keep.update(color=color, icons=list(icons), optional=[])
        lines = [f"{k} = {json.dumps(v)}" for k, v in keep.items()]
        lines.append('blocks = ["voice", "untrusted", "confirm", "firstline", "lane"]')
        toml.write_text("\n".join(lines) + '\n\n[[routine]]\nname = "Check"\nwhen = "daily"\nprompt = "Check."\n')

    def test_new_keys_render_into_the_reference_file(self):
        self.plain("media")
        self.add("media",
                 top='tier = "core"\ndomains = ["image.tmdb.org", "{{hub}}"]\n'
                     'blocks = ["voice", "untrusted", "confirm", "reactions", "firstline", "lane"]',
                 tables='[reactions]\non = "a pick"\nthumbs_up = "Request it on their server"\nheart = "Seen and loved, more like this"\n'
                        'thumbs_down = "Not for me"\nquestion = "Tell me more"\nexclaim = "Remind me tonight"\n\n'
                        '[[interview]]\nask = "Films, series, or both?"\ndefault = "Both"\nkey = "kinds"\n\n'
                        '[[page]]\nname = "Up next"\nshows = "Picks and what is ready to watch"\nrefresh = "every evening"\npin = true\n')
        toml = (self.plugin / "lanes/media/lane.toml")
        toml.write_text(toml.read_text().replace('blocks = ["voice", "untrusted", "confirm", "firstline", "lane"]\n', "", 1))
        self.assertEqual(lanes.lint(self.plugin), [])
        lanes.build(self.plugin)
        ref = (self.plugin / "skills/setup/references/lanes/media.md").read_text()
        self.assertIn("**Tier:** core", ref)
        self.assertIn("`image.tmdb.org`, the person's hub host", ref)
        self.assertIn("**Ask (`kinds`):** Films, series, or both? **Default:** Both", ref)
        self.assertIn("**Name:** Up next", ref)
        self.assertIn("**Pin:** yes", ref)
        self.assertIn("Reactions on a pick: 👍 request it on their server; ❤️ seen and loved, more like this; "
                      "👎 not for me; ❓ tell me more; ‼️ remind me tonight.\nA reaction brings only the id", ref)
        composed = lanes.compose(next(p for p in lanes.load_packs(self.plugin) if p["id"] == "media"), lanes.load_blocks(self.plugin))
        self.assertNotIn("Films, series", composed)    # interview and page stay out of the channel text
        self.assertNotIn("Up next", composed)
        catalog = (self.plugin / "skills/setup/references/catalog.md").read_text()
        rows = [l for l in catalog.splitlines() if l.startswith("| ") and "`" in l]
        tiers = ["core" if "| core |" in r else "extra" for r in rows]
        self.assertIn("core", next(r for r in rows if "`media`" in r))
        self.assertEqual(tiers, sorted(tiers))          # core lanes are listed first

    def test_lint_catches_bad_new_keys(self):
        self.plain("news")
        self.add("news", top='tier = "gold"\ndomains = ["https://example.com/feed", "example.com", "{{hub}}"]',
                 tables='[reactions]\nthumbs_up = "' + "x" * 61 + '"\nfire = "Hot"\n\n'
                        + '[[interview]]\nask = "Q?"\n\n' * 6
                        + '[[page]]\nname = "A"\nshows = "B"\nrefresh = "daily"\n\n[[page]]\nname = "C"\n')
        problems = "\n".join(lanes.lint(self.plugin))
        self.assertIn("tier `gold`", problems)
        self.assertIn("domain `https://example.com/feed`", problems)
        self.assertNotIn("domain `example.com`", problems)
        self.assertNotIn("domain `{{hub}}`", problems)
        self.assertIn("reaction `thumbs_up` is 61 chars", problems)
        self.assertIn("reaction `fire` is not one of", problems)
        self.assertIn("does not list the `reactions` block", problems)
        self.assertIn("6 interview questions", problems)
        self.assertIn("an interview entry lacks `default`", problems)
        self.assertIn("2 pages, at most 1", problems)
        self.assertIn("the page lacks `shows`", problems)

    def test_lint_catches_reactions_block_without_table(self):
        self.plain("news")
        toml = self.plugin / "lanes/news/lane.toml"
        toml.write_text(toml.read_text().replace('"lane"]', '"lane", "reactions"]'))
        self.assertTrue(any("no [reactions] table" in p for p in lanes.lint(self.plugin)))

    def test_vocabulary_report(self):
        toml = self.plugin / "lanes/reflect/lane.toml"
        text = toml.read_text()
        old_color = next(l for l in text.splitlines() if l.startswith("color"))
        old_icons = next(l for l in text.splitlines() if l.startswith("icons"))
        toml.write_text(text.replace(old_color, 'color = "matcha"').replace(old_icons, 'icons = ["sprout"]'))
        self.plain("news")
        news = self.plugin / "lanes/news/lane.toml"
        news.write_text(news.read_text().replace('color = "red"', 'color = "sky"'))
        notes = lanes.lint_vocabulary(self.plugin)
        self.assertFalse([n for n in notes if n.startswith("reflect:")])
        self.assertIn("news: icon `newspaper` is not one of Duet's icons", notes)
        self.assertNotIn("news: color", "\n".join(notes))
        self.assertEqual(lanes.lint(self.plugin), [])     # not a lint failure
        lanes.build(self.plugin)
        ref = (self.plugin / "skills/setup/references/lanes/reflect.md").read_text()
        self.assertIn("**Icon:** `sprout`", ref)
        self.assertIn("**Color:** `matcha`", ref)

    def test_budget_report(self):
        body = self.plugin / "lanes/daily/instructions.md"
        text = body.read_text()
        composed = lanes.compose(next(p for p in lanes.load_packs(self.plugin) if p["id"] == "daily"), lanes.load_blocks(self.plugin))
        pad = lanes.yours_room(composed) - lanes.YOURS_MIN + 9   # plus one newline
        body.write_text(text.rstrip() + "\n" + "y" * pad + "\n")
        notes = lanes.lint_budget(self.plugin)
        self.assertEqual(len(notes), 1)
        self.assertIn("daily:", notes[0])
        self.assertIn("leaving 240 for Yours:", notes[0])
        self.assertFalse(any("daily" in p for p in lanes.lint(self.plugin)))   # still under 2,000: not a failure

    def test_lint_catches_private_data(self):
        (self.plugin / "skills/inbox/SKILL.md").write_text("Post to C0EXAMPLE99 on box.tail0abc12.ts.net.\n")   # privacy-scan: allow
        problems = "\n".join(lanes.lint(self.plugin))
        self.assertIn("chat workspace ID", problems)
        self.assertIn("private network name", problems)


class Instructions(unittest.TestCase):
    """The marker contract: fixed part, optional Yours: section, marker last."""

    def setUp(self):
        self.blocks = lanes.load_blocks(PLUGIN)
        self.pack = next(p for p in lanes.load_packs(PLUGIN) if p["id"] == "news")
        self.composed = lanes.compose(self.pack, self.blocks)

    def verify(self, text):
        return lanes.verify(text, self.pack, self.blocks)

    def test_split_without_and_with_yours(self):
        fixed, yours, mark = lanes.split_instructions(self.composed)
        self.assertEqual(yours, "")
        self.assertEqual(mark, self.composed.splitlines()[-1])
        self.assertEqual(f"{fixed}\n\n{mark}", self.composed)
        text = lanes.with_yours(self.composed, "- Tech and science only.\n- Five items.")
        self.assertEqual(lanes.split_instructions(text), (fixed, "- Tech and science only.\n- Five items.", mark))
        self.assertEqual(lanes.split_instructions("no marker here"), ("no marker here", "", ""))

    def test_with_yours_inserts_replaces_and_removes(self):
        once = lanes.with_yours(self.composed, "- Five items.")
        self.assertTrue(once.endswith("\n\nYours:\n- Five items.\n\n" + self.composed.splitlines()[-1]))
        twice = lanes.with_yours(once, "Yours:\n- Three items.")
        self.assertNotIn("Five", twice)
        self.assertEqual(twice.count("Yours:"), 1)
        self.assertEqual(twice.splitlines()[-1], self.composed.splitlines()[-1])
        self.assertEqual(lanes.with_yours(twice, "  "), self.composed)

    def test_hash_ignores_yours_and_whitespace(self):
        fixed, _, mark = lanes.split_instructions(self.composed)
        self.assertEqual(lanes.marker("news", 1, fixed + "  \n\n\n"), lanes.marker("news", 1, fixed))
        self.assertEqual(lanes.marker("news", 1, fixed.replace("\n", "\r\n")), lanes.marker("news", 1, fixed))
        self.assertNotEqual(lanes.marker("news", 1, fixed + " More."), lanes.marker("news", 1, fixed))
        self.assertEqual(lanes.with_yours(self.composed, "- Mine.").splitlines()[-1], mark)

    def test_room_for_yours(self):
        room = lanes.yours_room(self.composed)
        fits = lanes.with_yours(self.composed, "x" * room)
        self.assertEqual(lanes.size(fits), lanes.INSTRUCTION_LIMIT)
        self.assertEqual(lanes.size("👍"), 2)

    def test_verify_ok_with_placeholders_filled_and_yours(self):
        self.assertEqual(self.verify(self.composed), "ok")
        filled = self.composed.replace("{{user}}", "Sam")
        self.assertEqual(self.verify(filled), "ok")
        self.assertEqual(self.verify(lanes.with_yours(filled, "- Only tech.")), "ok")
        self.assertEqual(self.verify(filled.replace("\n", "\r\n") + "\n  \n"), "ok")

    def test_verify_edited(self):
        edited = self.composed.replace("Never repeat an item", "Repeat items whenever")
        self.assertEqual(self.verify(edited), "edited")
        tuned = edited.replace("]", " +tuned]")
        self.assertEqual(self.verify(tuned), "edited")

    def test_verify_outdated(self):
        older = dict(self.pack, version=0, _body=self.pack["_body"] + " Old rule.")
        self.assertEqual(self.verify(lanes.compose(older, self.blocks)), "outdated")
        same_version_older_build = dict(self.pack, _body=self.pack["_body"] + " Old rule.")
        self.assertEqual(self.verify(lanes.compose(same_version_older_build, self.blocks)), "outdated")

    def test_verify_missing_and_cut(self):
        self.assertEqual(self.verify(""), "missing")
        self.assertEqual(self.verify("Be nice. Answer questions about cooking."), "missing")
        other = next(p for p in lanes.load_packs(PLUGIN) if p["id"] == "daily")
        self.assertEqual(self.verify(lanes.compose(other, self.blocks)), "missing")
        filled = self.composed.replace("{{user}}", "Sam")
        self.assertEqual(self.verify(filled[: len(filled) // 2]), "cut")
        self.assertEqual(self.verify(filled[:-10]), "cut")           # part of the marker survived
        self.assertEqual(self.verify(filled.rsplit("\n", 1)[0]), "cut")  # marker line lost
        yours = lanes.with_yours(filled, "- Only tech.")
        self.assertEqual(self.verify(yours.rsplit("\n", 1)[0]), "cut")
        self.assertEqual(self.verify("x" * lanes.INSTRUCTION_LIMIT), "cut")


if __name__ == "__main__":
    unittest.main()
