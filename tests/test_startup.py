import contextlib
import errno
import io
import tempfile
import unittest
from unittest.mock import patch
from helios.__main__ import main


class StartupTests(unittest.TestCase):
    def test_live_preflight_blocks_before_engine_and_dashboard(self):
        with tempfile.TemporaryDirectory() as directory:
            from helios.config import Config
            config=Config(mode='live',database=directory+'/unused.db',live_enabled=True)
            output=io.StringIO()
            with patch('sys.argv',['helios','run']),patch('helios.__main__.Config.load',return_value=config),patch('helios.__main__.live_status',return_value=dict(eligible_for_preflight=False,reasons=['Not validated','Missing live credentials'])),patch('helios.__main__.Engine') as engine,patch('helios.__main__.serve') as server,contextlib.redirect_stderr(output):
                self.assertEqual(main(),2)
            engine.assert_not_called();server.assert_not_called()
            self.assertIn('Not validated',output.getvalue())
            self.assertIn('Missing live credentials',output.getvalue())
            from pathlib import Path
            self.assertFalse(Path(config.database).exists())

    def test_run_port_collision_never_runs_engine_step(self):
        with tempfile.TemporaryDirectory() as directory:
            from helios.config import Config
            config=Config(database=directory+'/demo.db')
            output=io.StringIO()
            with patch('sys.argv',['helios','run']),patch('helios.__main__.Config.load',return_value=config),patch('helios.__main__.Engine') as engine,patch('helios.__main__.serve',side_effect=OSError(errno.EADDRINUSE,'busy')),contextlib.redirect_stderr(output),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(),2)
            engine.return_value.step.assert_not_called()
            self.assertIn('8765 is already in use',output.getvalue())

    def test_read_only_dashboard_port_collision_is_clear(self):
        output=io.StringIO()
        with patch('sys.argv',['helios','dashboard','--port','8766']),patch('helios.__main__.serve',side_effect=OSError(errno.EADDRINUSE,'busy')),contextlib.redirect_stderr(output):
            self.assertEqual(main(),2)
        self.assertIn('8766 is already in use',output.getvalue())
