import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from aio_apps import (android_user, installed_apps, activity_query, activity_start,
                      parse_activities, apk_paths, backup_apks)


class AppsTests(unittest.TestCase):
    def test_packages(self):
        apps = installed_apps('package:android\npackage:com.example.tv\npackage:com.foo\ninvalid', 'package:com.example.tv\n')
        self.assertEqual([(x.package, x.third_party) for x in apps], [('android', False), ('com.example.tv', True), ('com.foo', False)])
        self.assertEqual(android_user('10\n'), '10')
        with self.assertRaises(ValueError):
            android_user('invalid')

    def test_activities(self):
        raw = 'Activity Resolver Table:\n  123 com.example.tv/.MainActivity\n  a com.example.tv/com.example.tv.Player$Inner\nReceiver Resolver Table:\n  a com.example.tv/.NotActivity\n'
        self.assertEqual(parse_activities(raw, 'com.example.tv', resolver_only=True), ['com.example.tv/.MainActivity', 'com.example.tv/com.example.tv.Player$Inner'])
        self.assertEqual(parse_activities('com.example.tv/.MainActivity\ncom.other/.X', 'com.example.tv'), ['com.example.tv/.MainActivity'])
        self.assertIn('android.intent.category.LEANBACK_LAUNCHER', activity_query('0', 'com.example.tv', 'android.intent.category.LEANBACK_LAUNCHER'))
        self.assertEqual(activity_start('10', 'com.example.tv', 'com.example.tv/.MainActivity')[-1], 'com.example.tv/.MainActivity')
        with self.assertRaises(ValueError):
            activity_start('10', 'com.example.tv', 'com.other/.MainActivity')

    def test_apk_backup(self):
        paths = apk_paths('package:/data/app/test/base.apk\npackage:/data/app/test/split_config.arm64_v8a.apk\npackage:../bad.apk\n')
        self.assertEqual(len(paths), 2)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'export.zip'
            backup_apks('com.example.tv', 'device', '0', paths, out, lambda r, p: p.write_bytes(r.encode()))
            with zipfile.ZipFile(out) as z:
                self.assertIn('base.apk', z.namelist())
                manifest = json.loads(z.read('manifest.json'))
                self.assertEqual(manifest['apk_count'], 2)
                self.assertFalse(manifest['contains_app_data'])
                self.assertTrue(all(len(item['sha256']) == 64 for item in manifest['files']))
                self.assertEqual(z.testzip(), None)
            with self.assertRaises(FileExistsError):
                backup_apks('com.example.tv', 'device', '0', paths, out, lambda *_: None)
            incomplete = Path(temp) / 'incomplete.zip'
            with self.assertRaises(RuntimeError):
                backup_apks('com.example.tv', 'device', '0', paths, incomplete, lambda *_: None)
            self.assertFalse(incomplete.exists())
