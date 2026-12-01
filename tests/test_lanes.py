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

    def test_every_real_pack_composes_to_card_clean_text_unfilled_and_filled(self):
        blocks = lanes.load_blocks(PLUGIN)
        for pack in lanes.load_packs(PLUGIN):
            text = lanes.compose(pack, blocks)
            self.assertEqual(lanes.generated_problems(text), [], pack["id"])
            self.assertEqual(lanes.generated_problems(lanes.fill(text)), [], pack["id"])
            self.assertEqual(lanes.card_safe(text), text, pack["id"])

    def test_vocab_report_runs(self):
        self.assertIsInstance(lanes.lint_vocabulary(PLUGIN), list)

    def test_budget_is_clean(self):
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

    def lint_of(self, *pids):
        """Lint problems of the packs this test owns; the real packs may have their own."""
        return [p for p in lanes.lint(self.plugin) if p.split(":")[0].split(" (")[0] in pids]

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
        (self.plugin / "lanes/media/instructions.md").write_text("You suggest films and series to {{user}}.\n")
        self.assertEqual(self.lint_of("media"), [])
        lanes.build(self.plugin)
        ref = (self.plugin / "skills/setup/references/lanes/media.md").read_text()
        self.assertIn("**Tier:** core", ref)
        self.assertIn("`image.tmdb.org`, the person's hub host", ref)
        self.assertIn("**Ask (`kinds`):** Films, series, or both? **Default:** Both", ref)
        self.assertIn("**Name:** Up next", ref)
        self.assertIn("**Pin:** yes", ref)
        line = ("Reactions on a pick: thumbs-up: request it on their server; heart: seen and loved, more like this; "
                "thumbs-down: not for me; question mark: tell me more; double exclamation: remind me tonight.")
        self.assertIn(line + "\nA reaction arrives as the emoji named above", ref)
        self.assertIn("- 👍 **thumbs-up:** Request it on their server", ref)   # the reference may show the emoji
        composed = lanes.compose(next(p for p in lanes.load_packs(self.plugin) if p["id"] == "media"), lanes.load_blocks(self.plugin))
        self.assertNotIn("Films, series", composed)    # interview and page stay out of the channel text
        self.assertNotIn("Up next", composed)
        self.assertIn(line, composed)
        self.assertTrue(line.isascii())
        self.assertEqual(lanes.generated_problems(composed), [])
        self.assertEqual(lanes.card_safe(composed), composed)   # marker and all pass through unchanged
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
        self.assertEqual(self.lint_of("news", "reflect"), [])     # not a lint failure
        lanes.build(self.plugin)
        ref = (self.plugin / "skills/setup/references/lanes/reflect.md").read_text()
        self.assertIn("**Icon:** `sprout`", ref)
        self.assertIn("**Color:** `matcha`", ref)

    def pad_news(self, room_left):
        """The plain news fixture with its body padded so `room_left` stays free for `Yours:`, unfilled."""
        self.plain("news")
        news = lambda: next(p for p in lanes.load_packs(self.plugin) if p["id"] == "news")
        composed = lanes.compose(news(), lanes.load_blocks(self.plugin))
        body = self.plugin / "lanes/news/instructions.md"
        pad = lanes.yours_room(composed) - room_left - 1   # minus one for the newline
        body.write_text(body.read_text().rstrip() + "\n" + "y" * pad + "\n")
        composed = lanes.compose(news(), lanes.load_blocks(self.plugin))
        self.assertEqual(lanes.yours_room(composed), room_left)
        return composed

    def test_budget_report(self):
        self.pad_news(240)
        notes = lanes.lint_budget(self.plugin)
        news = [n for n in notes if n.startswith("news:")]
        self.assertEqual(len(news), 1)
        self.assertIn("leaving 240 for Yours:", news[0])

    def test_lint_fails_a_pack_over_the_floor_only_when_filled(self):
        composed = self.pad_news(lanes.YOURS_MIN)   # exactly at the floor, unfilled
        filled = lanes.fill(composed)
        self.assertLess(lanes.yours_room(filled), lanes.YOURS_MIN)
        self.assertEqual(lanes.generated_problems(composed), [])
        problems = self.lint_of("news")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("news: filled with sample values", problems[0])
        self.assertIn(f"leaving {lanes.yours_room(filled)} for Yours:", problems[0])

    def test_lint_catches_card_rules_in_a_pack_and_a_block(self):
        self.plain("news")
        body = self.plugin / "lanes/news/instructions.md"
        body.write_text(body.read_text() + "\nSay <title> \u2764\ufe0f\tthen [a]:b, caf\u00e9.\n")
        (self.plugin / "blocks/report.md").write_text("Reports: <verdict> \u00b7 done.\n")   # used by no fixture
        problems = "\n".join(self.lint_of("news", "blocks/report.md"))
        for needle in ("`<title>`", "U+FE0F VARIATION SELECTOR-16", "a tab", "`]:`", "non-ASCII", "`\u00e9`"):
            self.assertIn(needle, problems)
        self.assertIn("blocks/report.md: Line 1: `<verdict>`", problems)
        self.assertIn("`\u00b7` (U+00B7 MIDDLE DOT)", problems)

    def test_card_rules_reference_is_generated_identical_and_checked(self):
        lanes.build(self.plugin)
        texts = {s: (self.plugin / "skills" / s / "references/card-rules.md").read_text() for s in lanes.CARD_SKILLS}
        self.assertEqual(set(lanes.CARD_SKILLS), {"lane-start", "tune-lane", "add-lane", "doctor"})
        self.assertEqual(len(set(texts.values())), 1)
        text = texts["doctor"]
        self.assertEqual(text, lanes.render_card_rules())
        self.assertLess(len(text.splitlines()), 60)
        for needle in ("1,999 at most", "under 2,000", "at most three tries", "\u2764\ufe0f heart", "`{words}`"):
            self.assertIn(needle, text)
        self.assertFalse((self.plugin / "skills/tune-lane/references/catalog.md").exists())   # no catalog there
        target = self.plugin / "skills/tune-lane/references/card-rules.md"
        target.write_text(text + "edited\n")
        self.assertIn("skills/tune-lane/references/card-rules.md: stale or hand-edited, run build", lanes.check(self.plugin))
        target.unlink()
        self.assertIn("skills/tune-lane/references/card-rules.md: missing, run build", lanes.check(self.plugin))

    def test_lint_catches_private_data(self):
        (self.plugin / "skills/inbox/SKILL.md").write_text("Post to C0EXAMPLE99 on box.tail0abc12.ts.net.\n")   # privacy-scan: allow
        problems = "\n".join(lanes.lint(self.plugin))
        self.assertIn("chat workspace ID", problems)
        self.assertIn("private network name", problems)


