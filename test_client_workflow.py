import os
import tempfile
import unittest
from unittest.mock import patch
from client_workflow import page


class Workflow(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, CLICKISE_DATA=tmp):
            v = dict(account="demo", project="Test")
            page(dict(v, action="answer", id="offer", text="Unique<test>"))
            self.assertIn("Unique&lt;test&gt;", page(v))
            self.assertNotIn("Unique", page(dict(v, project="Other")))
            for kind in ("week", "month"):
                html = page(dict(v, action="report", kind=kind, period="Декабрь", spend="48000", leads="60"))
                self.assertIn("60 по 800 ₽", html)
            self.assertIn("Unique", page(v))
