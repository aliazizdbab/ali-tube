# Ali Tube — Telegram Video Downloader Bot

بوت تيليجرام لتحميل مقاطع الفيديو والصور والمنشورات المتعددة (Carousel) حتى **2GB** من:
- **YouTube** (فيديو، Shorts، اختيار الجودة من 240p حتى 4K، أو استخراج صوت MP3)
- **Instagram** (Reels، منشورات، Carousel، وستوريات عامة عبر Cookies)
- **Threads** (`threads.net` و `threads.com` — فيديو وصور و Carousel)
- **TikTok** (بدون علامة مائية + عروض الصور)
- **Snapchat** (Spotlight والستوريات العامة)

---

## المزايا
- **رفع حتى 2GB** مباشرة عبر بروتوكول Telegram MTProto (`Telethon`).
- **ذكي حسب المنصة:** يعرض أزرار الجودة و MP3 لروابط YouTube، ويحمّل تلقائياً بأفضل جودة لباقي المنصات.
- **عام ومؤمّن:** يعمل في المحادثات الخاصة فقط، مع حد للتحميلات المتزامنة (`MAX_CONCURRENT_DOWNLOADS`) وحماية `Rate Limit` لكل مستخدم.
- **قاعدة بيانات SQLite وأوامر أدمن:** `/stats` للإحصائيات و `/broadcast` للإرسال الجماعي.
- **ثنائي اللغة:** عربي افتراضياً مع أمر `/lang` للتبديل إلى الإنجليزية.
- **جاهز للنشر بـ Docker** على أي VPS أو سحابة.

---

## خطوات الإعداد والتشغيل على Windows

### 1. الحصول على مفاتيح تيليجرام
1. **BOT_TOKEN:** تواصل مع [@BotFather](https://t.me/BotFather) وأرسل `/newbot`، سمّه **Ali Tube**، وانسخ التوكن.
2. **API_ID و API_HASH:** ادخل إلى [my.telegram.org](https://my.telegram.org)، سجّل دخولك برقم هاتفك، افتح **API development tools**، وأنشئ تطبيقاً لتحصل على `api_id` و `api_hash`.
3. **ADMIN_IDS (اختياري للإحصائيات والإذاعة):** احصل على رقم حسابك (`User ID`) من [@userinfobot](https://t.me/userinfobot).

### 2. إعداد ملف `.env`
انسخ `.env.example` إلى `.env` وعدّل القيم:
```powershell
Copy-Item .env.example .env
notepad .env
```

### 3. التشغيل
شغّل الملف `start.bat` بنقرة مزدوجة، أو عبر PowerShell:
```powershell
.\.venv\Scripts\python.exe run.py
```

---

## التشغيل على سيرفر / VPS باستخدام Docker
```bash
cp .env.example .env
# عدّل ملف .env وأدخل المفاتيح
docker compose up -d --build
docker compose logs -f
```

---

## إضافة ملفات Cookies (اختياري)
إذا واجهت قيود تسجيل دخول على Instagram أو YouTube، صدّر ملف الكوكيز بصيغة Netscape وضعه داخل مجلد `cookies/`:
- `cookies/youtube.txt`
- `cookies/instagram.txt`
- `cookies/threads.txt`
- `cookies/tiktok.txt`
- `cookies/snapchat.txt`

---

## الأوامر المتاحة في البوت
| الأمر | الوصف | الصلاحية |
|---|---|---|
| `/start` | رسالة الترحيب والمنصات المدعومة | الجميع |
| `/help` | دليل الاستخدام | الجميع |
| `/lang` | تبديل اللغة (العربية / English) | الجميع |
| `/stats` | إحصائيات المستخدمين والتحميلات | الأدمن فقط |
| `/users` | قائمة المستخدمين وعدد وحجم تحميلات كل مستخدم | الأدمن فقط |
| `/user <ID>` | تفاصيل مستخدم محدد وحصته اليومية وآخر 5 تحميلات | الأدمن فقط |
| `/history [ID]` | سجل الفيديوهات والعناوين والروابط الكاملة | الأدمن فقط |
| `/setlimit` | تخصيص حصة يومية (فيديوهات + MB) لمستخدم معيّن | الأدمن فقط |
| `/setdefaultlimit` | تحديد الحصة اليومية الافتراضية لجميع المستخدمين | الأدمن فقط |
| `/broadcast` | إرسال رسالة جماعية للمستخدمين (نص أو بالرد على رسالة) | الأدمن فقط |
| `/quota` | عرض الحصة اليومية المتبقية للمستخدم | الجميع |
| `/myid` | عرض رقم حساب المستخدم (`User ID`) | الجميع |

---

## تطبيق التحكم (Android & Windows) والتحديثات من GitHub

يمكنك تحميل أحدث نسخة من تطبيق **Ali Tube Control** مباشرة من صفحة الإصدارات:
- 👉 **[GitHub Releases — أحدث إصدار](https://github.com/aliazizdbab/ali-tube/releases/latest)**
  - **Android:** `AliTube-Control-Android.apk`
  - **Windows (تطبيق أصلي `.exe`):** `AliTube-Control-Windows-x64.zip`
  - **Web Panel:** `AliTube-Control-Web.zip`

يدعم التطبيق **التحقق التلقائي من التحديثات** عبر GitHub Releases ويعرض تنبيهاً مع زر تحميل مباشر عند نشر أي إصدار جديد.

### طريقة إصدار تحديث جديد تلقائياً عبر GitHub Actions
1. حدّث رقم الإصدار في `control_app/pubspec.yaml` وفي `control_app/lib/updater.dart` (`appVersion`).
2. ارفع التغييرات وأنشئ وسم إصدار جديد:
```bash
git add .
git commit -m "Release v1.0.1"
git tag v1.0.1
git push origin main --tags
```
سيقوم **GitHub Actions** تلقائياً باختبار البوت، وبناء **Android APK** و **Windows EXE** و **Web**، ونشرها في صفحة **Releases** ليصل إشعار التحديث للتطبيق فوراً!
