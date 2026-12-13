from bot.services.downloader import MediaDownloader


def test_format_resolution_handles_landscape_and_vertical_shorts():
    # Landscape 1080p & 720p
    assert MediaDownloader._format_resolution({"width": 1920, "height": 1080}) == 1080
    assert MediaDownloader._format_resolution({"width": 1280, "height": 720}) == 720

    # Vertical YouTube Shorts 1080p & 720p
    assert MediaDownloader._format_resolution({"width": 1080, "height": 1920}) == 1080
    assert MediaDownloader._format_resolution({"width": 720, "height": 1280}) == 720
    assert MediaDownloader._format_resolution({"width": 480, "height": 854}) == 480
    assert MediaDownloader._format_resolution({"width": 360, "height": 640}) == 360


def test_video_codec_rank_prefers_h264():
    h264 = {"vcodec": "avc1.4D401F", "ext": "mp4", "protocol": "https"}
    vp9 = {"vcodec": "vp9", "ext": "webm", "protocol": "https"}
    av1 = {"vcodec": "av01.0.05M.08", "ext": "mp4", "protocol": "https"}
    assert MediaDownloader._video_codec_rank(h264) > MediaDownloader._video_codec_rank(vp9)
    assert MediaDownloader._video_codec_rank(vp9) > MediaDownloader._video_codec_rank(av1)
