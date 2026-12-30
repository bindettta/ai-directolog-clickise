import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from datetime import date
import owner_metrika as m
from owner_insights import periods


class Metrika(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.dates = periods("week", date(2026, 12, 30))

    @patch("owner_metrika.optional", return_value="")
    def test_missing(self, token):
        self.assertIn("error", m.read({}, self.folder, self.dates))

    @patch("owner_metrika.optional", return_value="fake")
    @patch("owner_metrika.get")
    def test_flow(self, get, token):
        get.return_value = {"counters":[{"id":42,"site":"abc"}]}
        self.assertEqual(m.read(dict(action="counters"), self.folder, self.dates), [["42","abc"]])
        get.return_value = {"goals":[{"id":13,"name":"Звонок"}]}
        self.assertEqual(m.read(dict(action="goals",counter=42), self.folder, self.dates)[0][0],"13")
        get.return_value = {"totals":[1]*7,"data":[]}
        data = dict(action="metrika",counter=42,goal=13,group="sources")
        self.assertEqual(len(m.read(data,self.folder,self.dates)),2)
        self.assertIn("ym:s:goal13reaches",get.call_args.kwargs["metrics"])
        with self.assertRaises(ValueError):
            m.read(dict(data,counter="../"),self.folder,self.dates)
