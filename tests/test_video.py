import unittest
from aio_core import COMPAT_PROFILE, SOFTWARE_PROFILE, mirror_args, video_options


class VideoTests(unittest.TestCase):
    def test_compatibility_profile_overrides_custom_codec_and_gpu(self):
        args = mirror_args('device', COMPAT_PROFILE, codec='av1', hwdec='d3d11va', renderer='opengl', video_encoder='c2.vendor.av1', display_id='1')
        self.assertIn('--video-codec=h264', args)
        self.assertIn('--hwdec=disabled', args)
        self.assertIn('--display-id=1', args)
        self.assertNotIn('--hwdec=d3d11va', args)
        self.assertFalse(any(x.startswith('--video-encoder=') or x.startswith('--render-driver=') for x in args))
        args = mirror_args('device', SOFTWARE_PROFILE)
        self.assertIn('--render-driver=software', args)
        self.assertIn('--max-fps=30', args)

    def test_custom_options(self):
        args = mirror_args('device', 'Balanced', hwdec='d3d11va', renderer='direct3d11', display_id='0', video_encoder='c2.android.avc.encoder')
        for flag in ('--hwdec=d3d11va', '--render-driver=direct3d11', '--display-id=0', '--video-encoder=c2.android.avc.encoder'):
            self.assertIn(flag, args)
        for kw in ({'hwdec':'bad'}, {'renderer':'bad'}, {'display_id':'-1'}, {'display_id':'99999999999'}, {'video_encoder':'bad name'}):
            with self.assertRaises(ValueError):
                video_options(**kw)
