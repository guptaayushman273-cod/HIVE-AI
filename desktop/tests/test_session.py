from pathlib import Path
import tempfile
import unittest
from hive.session import dashboard_key

class SessionTests(unittest.TestCase):
    def test_key_survives_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder)
            first=dashboard_key(data,8787)
            self.assertEqual(dashboard_key(data,8787),first)
            self.assertGreaterEqual(len(first),43)
    def test_existing_session_is_preserved_on_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder); key='a'*43
            (data/'dashboard-url.txt').write_text('http://127.0.0.1:8787/#'+key)
            self.assertEqual(dashboard_key(data,8787),key)
    def test_unrelated_url_cannot_supply_a_key(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder); key='a'*43
            (data/'dashboard-url.txt').write_text('https://untrusted.example/#'+key)
            self.assertNotEqual(dashboard_key(data,8787),key)
    def test_corrupt_stored_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder); (data/'dashboard-key.txt').write_text('bad')
            with self.assertRaises(ValueError): dashboard_key(data,8787)

if __name__=='__main__': unittest.main()
