import unittest
from pathlib import Path
from aio_core import parse_devices, endpoint, serial, package, mirror_args, safe_filename, PROFILES


class CoreTests(unittest.TestCase):
    def test_device_states(self):
        rows = parse_devices("List of devices attached\nabc device usb:1-1 model:Pixel_9\nxyz unauthorized\n192.168.1.5:5555 offline\n")
        self.assertEqual([x.state for x in rows], ["device", "unauthorized", "offline"])
        self.assertEqual(rows[0].model, "Pixel 9")
        self.assertEqual(rows[0].transport, "USB")

    def test_endpoints(self):
        for item in ["192.168.1.9:5555", "phone.local:4321", "[::1]:5555"]:
            self.assertEqual(endpoint(item), item)
        for item in ["127.0.0.1:0", "host:65536", "host;evil:5555", "host", "-host:5555"]:
            with self.assertRaises(ValueError):
                endpoint(item)

    def test_arguments(self):
        for profile in PROFILES:
            args = mirror_args("abc", profile, audio=False, uhid=True, record=Path("a b.mp4"))
            self.assertEqual(args[:2], ["-s", "abc"])
            self.assertEqual(args.count("--no-audio"), 1)
            self.assertIn("--keyboard=uhid", args)
            self.assertTrue(any(x.endswith("a b.mp4") for x in args))
        with self.assertRaises(ValueError):
            mirror_args("abc", "Balanced", codec="bogus")

    def test_validation(self):
        for bad in ["-a", "foo bar", "foo;bar"]:
            with self.assertRaises(ValueError):
                serial(bad)
        self.assertEqual(package("io.example.app"), "io.example.app")
        with self.assertRaises(ValueError):
            package("com.app;evil")
        self.assertEqual(safe_filename("192.168.1.2:5555"), "device-192_168_1_2_5555")


if __name__ == "__main__":
    unittest.main()
