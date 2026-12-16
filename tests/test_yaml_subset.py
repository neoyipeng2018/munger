"""The YAML-subset reader (rig/yaml_subset.py): what it accepts and what it refuses."""

import textwrap
import unittest

import support  # noqa: F401  (puts the repo root on sys.path)
from rig.yaml_subset import YamlSubsetError, dumps, load, loads


def y(text):
    return loads(textwrap.dedent(text))


class Mappings(unittest.TestCase):
    def test_flat_mapping_with_typed_plain_scalars(self):
        self.assertEqual(
            y("""
              company: Example Lighting AB
              as_of: 2011-06-30
              currency: SEK
              price: "82.50"
              shares_in_issue: 4000000
              ceiling: 0.85
              alpha: .05
              lift: -3
              locked: true
              tag: false
              note: null
              other: ~
            """),
            {
                "company": "Example Lighting AB",
                "as_of": "2011-06-30",
                "currency": "SEK",
                "price": "82.50",
                "shares_in_issue": 4000000,
                "ceiling": 0.85,
                "alpha": 0.05,
                "lift": -3,
                "locked": True,
                "tag": False,
                "note": None,
                "other": None,
            },
        )

    def test_nested_mapping(self):
        self.assertEqual(
            y("""
              rule:
                ceiling: 0.85
                power:
                  target: 0.7
              n: 10
            """),
            {"rule": {"ceiling": 0.85, "power": {"target": 0.7}}, "n": 10},
        )

    def test_key_without_value_is_null(self):
        self.assertEqual(y("a:\nb: 1\n"), {"a": None, "b": 1})

    def test_keys_are_always_strings(self):
        self.assertEqual(y("2019: x\ntrue: y\n"), {"2019": "x", "true": "y"})

    def test_quoted_keys(self):
        self.assertEqual(y("'a: b': 1\n\"c#d\": 2\n"), {"a: b": 1, "c#d": 2})

    def test_insertion_order_is_kept(self):
        self.assertEqual(list(y("z: 1\na: 2\nm: 3\n")), ["z", "a", "m"])

    def test_empty_document_is_none(self):
        self.assertIsNone(loads(""))
        self.assertIsNone(loads("# only a comment\n\n"))


class Lists(unittest.TestCase):
    def test_list_of_scalars_indented_and_compact(self):
        self.assertEqual(
            y("""
              indented:
                - buy
                - pass
              compact:
              - too_hard
              - 3
            """),
            {"indented": ["buy", "pass"], "compact": ["too_hard", 3]},
        )

    def test_top_level_list(self):
        self.assertEqual(y("- a\n- 'b'\n"), ["a", "b"])

    def test_list_of_mappings(self):
        self.assertEqual(
            y("""
              reports:
                - file: 01_results.md
                  sensor: "Printed in Testtown"
                - file: 02_annual.md
                  sensor: 'Registered office: 1 Example Road'
                  extra:
                    nested: 1
              hiding_report: 02_annual.md
            """),
            {
                "reports": [
                    {"file": "01_results.md", "sensor": "Printed in Testtown"},
                    {
                        "file": "02_annual.md",
                        "sensor": "Registered office: 1 Example Road",
                        "extra": {"nested": 1},
                    },
                ],
                "hiding_report": "02_annual.md",
            },
        )

    def test_list_item_mapping_on_following_lines(self):
        self.assertEqual(y("-\n  a: 1\n  b: 2\n- c: 3\n"), [{"a": 1, "b": 2}, {"c": 3}])

    def test_list_item_with_nested_list_value(self):
        self.assertEqual(
            y("""
              - id: C01
                runs:
                  - r1
                  - r2
            """),
            [{"id": "C01", "runs": ["r1", "r2"]}],
        )


class Quoting(unittest.TestCase):
    def test_quoted_values_with_colon_apostrophe_ampersand_hash(self):
        self.assertEqual(
            y("""
              a: "Ref: 12/34 & Co. #7"
              b: 'Smith & Sons'' annual report: page #3'
              c: "it's"
              d: '#not a comment'
              e: "a: b # c"  # but this is a comment
              f: 'x''y'
            """),
            {
                "a": "Ref: 12/34 & Co. #7",
                "b": "Smith & Sons' annual report: page #3",
                "c": "it's",
                "d": "#not a comment",
                "e": "a: b # c",
                "f": "x'y",
            },
        )

    def test_plain_scalars_may_contain_apostrophe_ampersand_and_inner_hash(self):
        self.assertEqual(
            y("a: Smith & Sons' report\nb: issue#7\nc: x:y\nd: plain # comment\n"),
            {"a": "Smith & Sons' report", "b": "issue#7", "c": "x:y", "d": "plain"},
        )

    def test_quoted_values_are_never_typed(self):
        self.assertEqual(y("a: '1'\nb: \"true\"\nc: 'null'\n"), {"a": "1", "b": "true", "c": "null"})

    def test_double_quote_escapes(self):
        self.assertEqual(
            loads('a: "tab\\there \\"q\\" back\\\\slash \\u00e9 \\x41 \\/"\n'),
            {"a": 'tab\there "q" back\\slash \u00e9 A /'},
        )

    def test_empty_quoted_strings(self):
        self.assertEqual(y("a: ''\nb: \"\"\n"), {"a": "", "b": ""})


class Comments(unittest.TestCase):
    def test_full_line_and_trailing_comments(self):
        self.assertEqual(
            y("""
              # header
              a: 1   # one
                # indented comment line
              b:     # nested follows
                - x  # item
              # between
                - 'y' # quoted item
            """),
            {"a": 1, "b": ["x", "y"]},
        )


