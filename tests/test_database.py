import pytest

from bot.database import Database


@pytest.mark.asyncio
async def test_database_users_and_stats(tmp_path):
    db = Database(tmp_path / "test.db")
    await db.init()
    try:
        lang, is_new = await db.upsert_user(101, "ali", "Ali")
        assert lang == "ar"
        assert is_new is True

        await db.set_user_language(101, "en")
        assert await db.get_user_language(101) == "en"

        await db.upsert_user(202, "sara", "Sara")
        assert set(await db.get_all_user_ids()) == {101, 202}

        await db.log_download(
            user_id=101,
            platform="youtube",
            title="Test Video",
            url="https://youtu.be/abc",
            media_type="video",
            quality="1080p",
            file_size_bytes=50_000_000,
            status="success",
        )
        await db.log_download(
            user_id=202,
            platform="tiktok",
            url="https://vt.tiktok.com/xyz",
            media_type="video",
            status="success",
        )
        await db.log_download(
            user_id=202,
            platform="instagram",
            url="https://instagram.com/p/priv",
            media_type="video",
            status="failed",
            error="Private account",
        )

        stats = await db.get_stats()
        assert stats.total_users == 2
        assert stats.users_24h == 2
        assert stats.total_downloads == 2
        assert stats.downloads_24h == 2
        assert stats.failed_downloads == 1
        assert stats.by_platform["youtube"] == 1
        assert stats.by_platform["tiktok"] == 1

        summaries, total = await db.get_users_download_summary(limit=10, offset=0)
        assert total == 2
        assert len(summaries) == 2
        by_uid = {s.user_id: s for s in summaries}
        assert by_uid[101].success_count == 1
        assert by_uid[101].total_bytes == 50_000_000
        assert by_uid[202].success_count == 1
        assert by_uid[202].failed_count == 1

        detail = await db.get_user_detail(202)
        assert detail is not None
        assert detail.by_platform["tiktok"] == 1
        assert len(detail.recent_downloads) == 2

        # Global default quota test
        await db.set_default_quotas(video_limit=2, mb_limit=100)
        q101 = await db.get_user_quota_status(101)
        assert not q101.is_custom
        assert q101.video_limit == 2
        assert q101.mb_limit == 100
        assert q101.used_videos_24h == 1
        assert not q101.video_exceeded

        # Per-user custom quota override test
        await db.set_user_quota(101, video_limit=1, mb_limit=40)
        q101_custom = await db.get_user_quota_status(101)
        assert q101_custom.is_custom
        assert q101_custom.video_exceeded
        assert q101_custom.mb_exceeded

        # Reset custom quota back to default
        await db.set_user_quota(101, None, None, reset=True)
        q101_reset = await db.get_user_quota_status(101)
        assert not q101_reset.is_custom
        assert q101_reset.video_limit == 2

        # History query (all + single user)
        all_hist, all_total = await db.get_download_history(user_id=None, limit=10)
        assert all_total == 3
        assert len(all_hist) == 3

        u101_hist, u101_total = await db.get_download_history(user_id=101, limit=10)
        assert u101_total == 1
        assert u101_hist[0].title == "Test Video"
        assert u101_hist[0].url == "https://youtu.be/abc"

        # Ban, approval, extra admins, cache & runtime settings
        await db.set_user_ban(202, True, "spam")
        rec202 = await db.get_user_record(202)
        assert rec202["is_banned"] == 1
        assert rec202["ban_reason"] == "spam"

        await db.add_admin(101, added_by=1, note="helper")
        assert await db.is_admin(101, {999}) is True
        assert await db.remove_admin(101) is True
        assert await db.is_admin(101, {999}) is False

        await db.save_cached_media(
            cache_key="mtproto|youtube|https://youtu.be/abc|720p",
            platform="youtube",
            url="https://youtu.be/abc",
            quality="720p",
            media_type="video",
            title="Test Video",
            channel="MyChannel",
            file_id="FAKE_FILE_ID",
            file_size_bytes=10_000_000,
        )
        cached = await db.get_cached_media("mtproto|youtube|https://youtu.be/abc|720p")
        assert cached is not None and cached.file_id == "FAKE_FILE_ID"
        await db.record_cache_hit("mtproto|youtube|https://youtu.be/abc|720p", 10_000_000)
        assert (await db.get_stats()).cache_saved_bytes == 20_000_000
    finally:
        await db.close()
