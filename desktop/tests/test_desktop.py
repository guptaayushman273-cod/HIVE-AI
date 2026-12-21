from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests
from hive.desktop import dashboard_url, ensure_service, service_running, run


class DesktopTests(unittest.TestCase):
    def test_existing_window_restarts_stopped_engine_before_focus(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'config.json').write_text('{"dashboard_port":8787}')
            instance=Mock(existing=True)
            with patch('hive.desktop.DesktopInstance',return_value=instance),patch('hive.desktop.ensure_service') as service,patch('hive.desktop.focus_existing',return_value=True) as focus,patch('hive.desktop.sys.platform','win32'):
                run(root)
                service.assert_called_once_with(root,8787)
                focus.assert_called_once_with(root/'data')
                instance.close.assert_called_once()

    def test_dashboard_address_is_local_and_authenticated(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            path = data / 'dashboard-url.txt'
            valid = 'http://127.0.0.1:8787/#' + 'a' * 43
            path.write_text(valid)
            self.assertEqual(dashboard_url(data, 8787), valid)
            for url in ['https://example.org/#' + 'a' * 43,
                        'http://127.0.0.1:8788/#' + 'a' * 43,
                        'http://127.0.0.1:8787/?redirect=other#' + 'a' * 43,
                        'http://127.0.0.1:8787/#bad']:
                path.write_text(url)
                with self.assertRaises(ValueError):
                    dashboard_url(data, 8787)

    def test_existing_service_is_reused_without_launching_a_process(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data').mkdir()
            url = 'http://127.0.0.1:8787/#' + 'b' * 43
            (root / 'data/dashboard-url.txt').write_text(url)
            with patch('hive.desktop.service_running', return_value=True), patch('hive.desktop.subprocess.Popen') as launch:
                self.assertEqual(ensure_service(root, 8787), url)
                launch.assert_not_called()

    def test_unrelated_service_is_not_treated_as_hive(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = {'service': 'Other application'}
        with self.assertRaises(RuntimeError):
            service_running(session, 8787)
        session.get.side_effect = requests.ConnectionError()
        self.assertFalse(service_running(session, 8787))

    def test_missing_service_starts_hidden_without_a_browser(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data').mkdir()
            url = 'http://127.0.0.1:8787/#' + 'c' * 43
            (root / 'data/dashboard-url.txt').write_text(url)
            with patch('hive.desktop.service_running', side_effect=[False, True]), patch('hive.desktop.subprocess.Popen') as launch:
                launch.return_value.poll.return_value = None
                self.assertEqual(ensure_service(root, 8787), url)
                self.assertEqual(launch.call_args.args[0][-3:], ['-m', 'hive.app', '--no-browser'])
                self.assertEqual(launch.call_args.kwargs['cwd'], root)
                self.assertEqual(launch.call_args.kwargs['env']['HIVE_ROOT'], str(root))


if __name__ == '__main__':
    unittest.main()
