import os
import unittest
from app import ready

class BuildTest(unittest.TestCase):
    def test_app_is_ready(self):
        self.assertTrue(ready())

    @unittest.skipUnless(os.getenv("PHASE3_TEST_MARKER"), "optional environment variable")
    def test_environment_marker(self):
        self.assertEqual(os.environ["PHASE3_TEST_MARKER"], "fixture-marker")
