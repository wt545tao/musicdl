'''
Function:
    Tests for random IP generation utils (musicdl.modules.utils.ip)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import ipaddress
import unittest
from unittest.mock import MagicMock, patch
from musicdl.modules.utils.ip import RandomIPGenerator


'''TestRandomIPv4'''
class TestRandomIPv4(unittest.TestCase):
    def test_ipv4_in_prefix_excludes_network_broadcast(self):
        gen = RandomIPGenerator()
        net = ipaddress.IPv4Network('10.0.0.0/8')
        for _ in range(50):
            addr = ipaddress.IPv4Address(gen.ipv4('10.0.0.0/8'))
            self.assertIn(addr, net)
            self.assertNotEqual(addr, net.network_address)
            self.assertNotEqual(addr, net.broadcast_address)
    def test_ipv4_prefix31_and_32_include_all_addresses(self):
        gen = RandomIPGenerator()
        for _ in range(10):
            self.assertIn(ipaddress.IPv4Address(gen.ipv4('10.0.0.4/30')), ipaddress.IPv4Network('10.0.0.4/30'))
        self.assertEqual(gen.ipv4('10.1.2.3/32'), '10.1.2.3')
        self.assertIn(ipaddress.IPv4Address(gen.ipv4('10.0.0.6/31')), ipaddress.IPv4Network('10.0.0.6/31'))
    def test_ipv4_default_prefixes_used(self):
        gen = RandomIPGenerator(default_ipv4_prefixes=['192.168.1.0/24', '172.16.0.0/24'])
        nets = [ipaddress.IPv4Network('192.168.1.0/24'), ipaddress.IPv4Network('172.16.0.0/24')]
        for _ in range(20):
            addr = ipaddress.IPv4Address(gen.ipv4())
            self.assertTrue(any(addr in n for n in nets))
    def test_ipv4_global_fallback(self):
        gen = RandomIPGenerator()
        for _ in range(10):
            self.assertTrue(ipaddress.IPv4Address(gen.ipv4()).is_global)
    def test_ipv6_in_prefix(self):
        gen = RandomIPGenerator()
        net = ipaddress.IPv6Network('2001:db8::/32')
        for _ in range(20):
            self.assertIn(ipaddress.IPv6Address(gen.ipv6('2001:db8::/32')), net)
    def test_ipv6_global_fallback(self):
        gen = RandomIPGenerator()
        for _ in range(10):
            self.assertTrue(ipaddress.IPv6Address(gen.ipv6()).is_global)


'''TestRandomIPHelper'''
class TestRandomIPHelper(unittest.TestCase):
    def test_addrandomipv4toheaders_sets_three_headers(self):
        gen = RandomIPGenerator()
        headers = {'user-agent': 'test'}
        out = gen.addrandomipv4toheaders(headers)
        self.assertIs(out, headers)
        ip = out['X-Forwarded-For']
        self.assertEqual(out['X-Real-IP'], ip)
        self.assertEqual(out['Forwarded'], f'for={ip};proto=https')
        self.assertTrue(ipaddress.IPv4Address(ip))
    def test_addrandomipv4toheaders_with_prefix(self):
        gen = RandomIPGenerator()
        out = gen.addrandomipv4toheaders({}, prefix='10.9.0.0/16')
        self.assertIn(ipaddress.IPv4Address(out['X-Forwarded-For']), ipaddress.IPv4Network('10.9.0.0/16'))
    def test_addrandomipv4toheaders_rejects_non_dict(self):
        gen = RandomIPGenerator()
        with self.assertRaises(AssertionError):
            gen.addrandomipv4toheaders(None)


'''TestRandomIPv4SCN'''
class TestRandomIPv4SCN(unittest.TestCase):
    APLIC_TEXT = (
        '# comments should be ignored\n'
        '\n'
        'apnic|CN|ipv4|1.2.3.0|1024|20200101|allocated\n'
        'apnic|US|ipv4|6.6.6.0|256|20200101|allocated\n'
        'apnic|CN|ipv4|5.6.7.0|256|20200101|assigned\n'
        'apnic|CN|ipv4|9.9.9.0|0|20200101|allocated\n'
        'short|line\n'
    )
    def _fake_resp(self):
        resp = MagicMock()
        resp.text = self.APLIC_TEXT
        return resp
    def test_samples_drawn_from_cn_blocks_only(self):
        gen = RandomIPGenerator()
        block1 = (int(ipaddress.IPv4Address('1.2.3.0')), int(ipaddress.IPv4Address('1.2.3.0')) + 1024)
        block2 = (int(ipaddress.IPv4Address('5.6.7.0')), int(ipaddress.IPv4Address('5.6.7.0')) + 256)
        with patch('musicdl.modules.utils.ip.requests.get', return_value=self._fake_resp()) as mocked:
            out = gen.randomipv4scn(40)
        mocked.assert_called_once()
        self.assertEqual(len(out), 40)
        for ip in out:
            self.assertTrue(block1[0] <= (addr := int(ipaddress.IPv4Address(ip))) < block1[1] or block2[0] <= addr < block2[1])
    def test_empty_blocks_raise_runtimeerror(self):
        gen = RandomIPGenerator()
        resp = MagicMock()
        resp.text = '# only comments\n\n'
        with patch('musicdl.modules.utils.ip.requests.get', return_value=resp):
            with self.assertRaises(RuntimeError):
                gen.randomipv4scn(1)


if __name__ == '__main__':
    unittest.main()
