"""Lossless Final Review partitioning under real serialized payload limits."""
import copy
from hashlib import sha256
import unittest

from app.final_review_batches import citation_lines, encode, partition, verify_partition


def source(path, text, commit="a" * 40):
    return {"path": path, "commit": commit, "text": text, "sha256": sha256(text.encode()).hexdigest()}


class FinalReviewBatchTests(unittest.TestCase):
    def test_large_snapshot_and_long_lines_keep_original_coordinates(self):
        text = 'α\t"\\\r\n' + "🌐" * 46_000 + "\r\nnext\n"
        sources = [source("old.py", "base\r\n", "b" * 40), source("new.py", text), source("empty.py", "")]
        batches = partition(sources)
        self.assertGreater(len(batches), 3)
        self.assertEqual(batches, partition(sources))
        segments = [piece for batch in batches for piece in batch["segments"]]
        pieces = [piece for piece in segments if piece["path"] == "new.py"]
        self.assertEqual("".join(piece["text"] for piece in pieces), text)
        self.assertEqual(pieces[0]["start_line"], 1)
        self.assertTrue(any(piece["start_line"] == 2 and piece["start_column"] > 0 for piece in pieces))
        self.assertTrue(all(len(encode(batch["segments"])) <= 56_000 for batch in batches))
        self.assertEqual(segments[-1]["text"], "")

    def test_does_not_split_files_that_fit_in_a_fresh_batch(self):
        sources = [source("first.py", "x" * 120), source("second.py", "y" * 120)]
        batches = partition(sources, limit=310)
        self.assertEqual([[piece["text"] for piece in batch["segments"]] for batch in batches],
                         [["x" * 120], ["y" * 120]])

    def test_checks_ranges_even_if_a_bad_batch_has_a_matching_hash(self):
        sources = [source("code.py", "x" * 440)]
        good = partition(sources, limit=300)
        for change in ("overlap", "wrong_commit", "missing", "quote"):
            with self.subTest(change=change):
                batches = copy.deepcopy(good)
                batch = batches[1]
                piece = batch["segments"][0]
                if change == "overlap":
                    piece["start_offset"] -= 1
                elif change == "wrong_commit":
                    piece["commit"] = "b" * 40
                elif change == "missing":
                    batch["segments"].clear()
                else:
                    piece["text"] = "y" + piece["text"][1:]
                batch["sha256"] = sha256(encode(batch["segments"])).hexdigest()
                with self.assertRaisesRegex(ValueError, "source ranges|unaccounted"):
                    verify_partition(sources, batches, limit=300)

    def test_stops_at_hard_batch_limit(self):
        with self.assertRaisesRegex(ValueError, "more than 2 evidence batches"):
            partition([source("code.py", '\\"\t' * 300)], limit=300, max_batches=2)

    def test_citation_fragments_keep_commit_line_and_batch_identity(self):
        head, base = "a" * 40, "b" * 40
        sources = [source("code.py", "base evidence\r\n", base),
                   source("code.py", "first\r\n" + "head" * 110 + "\r\nlast-line\r\n", head)]
        batches = partition(sources, limit=300)
        indexes = [citation_lines(batch) for batch in batches]
        self.assertEqual(indexes[0], {("code.py", base, 1): ["base evidence"]})
        self.assertIn("first", indexes[1][("code.py", head, 1)])
        self.assertGreater(sum(("code.py", head, 2) in index for index in indexes), 1)
        self.assertEqual(indexes[-1][("code.py", head, 3)], ["last-line"])
        self.assertNotIn(("code.py", head, 3), indexes[1])
        self.assertNotIn(("code.py", base, 1), indexes[-1])
