'''
Function:
    Tests for URL domain utils (musicdl.modules.utils.hosts)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import unittest
from musicdl.modules.utils.hosts import obtainhostname, hostmatchessuffix, APPLE_MUSIC_HOSTS, KUWO_MUSIC_HOSTS, NETEASE_MUSIC_HOSTS, QQ_MUSIC_HOSTS


'''TestObtainHostname'''
class TestObtainHostname(unittest.TestCase):
    def test_none_and_empty_return_none(self):
        self.assertIsNone(obtainhostname(''))
        self.assertIsNone(obtainhostname(None))
    def test_schemeless_url_gets_https_prefix(self):
        self.assertEqual(obtainhostname('music.163.com/song?id=1'), 'music.163.com')
    def test_full_url(self):
        self.assertEqual(obtainhostname('https://Music.Example.COM:8443/path/page?q=1'), 'music.example.com')
    def test_lowercased_and_dots_stripped(self):
        self.assertEqual(obtainhostname('HTTPS://Example.COM.'), 'example.com')
        self.assertEqual(obtainhostname('http://.Host.Org.'), 'host.org')
    def test_ipv6_with_port(self):
        self.assertEqual(obtainhostname('http://[::1]:8080/x'), '::1')
    def test_whitespace_stripped(self):
        self.assertEqual(obtainhostname('  y.qq.com  '), 'y.qq.com')
    def test_hostname_only_no_path(self):
        self.assertEqual(obtainhostname('kuwo.cn'), 'kuwo.cn')
    def test_result_is_cached(self):
        obtainhostname.cache_clear()
        self.assertEqual(obtainhostname('cached.example.test/x'), 'cached.example.test')
        info = obtainhostname.cache_info()
        self.assertEqual(info.misses, 1)
        self.assertEqual(obtainhostname('cached.example.test/x'), 'cached.example.test')
        self.assertEqual(obtainhostname.cache_info().hits, 1)
        obtainhostname.cache_clear()


'''TestHostMatchesSuffix'''
class TestHostMatchesSuffix(unittest.TestCase):
    def test_exact_match(self):
        self.assertTrue(hostmatchessuffix('kuwo.cn', KUWO_MUSIC_HOSTS))
    def test_subdomain_match(self):
        self.assertTrue(hostmatchessuffix('bodian.kuwo.cn', KUWO_MUSIC_HOSTS))
    def test_sibling_prefix_not_match(self):
        self.assertFalse(hostmatchessuffix('evilkuwo.cn', KUWO_MUSIC_HOSTS))
    def test_case_insensitive_and_dots(self):
        self.assertTrue(hostmatchessuffix('MUSIC.163.COM.', NETEASE_MUSIC_HOSTS))
        self.assertTrue(hostmatchessuffix('music.163.com', {'MUSIC.163.COM.'}))
    def test_none_and_empty_host_return_false(self):
        self.assertFalse(hostmatchessuffix(None, {'a.com'}))
        self.assertFalse(hostmatchessuffix('', {'a.com'}))
    def test_no_match_returns_false(self):
        self.assertFalse(hostmatchessuffix('example.org', APPLE_MUSIC_HOSTS))
    def test_qq_host_constants(self):
        self.assertTrue(hostmatchessuffix('c.y.qq.com', QQ_MUSIC_HOSTS))
        self.assertTrue(hostmatchessuffix('i.y.qq.com', QQ_MUSIC_HOSTS))


if __name__ == '__main__':
    unittest.main()