FAMILY = "\U0001F468\u200d\U0001F469\u200d\U0001F467"   # man ZWJ woman ZWJ girl
KEYCAP = "1\ufe0f\u20e3"


class Card(unittest.TestCase):
    """The rules the instructions card refuses text on, and the mechanical repairs."""

    def rules(self, text):
        return lanes.card_problems(text)

    def test_limit_is_under_2000(self):
        self.assertEqual(lanes.INSTRUCTION_LIMIT, 1999)

    def test_clean_text_passes(self):
        self.assertEqual(self.rules("Plain text.\n- A line: with {braces} and [a] b.\nx < 3 and 4 > 2."), [])

    def test_each_rule_alone(self):
        cases = {
            "`<what>`": "Line one.\nDo <what> now.",
            "invisible": "Ok\u200bnow.",
            "a tab": "One\ttwo.",
            "`][`": "See [a][b].",
            "over the 1999 limit": "x" * 2000,
        }
        for needle, text in cases.items():
            problems = self.rules(text)
            self.assertEqual(len(problems), 1, (needle, problems))
            self.assertIn(needle, problems[0])
        self.assertIn("Line 2", self.rules("Line one.\nDo <what> now.")[0])
        self.assertIn("`]:`", self.rules("[a]: b")[0])
        self.assertIn("`</`", self.rules("an </ end")[0])
        self.assertEqual(self.rules("x" * 1999), [])
        self.assertEqual(len(self.rules("\U0001F44D" * 1000)), 1)   # UTF-16: 2,000 units

    def test_invisible_code_points_by_property(self):
        for text, code in [(FAMILY, "U+200D"), (KEYCAP, "U+20E3"), ("\u270c\ufe0e", "U+FE0E"),
                           ("abc\u200fdef", "U+200F"), ("co\u00adop", "U+00AD"), ("\ufeffhi", "U+FEFF"),
                           ("a\u2066b\u2069", "U+2066"), ("flag\U000E0067", "U+E0067"),
                           ("\U0001F44D\U0001F3FD", "U+1F3FD"), ("bell\x07", "U+0007"), ("a\x85b", "U+0085"),
                           ("a\U000E0100b", "U+E0100"), ("a\u2028b", "U+2028")]:
            problems = self.rules(text)
            self.assertEqual(len(problems), 1, (text, problems))
            self.assertIn(code, problems[0])
            self.assertIn("invisible", problems[0])

    def test_plain_emoji_and_accents_pass_the_card_but_not_generated_text(self):
        # Decision: the card rule is about invisible code points, so a person's `Yours:` lines may
        # hold names, other languages and a plain emoji; generated text must be printable ASCII.
        for text in ("Zo\u00eb and Jos\u00e9 like caf\u00e9s.", "Nice \U0001F44D", "\u201cquoted\u201d"):
            self.assertEqual(self.rules(text), [], text)
            strict = lanes.generated_problems(text)
            self.assertEqual(len(strict), 1, text)
            self.assertIn("non-ASCII", strict[0])
        self.assertEqual(lanes.generated_problems("Plain {words}.\n"), [])
        self.assertEqual(len(lanes.generated_problems("x\u200by")), 1)   # invisible: one sentence, not two

    def test_card_safe_repairs(self):
        cases = {
            "For you: <what to do> \u00b7 done when: </done>": "For you: {what to do} \u00b7 done when: {done}",
            "a<b": "a< b",
            "end </": "end < /",
            "x < 3": "x < 3",
            "One\ttwo": "One two",
            "Ok\u200bnow\u00ad.": "Oknow.",
            "Win \u203c\ufe0f": "Win double exclamation",
            "ok\U0001F44Dfine": "ok thumbs-up fine",
            "\u2764\ufe0f \U0001F44E \U0001F602 \u2753 \u203c": "heart thumbs-down laughing question mark double exclamation",
            "\U0001F44D\U0001F3FD": "thumbs-up",
            "[a][b] and [c]: d": "[a] [b] and [c] : d",
            "a\r\nb\rc": "a\nb\nc",
            "<a\u200b<b>": "< a{b}",
        }
        for raw, want in cases.items():
            self.assertEqual(lanes.card_safe(raw), want, raw)

    def test_card_safe_is_idempotent_and_leaves_only_length(self):
        nasty = (f"Hi <name>,\tsee [x][y] and [z]: {FAMILY} {KEYCAP} \u270c\ufe0e \u200f\u00ad <b>bold</b> a<b "
                 "\u2764\ufe0f\u203c\ufe0f\U0001F44D\U0001F3FB caf\u00e9\x07\r\n" + "y" * 2000)
        once = lanes.card_safe(nasty)
        self.assertEqual(lanes.card_safe(once), once)
        problems = lanes.card_problems(once)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("over the 1999 limit", problems[0])
        self.assertGreaterEqual(len(once), 2000)   # never shortened

    def test_card_safe_keeps_markers(self):
        for mark in ("[lanes:news v3 0123abcd]", "[lanes:home-2 v12 deadbeef +tuned]"):
            self.assertEqual(lanes.card_safe(mark), mark)
            self.assertEqual(lanes.card_problems(mark), [])

    def test_reactions_render_in_ascii_words(self):
        block = lanes.load_blocks(PLUGIN)["reactions"]
        self.assertTrue(block.isascii())
        pack = {"reactions": {"on": "a kickoff item", "thumbs_up": "Done", "exclaim": "Make it today's must-do"}}
        text = lanes.render_reactions(pack, block)
        self.assertTrue(text.startswith("Reactions on a kickoff item: thumbs-up: done; "
                                        "double exclamation: make it today's must-do.\nA reaction arrives as the emoji"))
        self.assertTrue(text.isascii())
        self.assertEqual(lanes.generated_problems(text), [])

    def test_blocks_are_card_clean_ascii(self):
        for name, text in lanes.load_blocks(PLUGIN).items():
            self.assertEqual(lanes.generated_problems(text), [], name)
        asks = lanes.load_blocks(PLUGIN)["asks"]
        self.assertIn("`For you: {what to do}; done when: {what will show it is done}`", asks)
        self.assertEqual(set(lanes.PLACEHOLDER_RE.findall(asks)), {"{{user}}"})   # single braces are not placeholders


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
