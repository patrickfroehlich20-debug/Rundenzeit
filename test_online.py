import hashlib,json,unittest
from unittest.mock import patch
from pathlib import Path
import Rundenzeit as app

class Online(unittest.TestCase):
    def setUp(self):
        self.data=Path(app.__file__).read_bytes().replace(b"APP_VERSION='0.10'",b"APP_VERSION='0.11'")
        self.manifest=dict(version='0.11',commit='a'*40,sha256=hashlib.sha256(self.data).hexdigest())
    def test_new(self):
        with patch.object(app,'github_bytes',side_effect=[json.dumps(self.manifest),self.data]) as get:
            self.assertEqual(app.fetch_program(app.latest()),self.data)
            self.assertEqual(get.call_args.args[0],'a'*40+'/Rundenzeit.py')
    def test_old(self):
        for v in ['0.9','0.10']:
            with patch.object(app,'github_bytes',return_value=json.dumps(dict(self.manifest,version=v))):
                self.assertIsNone(app.latest())
    def test_corrupt(self):
        with patch.object(app,'github_bytes',return_value=self.data+b' '):
            with self.assertRaises(ValueError): app.fetch_program(self.manifest)
    def test_no_external_source(self):
        with patch.object(app,'github_bytes',return_value=json.dumps(dict(self.manifest,commit='https://example.org'))):
            with self.assertRaises(ValueError): app.latest()
    def test_version_mismatch(self):
        with patch.object(app,'github_bytes',return_value=self.data):
            with self.assertRaises(ValueError): app.fetch_program(dict(self.manifest,version='1.0'))
