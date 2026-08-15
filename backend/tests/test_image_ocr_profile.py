from __future__ import annotations

from hashlib import sha256

from app.services.image_ocr_profile import (
    IMAGE_OCR_MAX_IMAGE_BYTES,
    IMAGE_OCR_MAX_IMAGE_DIMENSION,
    IMAGE_OCR_MAX_LINES,
    IMAGE_OCR_MAX_OUTPUT_BYTES,
    IMAGE_OCR_MAX_PIXELS,
    IMAGE_OCR_MAX_TEXT_CHARS,
    IMAGE_OCR_MAX_WORDS,
    IMAGE_OCR_POWERSHELL_SCRIPT,
    IMAGE_OCR_SCRIPT_SHA256,
    IMAGE_OCR_TIMEOUT_SECONDS,
)


def test_fixed_windows_media_ocr_profile_digest_and_limits_are_locked() -> None:
    assert sha256(IMAGE_OCR_POWERSHELL_SCRIPT.encode("utf-8")).hexdigest() == (
        IMAGE_OCR_SCRIPT_SHA256
    )
    assert IMAGE_OCR_MAX_IMAGE_BYTES == 32 * 1024 * 1024
    assert IMAGE_OCR_MAX_IMAGE_DIMENSION == 10_000
    assert IMAGE_OCR_MAX_PIXELS == 40_000_000
    assert IMAGE_OCR_MAX_TEXT_CHARS == 64_000
    assert IMAGE_OCR_MAX_LINES == 100
    assert IMAGE_OCR_MAX_WORDS == 2_000
    assert IMAGE_OCR_MAX_OUTPUT_BYTES == 4 * 1024 * 1024
    assert IMAGE_OCR_TIMEOUT_SECONDS == 45


def test_fixed_profile_uses_user_languages_and_server_owned_winrt_api() -> None:
    script = IMAGE_OCR_POWERSHELL_SCRIPT
    assert "TryCreateFromUserProfileLanguages()" in script
    assert "AvailableRecognizerLanguages" in script
    assert "Windows.Media.Ocr.OcrEngine" in script
    assert "Windows.Graphics.Imaging.BitmapDecoder" in script
    assert "$Engine.RecognizeAsync($Bitmap)" in script
    assert "PngDecoderId" in script
    assert "JpegDecoderId" in script
    assert "Get-UnionRegion" in script
    assert "traceusb.image_ocr_engine.v1" in script
    assert "ConvertTo-Json -Depth 10 -Compress" in script


def test_fixed_profile_has_no_network_download_or_model_install_surface() -> None:
    folded = IMAGE_OCR_POWERSHELL_SCRIPT.casefold()
    for forbidden in (
        "invoke-webrequest",
        "invoke-restmethod",
        "start-bitstransfer",
        "system.net.http",
        "http://",
        "https://",
        "winget",
        "choco",
        "install-language",
        "add-windowscapability",
    ):
        assert forbidden not in folded
