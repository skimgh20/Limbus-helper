"""이미지 처리: PNG 디코딩·확대(bilinear)·OCR 전 자동 확대."""

import os
import struct
import sys
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import imaging


def make_image(w=6, h=4, seed=7):
    rgb = bytes((i * 37 + seed * 11) % 256 for i in range(w * h * 3))
    return imaging.PixelImage(w, h, rgb)


def _chunk(tag, payload):
    body = tag + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(
        ">I", zlib.crc32(body) & 0xFFFFFFFF)


def encode_png(img, color_type=2, filter_type=0, split_idat=False):
    """테스트용 PNG 인코더 (RGB=2 / RGBA=6, 필터 0~4)."""
    bpp = 3 if color_type == 2 else 4
    stride = img.width * bpp
    rows = []
    prev = bytearray(stride)
    for y in range(img.height):
        raw = bytearray()
        for x in range(img.width):
            s = (y * img.width + x) * 3
            raw += img.rgb[s:s + 3]
            if color_type == 6:
                raw.append(255)
        line = bytearray(stride)
        for i in range(stride):
            a = raw[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if filter_type == 0:
                pred = 0
            elif filter_type == 1:
                pred = a
            elif filter_type == 2:
                pred = b
            elif filter_type == 3:
                pred = (a + b) // 2
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            line[i] = (raw[i] - pred) & 0xFF
        rows.append(bytes([filter_type]) + bytes(line))
        prev = raw
    compressed = zlib.compress(b"".join(rows), 6)
    ihdr = struct.pack(">IIBBBBB", img.width, img.height, 8, color_type, 0, 0, 0)
    if split_idat and len(compressed) > 2:
        half = len(compressed) // 2
        idat = _chunk(b"IDAT", compressed[:half]) + _chunk(b"IDAT", compressed[half:])
    else:
        idat = _chunk(b"IDAT", compressed)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + idat + _chunk(b"IEND", b"")


class PngTest(unittest.TestCase):
    def test_png_roundtrip(self):
        img = make_image()
        decoded = imaging.decode_png_bytes(img.to_png())
        self.assertEqual((decoded.width, decoded.height), (img.width, img.height))
        self.assertEqual(decoded.rgb, img.rgb)

    def test_all_filter_types_and_rgba(self):
        img = make_image(8, 5, seed=3)
        for color_type in (2, 6):
            for ftype in range(5):
                data = encode_png(img, color_type=color_type, filter_type=ftype,
                                  split_idat=True)
                decoded = imaging.decode_png_bytes(data)
                self.assertEqual(decoded.rgb, img.rgb,
                                 f"color={color_type} filter={ftype}")

    def test_invalid_png_raises(self):
        with self.assertRaises(imaging.ImageError):
            imaging.decode_png_bytes(b"not a png")
        with self.assertRaises(imaging.ImageError):
            imaging.decode_png_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)

    def test_truncated_png_raises(self):
        data = make_image().to_png()
        with self.assertRaises(imaging.ImageError):
            imaging.decode_png_bytes(data[:len(data) // 2])


class UpscaleTest(unittest.TestCase):
    def test_upscale_doubles_size_and_interpolates(self):
        img = imaging.PixelImage(2, 2, bytes([0, 0, 0, 255, 255, 255,
                                              255, 255, 255, 0, 0, 0]))
        big = imaging.upscale(img, 2.0)
        self.assertEqual((big.width, big.height), (4, 4))
        self.assertEqual(len(big.rgb), 4 * 4 * 3)

    def test_upscale_factor_floor_returns_original(self):
        img = make_image()
        self.assertIs(imaging.upscale(img, 1.0), img)
        self.assertIs(imaging.upscale(img, 0.5), img)

    def test_upscale_respects_max_pixels(self):
        img = make_image(100, 100)
        big = imaging.upscale(img, 10.0, max_pixels=40_000)
        self.assertLessEqual(big.width * big.height, 40_000)

    def test_upscale_invalid_factor(self):
        with self.assertRaises(imaging.ImageError):
            imaging.upscale(make_image(), "abc")

    def test_prepare_for_ocr_small_window_upscaled_2x(self):
        # 작은 스팀 창(예: 800x500) → 최소 2배 확대
        img = make_image(800, 500, seed=1)
        out = imaging.prepare_for_ocr(img)
        self.assertIsNot(out, img)
        self.assertGreaterEqual(out.width, 1600)
        self.assertAlmostEqual(out.width / 800.0, 2.0, places=1)

    def test_prepare_for_ocr_tall_window(self):
        img = make_image(1000, 560, seed=2)  # 가로 1100·세로 620 미만
        out = imaging.prepare_for_ocr(img)
        self.assertIsNot(out, img)
        self.assertGreaterEqual(out.height, 620)
        self.assertGreaterEqual(out.width / 1000.0, 2.0 - 0.05)

    def test_prepare_for_ocr_large_image_unchanged(self):
        img = make_image(1920, 1080, seed=3)
        self.assertIs(imaging.prepare_for_ocr(img), img)

    def test_prepare_for_ocr_phone_original_unchanged(self):
        # ADB 원본 1080x2400(2.59M 픽셀)은 이미 커서 확대하지 않는다
        img = make_image(1080, 2400, seed=4)
        self.assertIs(imaging.prepare_for_ocr(img), img)


class CropAndFileTest(unittest.TestCase):
    def test_crop_clamps(self):
        img = make_image(10, 10)
        cropped = img.crop(-5, -5, 100, 100)
        self.assertEqual((cropped.width, cropped.height), (10, 10))

    def test_load_image_file_png(self):
        import tempfile
        img = make_image(5, 5)
        fd, path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            img.save_png(path)
            loaded = imaging.load_image_file(path)
            self.assertEqual(loaded.rgb, img.rgb)
        finally:
            os.unlink(path)

    def test_load_unknown_file_raises(self):
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".bin")
        os.close(fd)
        try:
            with open(path, "wb") as f:
                f.write(b"hello")
            with self.assertRaises(imaging.ImageError):
                imaging.load_image_file(path)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
