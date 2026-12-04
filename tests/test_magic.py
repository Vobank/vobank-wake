import socket
import unittest

from vobank_wake import magic, qr


class ParseMac(unittest.TestCase):
    def test_formats(self):
        want = bytes.fromhex("aabbccddeeff")
        for s in ("aa:bb:cc:dd:ee:ff", "AA-BB-CC-DD-EE-FF", "aabbccddeeff", " aa:bb:cc:dd:ee:ff\n"):
            self.assertEqual(magic.parse_mac(s), want, s)

    def test_rejects(self):
        for s in ("", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:ff:00", "aa:bb-cc:dd:ee:ff", "gg:bb:cc:dd:ee:ff",
                  "aabbccddeef", "a:b:c:d:e:f", "aabb.ccdd.eeff"):
            with self.assertRaises(ValueError, msg=s):
                magic.parse_mac(s)

    def test_format(self):
        self.assertEqual(magic.format_mac(bytes.fromhex("0a0b0c0d0e0f")), "0a:0b:0c:0d:0e:0f")


class Packet(unittest.TestCase):
    def test_bytes(self):
        p = magic.build_packet("01:02:03:04:05:06")
        self.assertEqual(len(p), 102)
        self.assertEqual(p[:6], b"\xff" * 6)
        self.assertEqual(p[6:], bytes([1, 2, 3, 4, 5, 6]) * 16)

    def test_send_to_fake_listener(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))
        srv.settimeout(2)
        try:
            port = srv.getsockname()[1]
            slept = []
            magic.send_magic("01:02:03:04:05:06", count=3, interval=1.0, destinations=[("127.0.0.1", port)],
                             sleep=slept.append)
            got = [srv.recvfrom(256)[0] for _ in range(3)]
        finally:
            srv.close()
        self.assertEqual(got, [magic.build_packet("01:02:03:04:05:06")] * 3)
        self.assertEqual(slept, [1.0, 1.0])   # between rounds only

    def test_bad_count(self):
        with self.assertRaises(ValueError):
            magic.send_magic("01:02:03:04:05:06", count=0, destinations=[("127.0.0.1", 9)])


class QrEncoder(unittest.TestCase):
    def test_generator_polynomial(self):
        # degree 7 generator from the QR specification (as exponents of alpha: 0 87 229 146 149 238 102 21)
        self.assertEqual(qr.rs_generator(7), [1, 127, 122, 154, 164, 11, 68, 117])

    def test_format_bits(self):
        self.assertEqual(qr.format_bits(0), 0b111011111000100)   # level L, mask 0 (table in ISO 18004)
        self.assertEqual(qr.format_bits(1), 0b111001011110011)

    def test_sizes_and_limit(self):
        self.assertEqual(len(qr.encode("hi")), 21)
        self.assertEqual(len(qr.encode("x" * 134)), 41)
        with self.assertRaises(ValueError):
            qr.encode("x" * 135)

    def test_finder_pattern_and_render(self):
        m = qr.encode("http://100.64.0.1:8765/#pair=" + "A" * 43)
        n = len(m)
        for ox, oy in ((0, 0), (n - 7, 0), (0, n - 7)):
            self.assertTrue(all(m[oy][ox + i] for i in range(7)))
            self.assertFalse(m[oy + 1][ox + 1])
            self.assertTrue(m[oy + 3][ox + 3])
        self.assertTrue(qr.render(m, color=False).count("##") > 100)
        self.assertIn("▀", qr.render(m))


if __name__ == "__main__":
    unittest.main()
