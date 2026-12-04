"""Control values from the RowKeeper app's own tests (test/yarn_math_test.dart, test/shaping_test.dart,
test/tool_sizes_test.dart) and the web yarn calculator's worked example, through the MCP client the way ChatGPT or
Claude would call the tools.  Run: python -m unittest discover tests"""
import asyncio
import unittest

from rowkeeper_mcp import core as k


def call(tool, args):
    from mcp import Client

    from rowkeeper_mcp import server

    async def run():
        async with Client(server.server) as client:
            return await client.call_tool(tool, args)

    r = asyncio.run(run())
    return (not r.is_error, r.structured_content if not r.is_error else r.content[0].text)


class Core(unittest.TestCase):
    def test_units(self):
        # yarn_math_test.dart: 'unit conversions use the exact definitions'.
        self.assertAlmostEqual(k.yards_to_metres(100), 91.44, places=9)
        self.assertAlmostEqual(k.metres_to_yards(91.44), 100, places=9)
        self.assertAlmostEqual(100 / k.GRAMS_PER_OUNCE, 3.5274, places=4)

    def test_every_stitch_accounted_for(self):
        # shaping_test.dart: 'every stitch accounted for, for many sizes and changes' (smaller sweep).
        for crochet in (False, True):
            for flat in (False, True):
                for s in range(1, 61):
                    for n in range(-(s // 2), s + 1):
                        if n == 0:
                            continue
                        r = k.even_shaping(s, n, crochet, flat)
                        self.assertEqual(r.consumed(crochet), s)
                        self.assertEqual(r.made(crochet), s + n)
                        if not flat:
                            self.assertLessEqual(max(r.runs()) - min(r.runs()), 1)

    def test_shaping_words(self):
        # shaping_test.dart: 'evenly across a row', 'at both edges'.
        cases = {(84, 12, False, False): "*K7, M1* ×12", (84, 12, False, True): "K3, M1, *K7, M1* ×11, K4",
                 (80, 12, False, False): "*K6, M1, K7, M1, K7, M1* ×4",
                 (84, -12, False, True): "K2, K2tog, *K5, K2tog* ×11, K3", (8, -4, False, False): "*K2tog* ×4",
                 (84, 12, True, False): "*6 sc, inc* ×12", (36, -6, True, False): "*4 sc, dec* ×6",
                 (20, 1, False, True): "K10, M1, K10"}
        for (s, n, crochet, flat), text in cases.items():
            self.assertEqual(k.row_text(k.even_shaping(s, n, crochet, flat), crochet), text)
        self.assertEqual(k.row_text(k.edge_shaping(50, 4, False), False), "K1, M1, M1, K48, M1, M1, K1")
        self.assertEqual(k.row_text(k.edge_shaping(50, -2, True), True), "dec, 46 sc, dec")
        for args in ((84, -43, False, True), (84, 85, False, True), (10, 11, True, False)):
            with self.assertRaises(k.ShapingError):
                k.even_shaping(*args)


class Tools(unittest.TestCase):
    def test_skeins_substitution(self):
        # yarn_math_test.dart: 5 × 200 yd in the pattern, 230 yd skeins, 10 % extra → 1100 yd, 4.78 → buy 5.
        ok, r = call("calculate_yarn_needed", {"pattern_skeins": 5, "pattern_skein_length": 200,
                                               "your_skein_length": 230, "extra_percent": 10})
        self.assertTrue(ok, r)
        self.assertAlmostEqual(r["length_needed_yards"], 1100, delta=0.05)
        self.assertAlmostEqual(r["exact_skeins"], 4.78, delta=0.005)
        self.assertEqual(r["skeins_to_buy"], 5)
        # 'an exact fit does not round up'
        ok, r = call("calculate_yarn_needed", {"pattern_skeins": 4, "pattern_skein_length": 100,
                                               "your_skein_length": 100, "extra_percent": 0})
        self.assertEqual(r["skeins_to_buy"], 4)

    def test_swatch_scarf(self):
        # Web calculator worked example: 4 × 4 in swatch, 3.2 g, ball 100 g = 220 yd; 8 × 60 in scarf, 10 % extra
        # → 7.04 yd in the swatch, 211 yd, 232 yd with the extra, 2 balls.
        ok, r = call("calculate_yarn_needed", {"your_skein_length": 220, "your_skein_weight_g": 100,
                                               "swatch_weight_g": 3.2, "swatch_width": 4, "swatch_height": 4,
                                               "project_width": 8, "project_length": 60})
        self.assertTrue(ok, r)
        self.assertAlmostEqual(r["swatch_yarn_length"], 7.04, places=2)
        self.assertAlmostEqual(r["length_needed_yards"], 232.3, delta=0.1)
        self.assertEqual(r["skeins_to_buy"], 2)
        self.assertIsNone(r["more"]["google_play"])
        self.assertIn("utm_source=mcp", r["more"]["web_calculator"])

    def test_yarn_left_and_enough(self):
        # yarn_math_test.dart: 100 g = 220 yd, ball weighs 37 g → 81.4 yd;
        # 12 g for 8 rows, 40 rows to go, 50 g left → 60 g needed, 10 g short.
        ok, r = call("check_yarn_left", {"remaining_weight": 37, "label_weight": 100, "label_length": 220})
        self.assertTrue(ok, r)
        self.assertAlmostEqual(r["length_left"], 81.4, places=6)
        ok, r = call("check_yarn_left", {"remaining_weight": 50, "used_weight": 12, "rows_done": 8, "rows_left": 40})
        self.assertTrue(ok, r)
        self.assertEqual(r["weight_needed"], 60)
        self.assertEqual(r["spare_weight"], -10)
        self.assertFalse(r["enough"])
        # Yarn.com worked example (docs/SOURCES.md): 42 g → 36 g over 12 rows, 40 rows more take 20 g, 16 g remain.
        ok, r = call("check_yarn_left", {"remaining_weight": 36, "used_weight": 6, "rows_done": 12, "rows_left": 40})
        self.assertEqual(r["weight_needed"], 20)
        self.assertEqual(r["spare_weight"], 16)

    def test_gauge(self):
        # yarn_math_test.dart: pattern 20 sts / 10 cm, swatch 22, pattern says 100 → 110 sts, 50 cm wide;
        # 18 → 16 sts over 4 in, 90 → 80 sts, 20 in.
        ok, r = call("convert_pattern_for_gauge", {"pattern_stitch_gauge": 20, "your_stitch_gauge": 22,
                                                   "stitch_counts": [100]})
        self.assertTrue(ok, r)
        self.assertEqual(r["stitches"][0]["your_count"], 110)
        self.assertEqual(r["stitches"][0]["measures"], 50)
        self.assertAlmostEqual(r["your_stitch_gauge_per_inch"], 5.59, places=2)
        ok, r = call("convert_pattern_for_gauge", {"pattern_stitch_gauge": 18, "your_stitch_gauge": 16,
                                                   "stitch_counts": [90], "span": "4in", "pattern_row_gauge": 24,
                                                   "your_row_gauge": 20, "row_counts": [120]})
        self.assertTrue(ok, r)
        self.assertEqual(r["stitches"][0]["your_count"], 80)
        self.assertEqual(r["stitches"][0]["measures"], 20)
        self.assertEqual(r["rows"][0]["your_count"], 100)

    def test_shaping_plan(self):
        # shaping_test.dart 'plan': 84 sts, +12 every 4 rows from row 12, 3 times → 96, 108, 120; row 16 '*K8, M1* ×12'.
        ok, r = call("space_increases_evenly", {"stitches": 84, "change": 12, "placement": "evenly_round",
                                                "every_rows": 4, "times": 3, "from_row": 12})
        self.assertTrue(ok, r)
        self.assertEqual(r["instruction"], "*K7, M1* ×12")
        self.assertEqual([p["row"] for p in r["plan"]], [12, 16, 20])
        self.assertEqual([p["stitches_after"] for p in r["plan"]], [96, 108, 120])
        self.assertEqual(r["plan"][1]["instruction"], "*K8, M1* ×12")
        # 'check finds a later row that can't be worked': 12 sts, −4 three times.
        ok, msg = call("space_increases_evenly", {"stitches": 12, "change": -4, "times": 3})
        self.assertFalse(ok)
        self.assertIn("Too many", msg)

    def test_needle_hook_sizes(self):
        # tool_sizes_test.dart: 5 mm = US 8 needle, H-8 hook; 4.9 → 5; 1.5 mm needle only; 6.5 mm = 10½.
        ok, r = call("convert_needle_hook_size", {"mm": 4.9})
        self.assertTrue(ok, r)
        self.assertFalse(r["exact"])
        self.assertEqual(r["sizes"][0], {"mm": 5, "needle_us": "8", "hook_us": "H-8"})
        ok, r = call("convert_needle_hook_size", {"mm": 1.5})
        self.assertIsNone(r["sizes"][0]["hook_us"])
        ok, r = call("convert_needle_hook_size", {"us_size": "10 1/2", "tool": "needle"})
        self.assertEqual([s["mm"] for s in r["sizes"]], [6.5])
        ok, r = call("convert_needle_hook_size", {"us_size": "H", "tool": "hook"})
        self.assertEqual([s["mm"] for s in r["sizes"]], [5])

    def test_limits(self):
        bad = [
            ("calculate_yarn_needed", {"your_skein_length": float("inf"), "pattern_skeins": 1,
                                       "pattern_skein_length": 100}),
            ("calculate_yarn_needed", {"your_skein_length": float("nan"), "pattern_skeins": 1,
                                       "pattern_skein_length": 100}),
            ("calculate_yarn_needed", {"your_skein_length": 1e12, "pattern_skeins": 1, "pattern_skein_length": 100}),
            ("convert_pattern_for_gauge", {"pattern_stitch_gauge": 20, "your_stitch_gauge": 22, "stitch_counts": []}),
            ("convert_pattern_for_gauge", {"pattern_stitch_gauge": 20, "your_stitch_gauge": 22,
                                           "stitch_counts": [1e12]}),
            ("space_increases_evenly", {"stitches": 10 ** 9, "change": 1}),
            ("space_increases_evenly", {"stitches": 100, "change": 50, "times": 10 ** 6}),
            ("convert_needle_hook_size", {"us_size": ""}),
            ("convert_needle_hook_size", {"us_size": "x" * 500}),
        ]
        for tool, args in bad:
            ok, _ = call(tool, args)
            self.assertFalse(ok, (tool, args))
        ok, msg = call("calculate_yarn_needed", {"your_skein_length": 200})
        self.assertFalse(ok)
        self.assertIn("pattern_skeins", msg)  # the reason reaches the model, not just "Error executing tool"
        ok, msg = call("space_increases_evenly", {"stitches": 100, "change": 0})
        self.assertIn("other than 0", msg)


if __name__ == "__main__":
    unittest.main()
