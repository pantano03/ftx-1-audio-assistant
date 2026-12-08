"""Maintenance scheduling and idle-lock regressions; no package commands run."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from scripts import system_maintenance as maintenance


class MaintenanceTests(unittest.TestCase):
    def execute(self, action, *, idle=True, plan='', audit=''):
        self.temporary=TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        state=Path(self.temporary.name)/'state'
        original_read=Path.read_text
        def read(path, *args, **kwargs):
            if str(path)=='/proc/device-tree/model':return 'RK3588 OPi 5 Max\0'
            return original_read(path,*args,**kwargs)
        def call(*args, **kwargs):
            output=plan if '-s' in args else audit if args==('/usr/bin/dpkg','--audit') else ''
            return SimpleNamespace(stdout=output)
        self.calls=Mock(side_effect=call)
        self.http=Mock()
        self.user=Mock()
        self.idle=Mock(return_value=idle)
        with (patch.object(maintenance,'STATE',state),
              patch.object(maintenance,'APP',Path(self.temporary.name)/'app'),
              patch.object(maintenance.os,'geteuid',return_value=0),
              patch.object(Path,'read_text',read),
              patch.object(maintenance,'acquire',self.idle),
              patch.object(maintenance,'call',self.calls),
              patch.object(maintenance,'app_request',self.http),
              patch.object(maintenance,'user',self.user),
              patch('sys.argv',['maintenance',action])):
            maintenance.main()
        return state

    def test_daily_check_never_takes_or_releases_voice_lock(self):
        state=self.execute('check')
        self.idle.assert_not_called()
        self.http.assert_not_called()
        self.user.assert_not_called()
        self.assertTrue((state/'last-check.json').exists())
        self.assertFalse((state/'last-install.json').exists())

    def test_busy_weekly_install_defers_without_touching_packages(self):
        state=self.execute('weekly',idle=False)
        self.assertEqual(json.loads((state/'status.json').read_text())['status'],'deferred_until_idle')
        self.assertFalse(any('apt-get' in c.args[0] for c in self.calls.call_args_list))
        self.assertTrue(any(c.args[0]=='/usr/bin/systemd-run' for c in self.calls.call_args_list))
        self.http.assert_not_called()

    def test_required_network_package_cannot_be_removed(self):
        with self.assertRaisesRegex(RuntimeError,'required assistant'):
            self.execute('apply',plan='Remv network-manager [1.36]\n')
        self.assertFalse(any('-y' in c.args for c in self.calls.call_args_list))
        self.http.assert_called_once_with('/maintenance/release',True)

    def test_package_audit_output_is_an_error_even_with_success_exit(self):
        with self.assertRaisesRegex(RuntimeError,'database requires attention'):
            self.execute('apply',audit='package is only half configured\n')
        self.user.assert_not_called()
        self.http.assert_called_once_with('/maintenance/release',True)

    def test_successful_install_records_week_and_restarts_without_reboot(self):
        state=self.execute('apply')
        self.assertTrue((state/'last-install.json').exists())
        self.user.assert_called_once_with('restart','--no-block','ftx-assistant.service')
        self.http.assert_called_once_with('/maintenance/release',True)
        self.assertFalse(any('reboot' in c.args for c in self.calls.call_args_list))


if __name__=='__main__':unittest.main()
