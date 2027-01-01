"""Neutral regression for old and normalized publisher source assembly."""
import importlib.util
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('installation_layout',ROOT/'tools/installation_layout.py')
layout=importlib.util.module_from_spec(spec);spec.loader.exec_module(layout)
KEY='H/research/housebot-app-stage/publisher-entry.mjs'
class TestPublisherLayout(unittest.TestCase):
    def test_legacy_and_normalized(self):
        prior=b"const baseProvide=createLocalHousebotProvider({})\nconst raw=fetch('http://127.0.0.1:18773/api/housebot',{})\n"
        derived=layout.apply(KEY,prior)
        self.assertIn(b"fetch(new URL('/api/housebot',station),",derived)
        self.assertEqual(derived,layout.apply(KEY,derived))
        source=(ROOT/'modules/owner/housebot-app/publisher-entry.mjs.in').read_bytes()
        self.assertEqual(source,layout.apply(KEY,source))
        self.assertEqual(1,source.count(b'const station=new URL('))
    def test_partial_normalization_rejected(self):
        partial=b"const baseProvide=createLocalHousebotProvider({})\nconst raw=fetch(new URL('/api/housebot',station),{})\n"
        with self.assertRaises(ValueError):layout.apply(KEY,partial)