class Refusals(unittest.TestCase):
    def assertRefused(self, text, line, fragment):
        with self.assertRaises(YamlSubsetError) as ctx:
            loads(textwrap.dedent(text))
        err = ctx.exception
        self.assertEqual(err.line, line, str(err))
        self.assertIn("line %d" % line, str(err))
        self.assertIn(fragment, str(err))

    def test_unsupported_constructs_name_the_line(self):
        cases = [
            ("a: 1\nb: [1, 2]\n", 2, "flow"),
            ("a: 1\nb: {x: 1}\n", 2, "flow"),
            ("a: &anchor 1\n", 1, "anchor"),
            ("a: *alias\n", 1, "alias"),
            ("a: !tag x\n", 1, "tag"),
            ("a: |\n  text\n", 1, "block scalar"),
            ("a: >\n  text\n", 1, "block scalar"),
            ("a: 1\n---\nb: 2\n", 2, "document marker"),
            ("%YAML 1.2\n", 1, "directive"),
            ("? complex\n", 1, "complex key"),
            ("a: b: c\n", 1, "ambiguous"),
            ("a: b:\n", 1, "ambiguous"),
            ("a: 'unterminated\n", 1, "unterminated"),
            ('a: "bad \\q escape"\n', 1, "escape"),
            ("a: 'x' trailing\n", 1, "after quoted"),
            ("a: 007\n", 1, "leading zero"),
            ("a: .inf\n", 1, "inf"),
            ("a: 1\na: 2\n", 2, "duplicate key"),
            ("a:\n\tb: 1\n", 2, "tab"),
            ("a: 1\n  b: 2\n", 2, "indentation"),
            ("a:\n    b: 1\n  c: 2\n", 3, "indentation"),
            ("- a\n- - b\n", 2, "nested list"),
            ("- a\nb: 1\n", 2, "expected"),
            ("a: 1\n- b\n", 2, "list item"),
            ("just a scalar\n", 1, "mapping or a list"),
            ("a: 1\nnot an entry\n", 2, "key"),
            ("a: 'x'\n  - b\n", 2, "indentation"),
            ("a: x\n  continued\n", 2, "indentation"),
            ("a: @x\n", 1, "reserved"),
        ]
        for text, line, fragment in cases:
            with self.subTest(text=text):
                self.assertRefused(text, line, fragment)

    def test_error_names_the_source(self):
        with self.assertRaises(YamlSubsetError) as ctx:
            loads("a: [1]\n", source="keys/C01.yaml")
        self.assertIn("keys/C01.yaml", str(ctx.exception))
        self.assertIn("line 1", str(ctx.exception))


class FilesAndDumping(unittest.TestCase):
    def test_load_reads_a_file_and_names_it_in_errors(self):
        with support.TempDir() as tmp:
            good = tmp / "good.yaml"
            good.write_text("a: 1\n", encoding="utf-8")
            self.assertEqual(load(good), {"a": 1})
            bad = tmp / "bad.yaml"
            bad.write_text("a: 1\nb: [2]\n", encoding="utf-8")
            with self.assertRaises(YamlSubsetError) as ctx:
                load(bad)
            self.assertIn(str(bad), str(ctx.exception))
            self.assertIn("line 2", str(ctx.exception))

    def test_dumps_round_trips(self):
        doc = {
            "case_id": "C01",
            "n": 10,
            "ceiling": 0.85,
            "ok": True,
            "none": None,
            "defensible_verdicts": ["pass", "too_hard"],
            "reports": [
                {"file": "01_x.md", "sensor": "Ref: 12 & Co.'s #7 \"note\""},
                {"file": "02_y.md", "sensor": "true"},
            ],
            "nested": {"deep": {"leaf": "007"}, "list": ["1", "-", "a: b", " pad "]},
            "weird key: #": "\ttab\\",
        }
        text = dumps(doc)
        self.assertEqual(loads(text), doc)

    def test_dumps_refuses_what_the_reader_cannot_read(self):
        for bad in ({"a": []}, {"a": {}}, {"a": [[1]]}, {"a": object()}, {1: "x"}, {"a": float("nan")}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dumps(bad)

    def test_dumps_round_trips_unicode_line_and_paragraph_separators(self):
        # Only CR and LF break lines in YAML 1.2; NEL, U+2028 and U+2029 are content.
        for s in ("a\x85b", "a b", "a b", "end "):
            with self.subTest(s=s):
                self.assertEqual(loads(dumps({"sensor": s})), {"sensor": s})


class Whitespace(unittest.TestCase):
    """YAML white space is space and tab only; other characters are content."""

    def test_non_yaml_line_breaks_inside_scalars_are_content(self):
        for ch in ("\x85", " ", " ", "\x0b", "\x0c", "\x1c"):
            with self.subTest(ch=ch):
                self.assertEqual(loads('a: "x%sy"\nb: 1\n' % ch), {"a": "x%sy" % ch, "b": 1})
                self.assertEqual(loads("a: x%sy\nb: 1\n" % ch), {"a": "x%sy" % ch, "b": 1})

    def test_trailing_non_breaking_spaces_are_kept(self):
        for ch in (" ", "　", " "):
            with self.subTest(ch=ch):
                self.assertEqual(loads("sensor: Ends here%s\n" % ch), {"sensor": "Ends here%s" % ch})
                self.assertEqual(loads("- Ends here%s\n" % ch), ["Ends here%s" % ch])

    def test_tab_before_hash_starts_a_comment(self):
        self.assertEqual(loads("a: x\t# note\nb: 1\n"), {"a": "x", "b": 1})
        self.assertEqual(loads("- x\t# note\n"), ["x"])
        self.assertEqual(loads("a: 5\t# note\n"), {"a": 5})


if __name__ == "__main__":
    unittest.main()
