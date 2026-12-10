"""Check the language, diagnostics and the command-line contract."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

from src.translator import ConfigError, translate

ROOT = Path(__file__).resolve().parents[1]


def run_cli(source):
    """Run the same entry point used by the examples."""
    return subprocess.run(
        [ROOT / "run.sh"], input=source, capture_output=True, text=True,
        cwd=ROOT.parent, env={**os.environ, "PYTHON": sys.executable},
        check=False,
    )


class TranslatorTests(unittest.TestCase):
    """Verify valid documents and independently exercised failure cases."""

    def test_literals(self):
        """Preserve signed integers, string types and apostrophes."""
        source = """_a2: [+01, -8, 0, @"", @"123", @"' # []", @"да"] ' end"""
        document, messages = translate(source)
        expected = [1, -8, 0, "", "123", "' # []", "да"]
        self.assertEqual(yaml.safe_load(document), {"_a2": expected})
        self.assertEqual(messages, [])

    def test_empty(self):
        """Allow zero declarations and empty arrays."""
        self.assertEqual(yaml.safe_load(translate("' comment")[0]), {})
        self.assertEqual(yaml.safe_load(translate("A: []")[0]), {"A": []})

    def test_nesting(self):
        """Mix array nesting, references, expressions and comments."""
        source = """A: [#{9 2 -}, ' embedded comment
        [#{2 #{3 4 +} +}]]
        B: [#{A}, #{[@"ok"] print()}]"""
        document, messages = translate(source)
        self.assertEqual(yaml.safe_load(document)["B"], [[7, [9]], ["ok"]])
        self.assertEqual(messages, ["['ok']"])

    def test_invalid_syntax(self):
        """Reject invalid names, delimiters, strings and expressions."""
        sources = (
            "lower: 1", "2A: 1", "A: [1,]", "A: [1 2]", "A: [1",
            'A: "text"', 'A: @"open', "A: #{}", "A: #{1 2 *}",
            "A: #{1 2 +", "A: 2.5", "A: Other", "A = 1", "A: 1 ?",
        )
        for source in sources:
            with self.subTest(source=source), self.assertRaises(ConfigError):
                translate(source)

    def test_semantic_errors(self):
        """Identify invalid references, stacks, types and divisors."""
        cases = {
            "A: #{B} B: 1": "Неизвестная",
            "A: 1 A: 2": "Повторное",
            "A: #{1 +}": "два операнда",
            "A: #{print()}": "одно значение",
            "A: #{1 2}": "ровно одно",
            'A: #{@"1" 2 -}': "только числа",
            "A: #{[] 2 +}": "только числа",
            "A: #{2 0 mod()}": "на ноль",
        }
        for source, reason in cases.items():
            with self.subTest(source=source):
                with self.assertRaisesRegex(ConfigError, reason):
                    translate(source)

    def test_cli_error(self):
        """Report a location without emitting partial YAML or print output."""
        result = run_cli("A: #{1 print()}\nB: [1 ?]")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Строка 2, столбец 7", result.stderr)

    def test_examples(self):
        """Run both example files and compare the entire YAML document."""
        cases = {
            "library": ({
                "Library": "Городская библиотека", "Loan": 14, "Extended": 21,
                "Shelves": [["История", "Искусство"], ["Наука"]],
            }, ""),
            "greenhouse": ({
                "Hour": 22, "Next": 3, "Night": -2, "Limits": [-3, 18, 3],
            }, "3\n"),
        }
        for name, (expected, log) in cases.items():
            with self.subTest(name=name):
                path = ROOT / "examples" / f"{name}.conf"
                result = run_cli(path.read_text(encoding="utf-8"))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(yaml.safe_load(result.stdout), expected)
                self.assertEqual(result.stderr, log)

    def test_signed_modulo(self):
        """Check modulo with negative dividends, divisors and exact division."""
        source = "R: [#{-7 3 mod()}, #{7 -3 mod()}, #{-6 3 mod()}]"
        document, _ = translate(source)
        self.assertEqual(yaml.safe_load(document), {"R": [2, -2, 0]})

    def test_yaml_round_trip(self):
        """Keep YAML-like names and quoted values as strings after loading."""
        source = 'YES: @"null"\nON: [@"true", @"001", @"2026-12-10"]'
        document, _ = translate(source)
        expected = {"YES": "null", "ON": ["true", "001", "2026-12-10"]}
        self.assertEqual(yaml.safe_load(document), expected)

    def test_cli_late_failure(self):
        """Discard queued print output when a later calculation fails."""
        result = run_cli("A: #{42 print()}\nB: #{1 0 mod()}")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Строка 2, столбец 10", result.stderr)
        self.assertIn("на ноль", result.stderr)
        self.assertNotIn("42", result.stderr)
