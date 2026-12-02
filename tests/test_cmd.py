'''
Function:
    Tests for command building utils (musicdl.modules.utils.cmd)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import tempfile
import unittest
from unittest.mock import patch
from musicdl.modules import (
    CmdArg, CmdOp, CommandBuilder, CommandModsApplier, FFmpegCommandFactory, FFprobeCommandFactory, MetaflacCommandFactory,
    NM3U8DLRECommandFactory, MP4BoxCommandFactory, Mp4DecryptCommandFactory, AmdecryptCommandFactory, FFprobeAudioCodecCommand,
    ExtractAudioFromVideoFFmpegCommand, ConvertImageToJpegFFmpegCommand, FFmpegDecryptRemuxCommand, MetaflacBlockCommand,
    MetaflacListPictureCommand, MetaflacRemovePictureCommand, MetaflacExportPictureCommand, MetaflacImportPictureCommand,
    NM3U8DLREDownloadCommand, MP4BoxAddCommand, Mp4DecryptCommand, AmdecryptCommand,
)


'''TestCommandBuilderCore'''
class TestCommandBuilderCore(unittest.TestCase):
    def test_flag_appends_key_only_arg(self):
        builder = CommandBuilder('ffmpeg').flag('-y')
        self.assertEqual(builder.args, [CmdArg(key='-y', value=None)])
        self.assertEqual(builder.tolist(), ['ffmpeg', '-y'])
    def test_opt_coerces_value_to_str(self):
        builder = CommandBuilder('ffmpeg').opt('-q:v', 3)
        self.assertEqual(builder.args, [CmdArg(key='-q:v', value='3')])
        self.assertEqual(builder.tolist(), ['ffmpeg', '-q:v', '3'])
    def test_inlineopt_embeds_separator(self):
        builder = CommandBuilder('metaflac').inlineopt('--export-picture-to', 'out.png')
        self.assertEqual(builder.args, [CmdArg(key='--export-picture-to=out.png', value=None)])
        self.assertEqual(builder.tolist(), ['metaflac', '--export-picture-to=out.png'])
        self.assertEqual(CommandBuilder('x').inlineopt('-a', '1', sep=':').tolist(), ['x', '-a:1'])
    def test_positional_coerces_and_flattens(self):
        builder = CommandBuilder('ffprobe').positional(123)
        self.assertEqual(builder.args, [CmdArg(key=None, value='123')])
        self.assertEqual(builder.tolist(), ['ffprobe', '123'])
    def test_add_dispatches_to_flag_or_opt(self):
        self.assertEqual(CommandBuilder('x').add('-y').tolist(), ['x', '-y'])
        self.assertEqual(CommandBuilder('x').add('-i', 'a.mp4').tolist(), ['x', '-i', 'a.mp4'])
    def test_methods_chain_and_return_self(self):
        builder = CommandBuilder('x')
        self.assertIs(builder.flag('-y'), builder)
        self.assertIs(builder.opt('-i', 'a'), builder)
        self.assertIs(builder.positional('b'), builder)
    def test_tolist_mixed_flatten_order(self):
        builder = CommandBuilder('prog').flag('-y').opt('-i', 'in').positional('out').inlineopt('-a', '1')
        self.assertEqual(builder.tolist(), ['prog', '-y', '-i', 'in', 'out', '-a=1'])
    def test_repr_contains_list(self):
        self.assertEqual(repr(CommandBuilder('x').flag('-y')), "CommandBuilder(['x', '-y'])")


'''TestCommandBuilderMutations'''
class TestCommandBuilderMutations(unittest.TestCase):
    def _sample(self):
        return CommandBuilder('prog').opt('-v', 'error').flag('-y').opt('-i', 'a.mp4').positional('out.mp3')
    def test_set_replaces_first_occurrence(self):
        builder = self._sample().set('-v', 'debug')
        self.assertEqual(builder.tolist(), ['prog', '-v', 'debug', '-y', '-i', 'a.mp4', 'out.mp3'])
    def test_set_with_occurrence_targets_nth_match(self):
        builder = CommandBuilder('prog').opt('-k', 'a').opt('-k', 'b').set('-k', 'c', occurrence=1)
        self.assertEqual(builder.tolist(), ['prog', '-k', 'a', '-k', 'c'])
    def test_set_none_clears_value(self):
        builder = CommandBuilder('prog').opt('-k', 'a').set('-k', None)
        self.assertEqual(builder.tolist(), ['prog', '-k'])
    def test_set_missing_appends_before_output_by_default(self):
        builder = self._sample().set('-novel', '1')
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-y', '-i', 'a.mp4', '-novel', '1', 'out.mp3'])
    def test_set_missing_without_append_is_noop(self):
        builder = self._sample().set('-novel', '1', append_if_missing=False)
        self.assertNotIn('-novel', builder.tolist())
    def test_remove_all_and_single(self):
        builder = CommandBuilder('prog').opt('-k', '1').flag('-y').opt('-k', '2')
        self.assertEqual(builder.remove('-k').tolist(), ['prog', '-y'])
        builder = CommandBuilder('prog').opt('-k', '1').flag('-y').opt('-k', '2')
        self.assertEqual(builder.remove('-k', remove_all=False).tolist(), ['prog', '-y', '-k', '2'])
    def test_remove_missing_is_noop(self):
        builder = self._sample()
        self.assertEqual(builder.remove('-nope').tolist(), builder.tolist())
    def test_insertbeforeoutput_lands_before_last_positional(self):
        builder = self._sample().insertbeforeoutput('-extra', 'x')
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-y', '-i', 'a.mp4', '-extra', 'x', 'out.mp3'])
    def test_insertbeforeoutput_without_positional_appends(self):
        builder = CommandBuilder('prog').flag('-y').insertbeforeoutput('-k', 'v')
        self.assertEqual(builder.tolist(), ['prog', '-y', '-k', 'v'])
    def test_insertpositionalbeforeoutput(self):
        builder = CommandBuilder('prog').positional('a').flag('-y').insertpositionalbeforeoutput('b')
        self.assertEqual(builder.tolist(), ['prog', 'b', 'a', '-y'])
    def test_insertbeforeoutput_none_value_stays_flag(self):
        builder = self._sample().insertbeforeoutput('-flag')
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-y', '-i', 'a.mp4', '-flag', 'out.mp3'])


'''TestCommandModsApplierDict'''
class TestCommandModsApplierDict(unittest.TestCase):
    def _builder(self):
        return CommandBuilder('prog').opt('-v', 'error').positional('out')
    def test_none_and_empty_mods_are_noop(self):
        for mods in (None, {}, []):
            builder = self._builder()
            self.assertIs(CommandModsApplier.apply(builder, mods), builder)
            self.assertEqual(builder.tolist(), ['prog', '-v', 'error', 'out'])
    def test_callable_mods_invoked_with_builder(self):
        seen = []
        builder = self._builder()
        def mods(b): seen.append(b); b.flag('-y')
        CommandModsApplier.apply(builder, mods)
        self.assertEqual(seen, [builder])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', 'out', '-y'])
    def test_dict_false_removes_true_inserts_before_output(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'-v': False, '-y': True})
        self.assertEqual(builder.tolist(), ['prog', '-y', 'out'])
    def test_dict_true_on_existing_key_is_noop(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'-v': True})
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', 'out'])
    def test_dict_value_sets(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'-v': 'debug'})
        self.assertEqual(builder.tolist(), ['prog', '-v', 'debug', 'out'])
    def test_reserved_keys_skipped_in_plain_loop(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'-v': 'debug', '__remove__': [], '__add__': [], '__before_output__': []})
        self.assertEqual(builder.tolist(), ['prog', '-v', 'debug', 'out'])
    def test_remove_variants(self):
        builder = CommandBuilder('prog').opt('-a', '1').opt('-b', '2').opt('-c', '3').opt('-d', '4')
        CommandModsApplier.apply(builder, {'__remove__': ['-a', ('-b',), ('-c', False), {'key': '-d', 'remove_all': True}]})
        self.assertEqual(builder.tolist(), ['prog'])
    def test_remove_invalid_item_raises(self):
        with self.assertRaises(TypeError):
            CommandModsApplier.apply(self._builder(), {'__remove__': [123]})
    def test_add_variants(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'__add__': [('-y',), ('-i', 'in'), {'key': '-x', 'value': '1'}]})
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', 'out', '-y', '-i', 'in', '-x', '1'])
    def test_add_length3_tuple_raises(self):
        with self.assertRaises(ValueError):
            CommandModsApplier.apply(self._builder(), {'__add__': [('-a', 'b', 'c')]})
    def test_add_invalid_item_raises(self):
        with self.assertRaises(TypeError):
            CommandModsApplier.apply(self._builder(), {'__add__': [123]})
    def test_before_output_inserts_before_positional(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, {'__before_output__': [('-y',), ('-i', 'in')]})
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-y', '-i', 'in', 'out'])
    def test_unsupported_mods_type_raises(self):
        for mods in (123, 4.5, '-y'):
            with self.assertRaises(TypeError):
                CommandModsApplier.apply(self._builder(), mods)


'''TestCommandModsApplierOps'''
class TestCommandModsApplierOps(unittest.TestCase):
    def _builder(self):
        return CommandBuilder('prog').opt('-v', 'error').opt('-k', 'a').opt('-k', 'b').positional('out')
    def test_cmdop_set_add_remove_beforeoutput(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, [CmdOp.set('-v', 'debug'), CmdOp.add('-y'), CmdOp.remove('-k'), CmdOp.beforeoutput('-x', '1')])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'debug', '-x', '1', 'out', '-y'])
    def test_cmdop_set_occurrence(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, [CmdOp.set('-k', 'z', occurrence=1)])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-k', 'a', '-k', 'z', 'out'])
    def test_cmdop_remove_not_all(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, [CmdOp.remove('-k', remove_all=False)])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-k', 'b', 'out'])
    def test_tuple_forms_with_defaults(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, [('set', '-v', 'debug'), ('add', '-y'), ('remove', '-k', None, 0, False), ('before_output', '-x', '1')])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'debug', '-k', 'b', '-x', '1', 'out', '-y'])
    def test_mapping_op_form(self):
        builder = self._builder()
        CommandModsApplier.apply(builder, [{'op': 'set', 'key': '-k', 'value': 'z', 'occurrence': 1}, {'op': 'add', 'key': '-y'}])
        self.assertEqual(builder.tolist(), ['prog', '-v', 'error', '-k', 'a', '-k', 'z', 'out', '-y'])
    def test_unknown_op_raises(self):
        for op_item in ([('frobnicate', '-k')], [{'op': 'frobnicate'}], [CmdOp(op='frobnicate', key='-k')]):
            with self.assertRaises(ValueError):
                CommandModsApplier.apply(self._builder(), op_item)
    def test_unsupported_op_item_raises(self):
        with self.assertRaises(TypeError):
            CommandModsApplier.apply(self._builder(), [123])


'''TestFFmpegCommandFactories'''
class TestFFmpegCommandFactories(unittest.TestCase):
    def test_factory_default_and_custom_executable(self):
        self.assertEqual(FFmpegCommandFactory().newbuilder().executable, 'ffmpeg')
        self.assertEqual(FFprobeCommandFactory().newbuilder().executable, 'ffprobe')
        self.assertEqual(MetaflacCommandFactory(executable='mflac').newbuilder().executable, 'mflac')
        self.assertEqual(NM3U8DLRECommandFactory().newbuilder().executable, 'N_m3u8DL-RE')
        self.assertEqual(MP4BoxCommandFactory().newbuilder().executable, 'MP4Box')
        self.assertEqual(Mp4DecryptCommandFactory().newbuilder().executable, 'mp4decrypt')
        self.assertEqual(AmdecryptCommandFactory().newbuilder().executable, 'amdecrypt')
    def test_extract_audio_default_command(self):
        cmd = ExtractAudioFromVideoFFmpegCommand().build('in.mp4', 'out.m4a')
        self.assertEqual(cmd, ['ffmpeg', '-v', 'error', '-y', '-i', 'in.mp4', '-vn', '-map', '0:a:0', '-c:a', 'copy', 'out.m4a'])
    def test_extract_audio_with_mods(self):
        cmd = ExtractAudioFromVideoFFmpegCommand().build('in.mp4', 'out.m4a', mods=lambda b: b.flag('-nostdin'))
        self.assertEqual(cmd[0], 'ffmpeg')
        self.assertEqual(cmd[-1], '-nostdin')
        self.assertIn('out.m4a', cmd)
    def test_convert_image_to_jpeg_variants(self):
        base = ConvertImageToJpegFFmpegCommand().build('in.png', 'out.jpg')
        self.assertEqual(base, ['ffmpeg', '-y', '-v', 'error', '-i', 'in.png', '-q:v', '3', '-pix_fmt', 'yuvj420p', 'out.jpg'])
        scaled = ConvertImageToJpegFFmpegCommand().build('in.png', 'out.jpg', scale='1280:-1', quality=5, pix_fmt='rgb24')
        self.assertEqual(scaled, ['ffmpeg', '-y', '-v', 'error', '-i', 'in.png', '-vf', '1280:-1', '-q:v', '5', '-pix_fmt', 'rgb24', 'out.jpg'])
    def test_ffmpeg_decrypt_remux_key_and_options(self):
        nokey = FFmpegDecryptRemuxCommand().build('in.bin', 'out.m4a')
        self.assertNotIn('-decryption_key', nokey)
        self.assertEqual(nokey[0:3], ['ffmpeg', '-loglevel', 'error'])
        withkey = FFmpegDecryptRemuxCommand().build('in.bin', 'out.m4a', decryption_key='deadbeef', loglevel='info', codec='aac', movflags='+faststart')
        self.assertEqual(withkey, ['ffmpeg', '-loglevel', 'info', '-y', '-decryption_key', 'deadbeef', '-i', 'in.bin', '-c', 'aac', '-movflags', '+faststart', 'out.m4a'])
    def test_ffprobe_audio_codec_command(self):
        cmd = FFprobeAudioCodecCommand().build('song.m4a')
        self.assertEqual(cmd, ['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_name', '-of', 'json', 'song.m4a'])


'''TestMetaflacCommands'''
class TestMetaflacCommands(unittest.TestCase):
    def test_block_command_custom_flags(self):
        cmd = MetaflacBlockCommand().build('a.flac', '--list', block_type='SEEKTABLE')
        self.assertEqual(cmd, ['metaflac', '--list', '--block-type', 'SEEKTABLE', 'a.flac'])
    def test_list_picture_command(self):
        self.assertEqual(MetaflacListPictureCommand().build('a.flac'), ['metaflac', '--list', '--block-type', 'PICTURE', 'a.flac'])
    def test_remove_picture_command(self):
        self.assertEqual(MetaflacRemovePictureCommand().build('a.flac'), ['metaflac', '--remove', '--block-type', 'PICTURE', 'a.flac'])
    def test_export_picture_command(self):
        self.assertEqual(MetaflacExportPictureCommand().build('a.flac', 'cover.jpg'), ['metaflac', '--export-picture-to=cover.jpg', 'a.flac'])
    def test_buildpicturespec_format(self):
        spec = MetaflacImportPictureCommand.buildpicturespec('cover.png', picture_type=4, mime='image/png', description='d', extra='x')
        self.assertEqual(spec, '4|image/png|d|x|cover.png')
    def test_import_picture_command(self):
        cmd = MetaflacImportPictureCommand().build('a.flac', 'cover.png', picture_type=4, mime='image/png', description='d', extra='x')
        self.assertEqual(cmd, ['metaflac', '--import-picture-from=4|image/png|d|x|cover.png', 'a.flac'])


'''TestNM3U8DLRECommands'''
class TestNM3U8DLRECommands(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.download_path = os.path.join(self.tmpdir, 'song.m4a')
        self.log_path = os.path.join(self.tmpdir, 'logs', 'run.log')
    def test_build_with_explicit_ffmpeg_and_defaults(self):
        cmd = NM3U8DLREDownloadCommand().build('http://s/x.m3u8', self.download_path, self.log_path, ffmpeg_binary_path='ffx')
        self.assertEqual(cmd[0], 'N_m3u8DL-RE')
        self.assertEqual(cmd[1], 'http://s/x.m3u8')
        self.assertIn('--binary-merge', cmd)
        self.assertEqual(cmd[cmd.index('--ffmpeg-binary-path') + 1], 'ffx')
        self.assertEqual(cmd[cmd.index('--save-name') + 1], 'song')
        self.assertEqual(cmd[cmd.index('--save-dir') + 1], self.tmpdir)
        self.assertEqual(cmd[cmd.index('--tmp-dir') + 1], self.tmpdir)
        self.assertEqual(cmd[cmd.index('--log-file-path') + 1], self.log_path)
        self.assertIn('--auto-select', cmd)
        self.assertNotIn('--save-pattern', cmd)
    def test_build_auto_select_off_and_save_pattern_and_tmp_dir(self):
        cmd = NM3U8DLREDownloadCommand().build('http://s/x.m3u8', self.download_path, self.log_path, ffmpeg_binary_path='ffx', auto_select=False, save_pattern='v{no}', tmp_dir=self.tmpdir)
        self.assertNotIn('--auto-select', cmd)
        self.assertEqual(cmd[cmd.index('--save-pattern') + 1], 'v{no}')
        self.assertEqual(cmd[cmd.index('--tmp-dir') + 1], self.tmpdir)
    def test_build_ffmpeg_fallback_via_shutil_which(self):
        with patch('shutil.which', return_value='C:/tools/ffmpeg.exe') as mocked:
            cmd = NM3U8DLREDownloadCommand().build('http://s/x.m3u8', self.download_path, self.log_path)
            mocked.assert_called_once_with('ffmpeg')
        self.assertEqual(cmd[cmd.index('--ffmpeg-binary-path') + 1], 'C:/tools/ffmpeg.exe')
    def test_build_accepts_path_objects(self):
        from pathlib import Path
        cmd = NM3U8DLREDownloadCommand().build('http://s/x.m3u8', Path(self.download_path), Path(self.log_path), ffmpeg_binary_path='ffx')
        self.assertEqual(cmd[1], 'http://s/x.m3u8')
        self.assertEqual(cmd[cmd.index('--save-name') + 1], 'song')
    def test_addkeyafterretry_invalid_inputs_return_empty_dict(self):
        for bad in ('', None, 123):
            self.assertEqual(NM3U8DLREDownloadCommand.addkeyafterretry(bad), {})
    def test_addkeyafterretry_appends_when_no_retry_count(self):
        mods = NM3U8DLREDownloadCommand.addkeyafterretry('KEY')
        self.assertTrue(callable(mods))
        builder = CommandBuilder('N_m3u8DL-RE').opt('--save-name', 's')
        mods(builder)
        self.assertEqual(builder.tolist(), ['N_m3u8DL-RE', '--save-name', 's', '--key', 'KEY'])
    def test_addkeyafterretry_inserts_after_retry_count(self):
        mods = NM3U8DLREDownloadCommand.addkeyafterretry('KEY')
        builder = CommandBuilder('N_m3u8DL-RE').opt('--download-retry-count', '5').positional('out')
        mods(builder)
        self.assertEqual(builder.tolist(), ['N_m3u8DL-RE', '--download-retry-count', '5', '--key', 'KEY', 'out'])
    def test_addkeyafterretry_replaces_existing_key(self):
        mods = NM3U8DLREDownloadCommand.addkeyafterretry('NEW')
        builder = CommandBuilder('N_m3u8DL-RE').opt('--key', 'OLD').opt('--download-retry-count', '5')
        mods(builder)
        self.assertEqual(builder.tolist(), ['N_m3u8DL-RE', '--download-retry-count', '5', '--key', 'NEW'])


'''TestMP4BoxAndDecryptCommands'''
class TestMP4BoxAndDecryptCommands(unittest.TestCase):
    def test_mp4box_add_defaults(self):
        cmd = MP4BoxAddCommand().build('in.m4a', 'out.m4a', itags='tag1')
        self.assertEqual(cmd, ['MP4Box', '-quiet', '-add', 'in.m4a', '-itags', 'tag1', '-keep-utc', '-new', 'out.m4a'])
    def test_mp4box_add_quiet_off_omits_none_itags(self):
        cmd = MP4BoxAddCommand().build('in.m4a', 'out.m4a', quiet=False)
        self.assertNotIn('-quiet', cmd)
        self.assertNotIn('-itags', cmd)
    def test_mp4box_add_mods_remove_itags(self):
        cmd = MP4BoxAddCommand().build('in.m4a', 'out.m4a', mods={'-itags': False})
        self.assertNotIn('-itags', cmd)
    def test_mp4decrypt_no_keys(self):
        self.assertEqual(Mp4DecryptCommand().build('in.m4a', 'out.m4a'), ['mp4decrypt', 'in.m4a', 'out.m4a'])
    def test_mp4decrypt_repeated_keys(self):
        cmd = Mp4DecryptCommand().build('in.m4a', 'out.m4a', keys=['k1', 'k2'])
        self.assertEqual(cmd, ['mp4decrypt', '--key', 'k1', '--key', 'k2', 'in.m4a', 'out.m4a'])
    def test_amdecrypt_positional_order_and_which_fallback(self):
        with patch('shutil.which', return_value=None):
            cmd = AmdecryptCommand().build('http://ip', 'mid', 'fk', 'in.m4a', 'out.m4a')
        self.assertEqual(cmd, ['amdecrypt', 'http://ip', 'mp4decrypt', 'mid', 'fk', 'in.m4a', 'out.m4a'])
    def test_amdecrypt_explicit_binary(self):
        cmd = AmdecryptCommand().build('http://ip', 'mid', 'fk', 'in.m4a', 'out.m4a', mp4decrypt_binary_path='C:/bin/mp4decrypt.exe')
        self.assertEqual(cmd[2], 'C:/bin/mp4decrypt.exe')


if __name__ == '__main__':
    unittest.main()
