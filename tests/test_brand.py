'''
Function:
    Tests for the tunefetch branding, attribution and license compliance
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import unittest
import musicdl
import musicdl.musicdl as musicdl_module


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


'''TestPackageMetadata'''
class TestPackageMetadata(unittest.TestCase):
    def test_title_is_tunefetch(self):
        self.assertEqual(musicdl.__title__, 'tunefetch')
    def test_version_line(self):
        self.assertEqual(musicdl.__version__, '1.0.0')
    def test_upstream_attribution(self):
        self.assertEqual(musicdl.__upstream_title__, 'musicdl')
        self.assertEqual(musicdl.__upstream_version__, '2.14.2')
        self.assertEqual(musicdl.__upstream_author__, 'Zhenchao Jin')
        self.assertEqual(musicdl.__upstream_url__, 'https://github.com/CharlesPikachu/musicdl')
    def test_license_inherited(self):
        self.assertEqual(musicdl.__license__, 'PolyForm-Noncommercial-1.0.0')
        self.assertEqual(musicdl.__author__, 'Zhenchao Jin')
    def test_copyright_retained(self):
        self.assertIn('Zhenchao Jin', musicdl.__copyright__)


'''TestCliBranding'''
class TestCliBranding(unittest.TestCase):
    def test_cli_command_name(self):
        self.assertEqual(musicdl_module.MusicClientCMD.name, 'tunefetch')
    def test_basic_info_contains_branding_and_attribution(self):
        banner = musicdl_module.BASIC_INFO
        self.assertIn('Tunefetch', banner)
        self.assertIn('musicdl', banner)
        self.assertIn('Zhenchao Jin', banner)
        self.assertIn('PolyForm Noncommercial', banner)
        self.assertIn('cart', banner)
        self.assertIn('playlist', banner)
        self.assertIn('dir', banner)
        self.assertIn('quality', banner)
    def test_str_contains_attribution(self):
        text = str(musicdl_module.MusicClient(music_sources=['NeteaseMusicClient']))
        self.assertIn('tunefetch', text)
        self.assertIn('musicdl', text)
    def test_default_output_dir(self):
        self.assertEqual(musicdl_module.DEFAULT_OUTPUT_DIR, 'tunefetch_outputs')
    def test_valid_quality_policies(self):
        self.assertEqual(musicdl_module.VALID_QUALITY_POLICIES, {'best', 'lossless', 'high320', 'standard'})


'''TestComplianceFiles'''
class TestComplianceFiles(unittest.TestCase):
    def test_notice_exists_and_has_attribution(self):
        notice_path = os.path.join(REPO_ROOT, 'NOTICE')
        self.assertTrue(os.path.isfile(notice_path))
        with open(notice_path, 'r', encoding='utf-8') as fp: content = fp.read()
        self.assertIn('PolyForm Noncommercial License 1.0.0', content)
        self.assertIn('Zhenchao Jin', content)
        self.assertIn('NONCOMMERCIAL', content)
    def test_license_file_retained(self):
        license_path = os.path.join(REPO_ROOT, 'LICENSE')
        self.assertTrue(os.path.isfile(license_path))
        with open(license_path, 'r', encoding='utf-8') as fp: content = fp.read()
        self.assertIn('PolyForm Noncommercial License 1.0.0', content)
    def test_setup_entry_points(self):
        with open(os.path.join(REPO_ROOT, 'setup.py'), 'r', encoding='utf-8') as fp: content = fp.read()
        self.assertIn("'tunefetch = musicdl.musicdl:MusicClientCMD'", content)
        self.assertIn("'musicdl = musicdl.musicdl:MusicClientCMD'", content)
    def test_readme_declares_fork(self):
        with open(os.path.join(REPO_ROOT, 'README.md'), 'r', encoding='utf-8') as fp: content = fp.read()
        self.assertIn('Tunefetch', content)
        self.assertIn('Zhenchao Jin', content)
        self.assertIn('NOTICE', content)
    def test_fork_notice_in_init(self):
        with open(os.path.join(REPO_ROOT, 'musicdl', '__init__.py'), 'r', encoding='utf-8') as fp: content = fp.read()
        self.assertIn('derivative work', content)
        self.assertIn('CharlesPikachu/musicdl', content)


if __name__ == '__main__':
    unittest.main()
