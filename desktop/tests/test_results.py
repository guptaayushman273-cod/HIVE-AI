from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_guardian  # Initializes an isolated HIVE_ROOT before importing the server.
from hive.app import saved_result

class SavedResultTests(unittest.TestCase):
    def test_only_recorded_file_inside_task_folder_can_open(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);tid='a'*32;folder=root/'projects'/tid;folder.mkdir(parents=True)
            target=folder/'index.html';target.write_text('<html>game</html>')
            with patch('hive.features.ROOT',root),patch('hive.app.rows',return_value=[{'artifact':str(target)}]):
                self.assertEqual(saved_result(tid),target)
            outside=root/'outside.html';outside.write_text('unrelated')
            with patch('hive.features.ROOT',root),patch('hive.app.rows',return_value=[{'artifact':str(outside)}]):
                with self.assertRaises(ValueError):saved_result(tid)
            with patch('hive.features.ROOT',root),patch('hive.app.rows',return_value=[]):
                with self.assertRaises(ValueError):saved_result(tid)

    def test_missing_result_and_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);tid='b'*32
            with patch('hive.features.ROOT',root),patch('hive.app.rows',return_value=[{'artifact':str(root/'projects'/tid/'missing.html')}]):
                with self.assertRaises(ValueError):saved_result(tid)
                with self.assertRaises(ValueError):saved_result('../outside')
