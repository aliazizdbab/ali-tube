from __future__ import annotations

from typing import Dict

SUPPORTED_LANGS = ("ar", "en")

STRINGS: Dict[str, Dict[str, str]] = {
    "ar": {
        "welcome": (
            "👋 أهلاً بك في **{bot_name}**!\n\n"
            "أرسل لي أي رابط فيديو وسأقوم بتحميله وإرساله لك بأعلى جودة (حتى **{max_limit}**).\n\n"
            "📌 **المنصات المدعومة:**\n"
            "• YouTube (فيديو، Shorts، واختيار الجودة أو MP3)\n"
            "• Instagram (Reels، منشورات، Carousel، وستوريات عامة)\n"
            "• Threads (فيديو وصور ومنشورات متعددة)\n"
            "• TikTok (بدون علامة مائية + صور)\n"
            "• Snapchat (Spotlight والستوريات العامة)\n\n"
            "🌐 لتغيير اللغة استخدم /lang\n"
            "❓ للمساعدة استخدم /help"
        ),
        "help": (
            "ℹ️ **طريقة استخدام {bot_name}:**\n\n"
            "1️⃣ انسخ رابط المقطع من YouTube أو Instagram أو Threads أو TikTok أو Snapchat.\n"
            "2️⃣ أرسله هنا في المحادثة الخاصة.\n"
            "3️⃣ لروابط **YouTube** اختر الجودة المناسبة أو صوت **MP3**.\n"
            "4️⃣ لباقي المنصات سيتم التحميل والإرسال تلقائياً بأفضل جودة.\n\n"
            "⚙️ **الأوامر المتاحة:**\n"
            "• `/start` — رسالة الترحيب\n"
            "• `/help` — دليل الاستخدام\n"
            "• `/lang` — تبديل اللغة (العربية / English)\n"
            "• `/quota` — عرض حصتك اليومية المتبقية\n"
            "• `/myid` — عرض رقم حسابك (User ID)"
        ),
        "my_id": "🆔 رقم حسابك في تيليجرام (User ID): `{user_id}`",
        "choose_lang": "🌐 اختر لغتك المفضلة:",
        "lang_updated": "✅ تم تغيير اللغة إلى **العربية**.",
        "unsupported_link": (
            "⚠️ لم أتعرف على رابط مدعوم في رسالتك.\n"
            "الرجاء إرسال رابط صحيح من: **YouTube, Instagram, Threads, TikTok, Snapchat**."
        ),
        "fetching_info": "🔍 جاري فحص الرابط وجلب الجودات المتاحة...",
        "queued": "⏳ هناك تحميلات أخرى قيد التنفيذ، طلبك في الانتظار...",
        "downloading": "⬇️ جاري التحميل من **{platform}**...\n{progress}",
        "uploading": "⬆️ جاري الرفع إلى تيليجرام...\n{progress}",
        "processing": "⚙️ جاري معالجة ودمج الفيديو...",
        "select_quality": (
            "🎬 **{title}**\n"
            "{meta}\n\n"
            "اختر الجودة المطلوبة للتحميل:"
        ),
        "btn_audio_mp3": "🎵 صوت فقط (MP3)",
        "btn_cancel": "❌ إلغاء",
        "cancelled": "✅ تم إلغاء الطلب.",
        "expired_selection": "⚠️ انتهت صلاحية هذا الاختيار، أعد إرسال الرابط مرة أخرى.",
        "already_running": "⏳ لديك تحميل قيد التنفيذ حالياً، انتظر حتى ينتهي ثم أرسل الرابط التالي.",
        "bot_paused": "🛠️ البوت في وضع الصيانة مؤقتاً بأمر المشرف. يرجى المحاولة لاحقاً.",
        "user_banned": "🚫 تم حظرك من استخدام البوت.{reason}",
        "approval_pending": (
            "⏳ تم استلام طلبك للانضمام إلى **{bot_name}**.\n"
            "حسابك بانتظار موافقة المشرف، وسيتم إشعارك فور التفعيل."
        ),
        "approval_rejected": "⛔ عذراً، تم رفض طلب انضمامك إلى البوت من قِبل المشرف.",
        "approval_granted_user": "✅ تمت الموافقة على حسابك في **{bot_name}**! يمكنك الآن إرسال الروابط للتحميل.",
        "approval_denied_user": "⛔ تم رفض طلب انضمامك إلى **{bot_name}**.",
        "platform_disabled": "⛔ التحميل من منصة **{platform}** معطّل مؤقتاً من قِبل المشرف.",
        "duration_too_long": (
            "⚠️ مدة هذا الفيديو ({duration_min:.1f} دقيقة) تتجاوز الحد الأقصى المسموح لك ({max_min} دقيقة)."
        ),
        "content_blocked": "⛔ هذا الرابط أو المحتوى محظور وفق سياسة الفلترة الخاصة بالبوت.",
        "job_cancelled": "🛑 تم إلغاء هذا التحميل من قِبل المشرف.",
        "cache_hit_sending": "⚡ تم العثور على المقطع في الذاكرة السريعة — جاري الإرسال فوراً...",
        "owner_only": "⛔ هذا الأمر مخصص للمالك الأساسي للبوت فقط.",
        "admin_alert_new_user": (
            "🆕 **مستخدم جديد انضم للبوت:**\n"
            "• الاسم: **{name}** {username}\n"
            "• الرقم: `{user_id}`"
        ),
        "admin_alert_approval": (
            "🔔 **طلب موافقة لمستخدم جديد:**\n"
            "• الاسم: **{name}** {username}\n"
            "• الرقم: `{user_id}`\n\n"
            "اختر الموافقة أو الرفض:"
        ),
        "admin_alert_large_file": (
            "📦 **تحميل ملف كبير:**\n"
            "• المستخدم: **{name}** (`{user_id}`)\n"
            "• المنصة: **{platform}** ({quality})\n"
            "• الحجم: **{size_mb:.1f} MB**\n"
            "• العنوان: {title}"
        ),
        "rate_limited": "⏳ تجاوزت الحد المسموح للطلبات مؤقتاً. الرجاء الانتظار **{seconds}** ثانية.",
        "file_too_large": (
            "⚠️ حجم الملف ({size_mb:.1f} MB) يتجاوز الحد الأقصى للملف الواحد في البوت حالياً ({max_mb} MB).\n"
            "جرّب اختيار جودة أقل أو مقطعاً أقصر."
        ),
        "video_too_large_for_limit": (
            "⚠️ **{title}**\n"
            "{meta}\n\n"
            "حجم هذا الفيديو كبير جداً (حتى أقل جودة ≈ **{min_mb:.1f} MB**) ويتجاوز الحد الأقصى للملف الواحد حالياً (**{max_mb} MB**)."
        ),
        "download_failed": (
            "❌ تعذّر تحميل هذا الرابط من **{platform}**.\n"
            "السبب المحتمل: المنشور خاص أو محذوف أو محمي بقيود المنصة.\n"
            "التفاصيل: `{error}`"
        ),
        "no_media_found": "❌ لم يتم العثور على فيديو أو صور قابلة للتحميل في هذا الرابط.",
        "caption_footer": "📥 {bot_name}",
        "admin_only": "⛔ هذا الأمر مخصص للمشرفين فقط.",
        "stats_header": (
            "📊 **إحصائيات {bot_name}**\n\n"
            "👥 إجمالي المستخدمين: **{total_users}**\n"
            "🆕 مستخدمون جدد (24 ساعة): **{users_24h}**\n"
            "📥 إجمالي التحميلات الناجحة: **{total_downloads}**\n"
            "📅 تحميلات آخر 24 ساعة: **{downloads_24h}**\n"
            "❌ التحميلات الفاشلة: **{failed_downloads}**\n"
            "⚡ التحميلات الجارية الآن: **{active_jobs}**\n\n"
            "📌 **حسب المنصة:**\n{by_platform}"
        ),
        "broadcast_usage": (
            "📣 لإرسال رسالة جماعية، أرسل:\n"
            "`/broadcast نص الرسالة هنا`\n"
            "أو قم بالرد (Reply) على أي رسالة بالأمر `/broadcast`."
        ),
        "broadcast_started": "📣 جاري إرسال الرسالة إلى **{count}** مستخدم...",
        "broadcast_done": (
            "✅ اكتمل الإرسال الجماعي.\n"
            "• نجح: **{sent}**\n"
            "• فشل / محظور: **{failed}**"
        ),
        "users_empty": "👥 لا يوجد مستخدمون مسجلون بعد.",
        "users_header": (
            "👥 **تحميلات المستخدمين** (صفحة {page}/{total_pages} — الإجمالي: {total_users})\n\n"
            "{lines}\n\n"
            "🔍 لتفاصيل مستخدم محدد: `/user ID`\n"
            "📄 للصفحة التالية: `/users {next_page}`"
        ),
        "user_usage": "ℹ️ أرسل: `/user <User_ID>` لعرض تفاصيل تحميلات مستخدم محدد.",
        "user_not_found": "⚠️ لم يتم العثور على مستخدم بالرقم `{user_id}`.",
        "user_detail": (
            "👤 **تفاصيل المستخدم**\n"
            "• الاسم: **{name}** {username}\n"
            "• الرقم: `{user_id}` | اللغة: `{lang}`\n"
            "• التحميلات الناجحة: **{success}** | الفاشلة: **{failed}**\n"
            "• إجمالي الحجم: **{total_size}**\n"
            "• الحصة اليومية ({quota_mode}): **{used_videos}/{video_limit}** فيديو | **{used_mb:.1f}/{mb_limit}** MB\n\n"
            "📌 **حسب المنصة:**\n{by_platform}\n\n"
            "🕒 **آخر 5 عمليات:**\n{recent}\n\n"
            "📜 لعرض السجل الكامل بالروابط: `/history {user_id}`"
        ),
        "history_empty": "📜 لا يوجد سجل تحميلات حتى الآن.",
        "history_user_header": (
            "📜 **سجل تحميلات المستخدم `{user_id}`** (صفحة {page}/{total_pages} — الإجمالي: {total})\n\n"
            "{lines}\n\n"
            "📄 للصفحة التالية: `/history {user_id} {next_page}`"
        ),
        "history_all_header": (
            "📜 **أحدث التحميلات (الكل)** (صفحة {page}/{total_pages} — الإجمالي: {total})\n\n"
            "{lines}\n\n"
            "📄 للصفحة التالية: `/history all {next_page}`\n"
            "🔍 لمستخدم محدد: `/history <User_ID>`"
        ),
        "quota_status": (
            "📊 **حصتك اليومية (آخر 24 ساعة)**\n\n"
            "• الفيديوهات: **{used_videos} / {video_limit}**\n"
            "• الحجم: **{used_mb:.1f} MB / {mb_limit}**"
        ),
        "quota_unlimited": "غير محدود",
        "quota_mode_custom": "مخصص",
        "quota_mode_default": "افتراضي",
        "quota_video_exceeded": (
            "⛔ وصلت للحد اليومي المسموح لعدد الفيديوهات (**{used}/{limit}** فيديو خلال 24 ساعة).\n"
            "يمكنك المحاولة لاحقاً بعد تجدّد الحصة."
        ),
        "quota_mb_exceeded": (
            "⛔ وصلت للحد اليومي المسموح لحجم التحميلات (**{used_mb:.1f}/{limit_mb} MB** خلال 24 ساعة).\n"
            "يمكنك المحاولة لاحقاً بعد تجدّد الحصة."
        ),
        "quota_file_exceeds_remaining": (
            "⛔ حجم هذا الملف (**{file_mb:.1f} MB**) يتجاوز المتبقي من حصتك اليومية (**{remaining_mb:.1f} MB**).\n"
            "جرّب جودة أقل أو انتظر تجدّد حصتك."
        ),
        "setlimit_usage": (
            "⚙️ **تحديد حصة مستخدم محدد:**\n"
            "• `/setlimit <ID> <عدد_الفيديوهات> <الحجم_MB>`\n"
            "  مثال: `/setlimit 123456 10 250`\n"
            "• ضع `0` لجعل الخانة غير محدودة (مثال: `/setlimit 123456 0 0`)\n"
            "• لإرجاعه للحد الافتراضي: `/setlimit <ID> reset`"
        ),
        "setlimit_updated": (
            "✅ تم تحديث الحصة اليومية للمستخدم `{user_id}`:\n"
            "• عدد الفيديوهات: **{video_limit}**\n"
            "• الحجم المسموح: **{mb_limit}**"
        ),
        "setlimit_reset": "✅ تم إرجاع المستخدم `{user_id}` إلى الحصة الافتراضية العامة.",
        "setdefaultlimit_usage": (
            "⚙️ **تحديد الحصة اليومية الافتراضية لكل المستخدمين:**\n"
            "• `/setdefaultlimit <عدد_الفيديوهات> <الحجم_MB>`\n"
            "  مثال: `/setdefaultlimit 15 300`\n"
            "• لجعله غير محدود للجميع: `/setdefaultlimit 0 0`\n\n"
            "📌 **الحصة الافتراضية الحالية:** {video_limit} فيديو | {mb_limit}"
        ),
        "setdefaultlimit_updated": (
            "✅ تم تحديث الحصة اليومية الافتراضية لجميع المستخدمين:\n"
            "• عدد الفيديوهات (24 ساعة): **{video_limit}**\n"
            "• الحجم المسموح (24 ساعة): **{mb_limit}**"
        ),
    },
    "en": {
        "welcome": (
            "👋 Welcome to **{bot_name}**!\n\n"
            "Send me any supported video link and I'll download and send it to you in high quality (up to **{max_limit}**).\n\n"
            "📌 **Supported platforms:**\n"
            "• YouTube (Videos, Shorts, quality picker & MP3)\n"
            "• Instagram (Reels, posts, carousels & public stories)\n"
            "• Threads (Videos, photos & carousels)\n"
            "• TikTok (No watermark + photo slideshows)\n"
            "• Snapchat (Spotlight & public stories)\n\n"
            "🌐 Change language with /lang\n"
            "❓ Need help? Use /help"
        ),
        "help": (
            "ℹ️ **How to use {bot_name}:**\n\n"
            "1️⃣ Copy a link from YouTube, Instagram, Threads, TikTok, or Snapchat.\n"
            "2️⃣ Send it here in private chat.\n"
            "3️⃣ For **YouTube**, choose your preferred resolution or **MP3** audio.\n"
            "4️⃣ For other platforms, the bot automatically downloads the best quality.\n\n"
            "⚙️ **Commands:**\n"
            "• `/start` — Welcome message\n"
            "• `/help` — Usage guide\n"
            "• `/lang` — Switch language (العربية / English)\n"
            "• `/quota` — Check your remaining daily quota\n"
            "• `/myid` — Show your Telegram User ID"
        ),
        "my_id": "🆔 Your Telegram User ID: `{user_id}`",
        "choose_lang": "🌐 Choose your preferred language:",
        "lang_updated": "✅ Language switched to **English**.",
        "unsupported_link": (
            "⚠️ No supported link found in your message.\n"
            "Please send a valid link from: **YouTube, Instagram, Threads, TikTok, Snapchat**."
        ),
        "fetching_info": "🔍 Inspecting link and fetching available qualities...",
        "queued": "⏳ Other downloads are in progress, your request is queued...",
        "downloading": "⬇️ Downloading from **{platform}**...\n{progress}",
        "uploading": "⬆️ Uploading to Telegram...\n{progress}",
        "processing": "⚙️ Processing and merging media...",
        "select_quality": (
            "🎬 **{title}**\n"
            "{meta}\n\n"
            "Choose a format to download:"
        ),
        "btn_audio_mp3": "🎵 Audio only (MP3)",
        "btn_cancel": "❌ Cancel",
        "cancelled": "✅ Request cancelled.",
        "expired_selection": "⚠️ This selection has expired. Please send the link again.",
        "already_running": "⏳ You already have an active download. Please wait until it finishes.",
        "bot_paused": "🛠️ The bot is temporarily paused for maintenance by the administrator. Please try again later.",
        "user_banned": "🚫 You are banned from using this bot.{reason}",
        "approval_pending": (
            "⏳ Your request to join **{bot_name}** has been received.\n"
            "Your account is pending admin approval. You will be notified once approved."
        ),
        "approval_rejected": "⛔ Sorry, your request to use this bot was declined by an administrator.",
        "approval_granted_user": "✅ Your account has been approved for **{bot_name}**! You can now send video links.",
        "approval_denied_user": "⛔ Your access request for **{bot_name}** was declined.",
        "platform_disabled": "⛔ Downloading from **{platform}** is currently disabled by the administrator.",
        "duration_too_long": (
            "⚠️ This video's duration ({duration_min:.1f} min) exceeds your allowed limit ({max_min} min)."
        ),
        "content_blocked": "⛔ This link or content is blocked by the bot's content filter.",
        "job_cancelled": "🛑 This download was cancelled by an administrator.",
        "cache_hit_sending": "⚡ Found in instant cache — sending right away...",
        "owner_only": "⛔ This action is restricted to the primary bot owner.",
        "admin_alert_new_user": (
            "🆕 **New user joined the bot:**\n"
            "• Name: **{name}** {username}\n"
            "• ID: `{user_id}`"
        ),
        "admin_alert_approval": (
            "🔔 **New user awaiting approval:**\n"
            "• Name: **{name}** {username}\n"
            "• ID: `{user_id}`\n\n"
            "Choose an action:"
        ),
        "admin_alert_large_file": (
            "📦 **Large file downloaded:**\n"
            "• User: **{name}** (`{user_id}`)\n"
            "• Platform: **{platform}** ({quality})\n"
            "• Size: **{size_mb:.1f} MB**\n"
            "• Title: {title}"
        ),
        "rate_limited": "⏳ You've hit the temporary rate limit. Please wait **{seconds}** seconds.",
        "file_too_large": (
            "⚠️ File size ({size_mb:.1f} MB) exceeds the current single-file limit ({max_mb} MB).\n"
            "Please try selecting a lower quality or shorter video."
        ),
        "video_too_large_for_limit": (
            "⚠️ **{title}**\n"
            "{meta}\n\n"
            "This video is too large (even the lowest video quality is ≈ **{min_mb:.1f} MB**), which exceeds the current single-file limit (**{max_mb} MB**)."
        ),
        "download_failed": (
            "❌ Could not download this link from **{platform}**.\n"
            "The post may be private, deleted, or restricted.\n"
            "Details: `{error}`"
        ),
        "no_media_found": "❌ No downloadable video or images were found at this link.",
        "caption_footer": "📥 {bot_name}",
        "admin_only": "⛔ This command is restricted to administrators.",
        "stats_header": (
            "📊 **{bot_name} Statistics**\n\n"
            "👥 Total users: **{total_users}**\n"
            "🆕 New users (24h): **{users_24h}**\n"
            "📥 Successful downloads: **{total_downloads}**\n"
            "📅 Downloads (24h): **{downloads_24h}**\n"
            "❌ Failed downloads: **{failed_downloads}**\n"
            "⚡ Active jobs right now: **{active_jobs}**\n\n"
            "📌 **By platform:**\n{by_platform}"
        ),
        "broadcast_usage": (
            "📣 To broadcast a message, send:\n"
            "`/broadcast Your message here`\n"
            "Or reply to any message with `/broadcast`."
        ),
        "broadcast_started": "📣 Broadcasting message to **{count}** users...",
        "broadcast_done": (
            "✅ Broadcast completed.\n"
            "• Sent: **{sent}**\n"
            "• Failed / blocked: **{failed}**"
        ),
        "users_empty": "👥 No registered users yet.",
        "users_header": (
            "👥 **User Downloads** (Page {page}/{total_pages} — Total: {total_users})\n\n"
            "{lines}\n\n"
            "🔍 User details: `/user ID`\n"
            "📄 Next page: `/users {next_page}`"
        ),
        "user_usage": "ℹ️ Send: `/user <User_ID>` to inspect a specific user's downloads.",
        "user_not_found": "⚠️ No user found with ID `{user_id}`.",
        "user_detail": (
            "👤 **User Details**\n"
            "• Name: **{name}** {username}\n"
            "• ID: `{user_id}` | Lang: `{lang}`\n"
            "• Successful: **{success}** | Failed: **{failed}**\n"
            "• Total volume: **{total_size}**\n"
            "• Daily quota ({quota_mode}): **{used_videos}/{video_limit}** videos | **{used_mb:.1f}/{mb_limit}** MB\n\n"
            "📌 **By platform:**\n{by_platform}\n\n"
            "🕒 **Last 5 operations:**\n{recent}\n\n"
            "📜 Full history with links: `/history {user_id}`"
        ),
        "history_empty": "📜 No download history found yet.",
        "history_user_header": (
            "📜 **Download History for `{user_id}`** (Page {page}/{total_pages} — Total: {total})\n\n"
            "{lines}\n\n"
            "📄 Next page: `/history {user_id} {next_page}`"
        ),
        "history_all_header": (
            "📜 **Latest Downloads (All Users)** (Page {page}/{total_pages} — Total: {total})\n\n"
            "{lines}\n\n"
            "📄 Next page: `/history all {next_page}`\n"
            "🔍 Specific user: `/history <User_ID>`"
        ),
        "quota_status": (
            "📊 **Your Daily Quota (Last 24h)**\n\n"
            "• Videos: **{used_videos} / {video_limit}**\n"
            "• Volume: **{used_mb:.1f} MB / {mb_limit}**"
        ),
        "quota_unlimited": "Unlimited",
        "quota_mode_custom": "Custom",
        "quota_mode_default": "Default",
        "quota_video_exceeded": (
            "⛔ You reached your daily video limit (**{used}/{limit}** videos in 24h).\n"
            "Please try again once your quota resets."
        ),
        "quota_mb_exceeded": (
            "⛔ You reached your daily download volume limit (**{used_mb:.1f}/{limit_mb} MB** in 24h).\n"
            "Please try again once your quota resets."
        ),
        "quota_file_exceeds_remaining": (
            "⛔ This file (**{file_mb:.1f} MB**) exceeds your remaining daily volume (**{remaining_mb:.1f} MB**).\n"
            "Try a lower quality or wait until your quota resets."
        ),
        "setlimit_usage": (
            "⚙️ **Set quota for a specific user:**\n"
            "• `/setlimit <ID> <video_count> <size_MB>`\n"
            "  Example: `/setlimit 123456 10 250`\n"
            "• Use `0` for unlimited (e.g. `/setlimit 123456 0 0`)\n"
            "• Reset to global default: `/setlimit <ID> reset`"
        ),
        "setlimit_updated": (
            "✅ Daily quota updated for user `{user_id}`:\n"
            "• Videos: **{video_limit}**\n"
            "• Volume: **{mb_limit}**"
        ),
        "setlimit_reset": "✅ User `{user_id}` was reset to the global default quota.",
        "setdefaultlimit_usage": (
            "⚙️ **Set global default daily quota for all users:**\n"
            "• `/setdefaultlimit <video_count> <size_MB>`\n"
            "  Example: `/setdefaultlimit 15 300`\n"
            "• Unlimited for everyone: `/setdefaultlimit 0 0`\n\n"
            "📌 **Current default:** {video_limit} videos | {mb_limit}"
        ),
        "setdefaultlimit_updated": (
            "✅ Global default daily quota updated for all users:\n"
            "• Videos (24h): **{video_limit}**\n"
            "• Volume (24h): **{mb_limit}**"
        ),
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    language = lang if lang in STRINGS else "ar"
    template = STRINGS[language].get(key) or STRINGS["ar"].get(key, key)
    return template.format(**kwargs) if kwargs else template
