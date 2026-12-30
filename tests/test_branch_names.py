import unittest

from app.validation import ref


class BranchNames(unittest.TestCase):
    def test_nested_segments(self):
        for name in ("feature/.hidden", "topic.lock/fix"):
            with self.assertRaises(ValueError):
                ref(name)
        self.assertEqual(ref("team/fix.v2"), "team/fix.v2")
