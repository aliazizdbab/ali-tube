import pytest

from bot.services.platform import Platform, detect_platform_from_url, extract_supported_link


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", Platform.YOUTUBE),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", Platform.YOUTUBE),
        ("https://youtube.com/shorts/abcdef12345", Platform.YOUTUBE),
        ("https://music.youtube.com/watch?v=dQw4w9WgXcQ", Platform.YOUTUBE),
        ("https://www.instagram.com/reel/Cxyz12345/", Platform.INSTAGRAM),
        ("https://instagram.com/p/Cxyz12345/?igsh=123", Platform.INSTAGRAM),
        ("https://www.threads.net/@user/post/Cxyz12345", Platform.THREADS),
        ("https://www.threads.com/@user/post/Cxyz12345", Platform.THREADS),
        ("https://www.tiktok.com/@user/video/1234567890", Platform.TIKTOK),
        ("https://vm.tiktok.com/ZM6abcdef/", Platform.TIKTOK),
        ("https://vt.tiktok.com/ZS2abcdef/", Platform.TIKTOK),
        ("https://www.snapchat.com/spotlight/W7_EDlXWTBiXAEEniNoMPwAAY", Platform.SNAPCHAT),
        ("https://t.snapchat.com/AbCdEfGh", Platform.SNAPCHAT),
        ("https://story.snapchat.com/s/username", Platform.SNAPCHAT),
        ("https://example.com/video.mp4", None),
        ("not-a-url", None),
    ],
)
def test_detect_platform_from_url(url, expected):
    assert detect_platform_from_url(url) == expected


def test_extract_supported_link_from_mixed_text():
    text = "شوف هذا المقطع الرائع https://vt.tiktok.com/ZS2abcdef/! رهيب"
    link = extract_supported_link(text)
    assert link is not None
    assert link.platform == Platform.TIKTOK
    assert link.url == "https://vt.tiktok.com/ZS2abcdef/"


def test_extract_supported_link_ignores_unsupported():
    assert extract_supported_link("Check https://google.com and https://github.com") is None
