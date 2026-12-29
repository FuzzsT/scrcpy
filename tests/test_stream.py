import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from aio_stream import (Relay, PROFILES, ffmpeg_args, vlc_args, parse_audio_devices, private_ipv4, FFMPEG_SHA256)


class StreamTests(unittest.TestCase):
    def test_ffmpeg_capture_sources(self):
        for profile in PROFILES:
            args=ffmpeg_args(profile,12345)
            self.assertIn('desktop',args)
            self.assertIn('libx264',args)
            self.assertIn('-an',args)
            self.assertEqual(args[-1],'udp://127.0.0.1:12345?pkt_size=1316')
        args=ffmpeg_args('1080p / 30 fps',12345,hwnd=123456,audio='Stereo Mix (Realtek)')
        self.assertIn('hwnd=123456',args)
        self.assertIn('audio=Stereo Mix (Realtek)',args)
        self.assertIn('1:a:0',args)
        self.assertIn('aac',args)
        with self.assertRaises(ValueError):
            ffmpeg_args('720p / 30 fps',0)

    def test_vlc_playlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'my playlist.m3u'
            path.write_text('#EXTM3U\n')
            args=vlc_args('720p / 30 fps',12345,path)
            self.assertIn('--sout-keep',args)
            self.assertIn('--no-one-instance',args)
            self.assertTrue(any('access=udp,mux=ts,dst=127.0.0.1:12345' in x for x in args))
            self.assertEqual(args[-1],str(path.resolve()))

    def test_audio_and_lan(self):
        self.assertEqual(parse_audio_devices('[dshow] "Stereo Mix" (audio)\n[dshow] "Camera" (video)\n[dshow] "Stereo Mix" (audio)'),['Stereo Mix'])
        self.assertEqual(private_ipv4('192.168.1.3'),'192.168.1.3')
        for ip in ['0.0.0.0','8.8.8.8','127.0.0.1']:
            with self.assertRaises(ValueError):
                private_ipv4(ip)
        self.assertEqual(len(FFMPEG_SHA256),64)

    def test_relay_loopback(self):
        relay=Relay('127.0.0.1',_test_loopback=True)
        try:
            base=relay.url.split('/live/')[0]
            with self.assertRaises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(base+'/wrong.ts',timeout=3)
            self.assertEqual(exc.exception.code,404)
            packet=(b'\x47'+b'\0'*187)*7
            with urllib.request.urlopen(relay.url,timeout=3) as response:
                self.assertEqual(response.headers['Content-Type'],'video/mp2t')
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sender:
                    sender.sendto(packet,('127.0.0.1',relay.udp_port))
                self.assertEqual(response.read(len(packet)),packet)
                self.assertEqual(relay.stats()[0],len(packet))
        finally:
            relay.close()
