import ipaddress
import json
from threading import Event
import unittest
from unittest.mock import patch

from aio_discovery import Finding, Scope, local_scopes, merge_findings, parse_mdns, parse_scopes, scan_scope


class DiscoveryTests(unittest.TestCase):
    def test_adapter_scope_limits(self):
        rows = [
            {'InterfaceAlias': 'Wi-Fi', 'IPAddress': '192.168.1.27', 'PrefixLength': 16},
            {'InterfaceAlias': 'Ethernet', 'IPAddress': '10.0.4.10', 'PrefixLength': 28},
            {'InterfaceAlias': 'Public', 'IPAddress': '8.8.8.8', 'PrefixLength': 24},
            {'InterfaceAlias': 'Loopback', 'IPAddress': '127.0.0.1', 'PrefixLength': 8},
            {'InterfaceAlias': 'Invalid', 'IPAddress': 'not-an-ip', 'PrefixLength': 24},
        ]
        scopes = parse_scopes(json.dumps(rows))
        self.assertEqual(len(scopes), 2)
        self.assertEqual(str(scopes[0].network), '192.168.1.0/24')
        self.assertEqual(str(scopes[1].network), '10.0.4.0/28')
        self.assertIn('from /16', scopes[0].label)
        self.assertEqual(parse_scopes(json.dumps(rows[0])), [scopes[0]])

    def test_windows_adapter_call(self):
        with patch('aio_discovery.sp.run') as run:
            run.return_value.stdout = '[{"InterfaceAlias":"Ethernet","IPAddress":"192.168.1.9","PrefixLength":24}]'
            result = local_scopes()
            self.assertEqual(str(result[0].address), '192.168.1.9')
            self.assertEqual(run.call_args.args[0][0], 'powershell.exe')
            self.assertEqual(run.call_args.kwargs['timeout'], 15)

    def test_mdns_pairing_and_connection(self):
        text = '''List of discovered mdns services
adb-phone-abc _adb-tls-connect._tcp. 192.168.1.20:38921
adb-phone-pair _adb-tls-pairing._tcp 192.168.1.20:41783
legacy _adb._tcp. 192.168.1.22:5555
unknown _http._tcp. 192.168.1.40:80
bad _adb._tcp. 192.168.1.22:99999
public _adb._tcp. 8.8.8.8:5555
ipv6 _adb-tls-connect._tcp. fd12::8:39555
link _adb._tcp. [fe80::a%2]:5555
'''
        results = parse_mdns(text)
        by_port = {r.endpoint: r.kind for r in results}
        self.assertEqual(by_port, {
            '192.168.1.20:38921': 'connect', '192.168.1.20:41783': 'pair',
            '192.168.1.22:5555': 'legacy', '[fd12::8]:39555': 'connect',
        })

    def test_merge_prefers_mdns_and_keeps_pairing(self):
        ep = '192.168.1.10:5555'
        results = merge_findings([Finding(ep, 'tcp')], [Finding(ep, 'legacy', 'TV'), Finding(ep, 'pair', 'Pair')])
        self.assertEqual({r.kind for r in results}, {'legacy', 'pair'})

    def test_bounded_probe_and_local_exclusion(self):
        scope = Scope('Wi-Fi', ipaddress.IPv4Address('192.168.1.2'), ipaddress.IPv4Network('192.168.1.0/29'), 29)
        called = []
        def probe(ip, source, timeout):
            called.append(ip)
            self.assertEqual(source, '192.168.1.2')
            self.assertEqual(timeout, 0.4)
            return ip == '192.168.1.4'
        hits = scan_scope(scope, ['192.168.1.3'], probe=probe)
        self.assertEqual(set(called), {'192.168.1.1', '192.168.1.4', '192.168.1.5', '192.168.1.6'})
        self.assertEqual(hits, [Finding('192.168.1.4:5555', 'tcp')])
        cancel = Event()
        cancel.set()
        called.clear()
        self.assertEqual(scan_scope(scope, cancel=cancel, probe=probe), [])
        self.assertEqual(called, [])

    def test_rejects_nonlocal_and_large_scope(self):
        for host, network in [('8.8.8.8', '8.8.8.0/24'), ('192.168.1.2', '192.168.0.0/16'), ('192.168.9.9', '192.168.1.0/24')]:
            scope = Scope('test', ipaddress.IPv4Address(host), ipaddress.IPv4Network(network), 24)
            with self.assertRaises(ValueError):
                scan_scope(scope, probe=lambda *_: self.fail('unexpected network probe'))


if __name__ == '__main__':
    unittest.main()
