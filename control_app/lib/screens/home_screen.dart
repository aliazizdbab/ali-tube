import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api_client.dart';
import '../models.dart';
import '../updater.dart';

const _platformNames = ['youtube', 'instagram', 'threads', 'tiktok', 'snapchat'];

class HomeScreen extends StatefulWidget {
  final AliTubeApiClient client;
  final VoidCallback onDisconnect;

  const HomeScreen({
    super.key,
    required this.client,
    required this.onDisconnect,
  });

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _tabIndex = 0;

  // Dashboard + Live Jobs + Tunnel
  BotStats? _stats;
  List<LiveJobItem> _liveJobs = [];
  bool _loadingStats = true;
  bool _togglingPause = false;
  bool _togglingTunnel = false;
  String? _statsError;

  // Users tab
  List<UserItem> _users = [];
  int _usersTotal = 0;
  int _usersPage = 1;
  String _usersFilter = 'all';
  String _usersSort = 'downloads';
  bool _loadingUsers = false;
  final _userSearchController = TextEditingController();

  // History tab (advanced filtering + sorting)
  List<HistoryItem> _history = [];
  int _historyTotal = 0;
  int _historyPage = 1;
  int? _historyFilterUserId;
  String? _historyFilterLabel;
  String _historyPlatform = '';
  String _historyStatus = '';
  String _historyDateRange = 'all';
  String _historySort = 'date_desc';
  bool _loadingHistory = false;
  final _historySearchController = TextEditingController();

  // Filters, Limits, Cookies & Admin settings
  List<CookieStatusItem> _cookies = [];
  List<int> _owners = [];
  List<ExtraAdminItem> _extraAdmins = [];
  final _keywordController = TextEditingController();
  final _newAdminIdController = TextEditingController();
  final _newAdminNoteController = TextEditingController();
  final _broadcastController = TextEditingController();
  bool _sendingBroadcast = false;
  bool _savingSettings = false;

  // Settings form controllers
  final _defVidCtrl = TextEditingController();
  final _defMbCtrl = TextEditingController();
  final _defMaxFileCtrl = TextEditingController();
  final _defMaxDurCtrl = TextEditingController();
  int _defMaxRes = 0;
  final _maxConcCtrl = TextEditingController();
  final _rateCountCtrl = TextEditingController();
  final _rateWinCtrl = TextEditingController();
  final _largeAlertCtrl = TextEditingController();
  final _welcomeArCtrl = TextEditingController();
  final _maintArCtrl = TextEditingController();
  final _tunnelTokenCtrl = TextEditingController();

  // GitHub Updater
  final _updater = const GitHubUpdater();
  bool _checkingUpdate = false;
  ReleaseUpdateInfo? _updateInfo;

  @override
  void initState() {
    super.initState();
    _loadAllInitial();
    _checkForUpdates(silent: true);
  }

  @override
  void dispose() {
    _userSearchController.dispose();
    _historySearchController.dispose();
    _keywordController.dispose();
    _newAdminIdController.dispose();
    _newAdminNoteController.dispose();
    _broadcastController.dispose();
    _defVidCtrl.dispose();
    _defMbCtrl.dispose();
    _defMaxFileCtrl.dispose();
    _defMaxDurCtrl.dispose();
    _maxConcCtrl.dispose();
    _rateCountCtrl.dispose();
    _rateWinCtrl.dispose();
    _largeAlertCtrl.dispose();
    _welcomeArCtrl.dispose();
    _maintArCtrl.dispose();
    _tunnelTokenCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadAllInitial() async {
    await Future.wait([
      _loadStats(),
      _loadLiveJobs(),
      _loadUsers(),
      _loadHistory(),
      _loadCookies(),
      _loadAdmins(),
    ]);
  }

  void _showSnack(String msg, {bool isError = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(msg),
        backgroundColor: isError ? Theme.of(context).colorScheme.error : null,
      ),
    );
  }

  void _syncSettingsControllers(RuntimeSettingsModel rt) {
    _defVidCtrl.text = '${rt.defaultDailyVideoLimit}';
    _defMbCtrl.text = '${rt.defaultDailyMbLimit}';
    _defMaxFileCtrl.text = '${rt.defaultMaxFileMb}';
    _defMaxDurCtrl.text = '${rt.defaultMaxDurationMin}';
    _defMaxRes = rt.defaultMaxResolution;
    _maxConcCtrl.text = '${rt.maxConcurrentDownloads}';
    _rateCountCtrl.text = '${rt.rateLimitCount}';
    _rateWinCtrl.text = '${rt.rateLimitWindowSeconds}';
    _largeAlertCtrl.text = '${rt.notifyLargeFileMb}';
    _welcomeArCtrl.text = rt.welcomeMessageAr;
    _maintArCtrl.text = rt.maintenanceMessageAr;
    _tunnelTokenCtrl.text = rt.tunnelToken;
  }

  // ------------------------------------------------------------------
  // Data Loaders
  // ------------------------------------------------------------------

  Future<void> _loadStats() async {
    setState(() {
      _loadingStats = true;
      _statsError = null;
    });
    try {
      final s = await widget.client.getStats();
      if (!mounted) return;
      setState(() {
        _stats = s;
        _syncSettingsControllers(s.runtimeSettings);
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _statsError = e.toString());
    } finally {
      if (mounted) setState(() => _loadingStats = false);
    }
  }

  Future<void> _loadLiveJobs() async {
    try {
      final jobs = await widget.client.getLiveJobs();
      if (!mounted) return;
      setState(() => _liveJobs = jobs);
    } catch (_) {}
  }

  Future<void> _loadCookies() async {
    try {
      final list = await widget.client.getCookies();
      if (!mounted) return;
      setState(() => _cookies = list);
    } catch (_) {}
  }

  Future<void> _loadAdmins() async {
    try {
      final res = await widget.client.getAdmins();
      if (!mounted) return;
      setState(() {
        _owners = res.owners;
        _extraAdmins = res.admins;
      });
    } catch (_) {}
  }

  Future<void> _loadUsers({int? page}) async {
    final targetPage = page ?? _usersPage;
    setState(() => _loadingUsers = true);
    try {
      final res = await widget.client.getUsers(
        page: targetPage,
        limit: 25,
        search: _userSearchController.text,
        filterBy: _usersFilter,
        sortBy: _usersSort,
      );
      if (!mounted) return;
      setState(() {
        _users = res.items;
        _usersTotal = res.total;
        _usersPage = targetPage;
      });
    } catch (e) {
      _showSnack('فشل تحميل المستخدمين: $e', isError: true);
    } finally {
      if (mounted) setState(() => _loadingUsers = false);
    }
  }

  Future<void> _loadHistory({
    int? page,
    int? filterUserId,
    bool clearUserFilter = false,
  }) async {
    final targetPage = page ?? _historyPage;
    final uid = clearUserFilter ? null : (filterUserId ?? _historyFilterUserId);
    setState(() {
      _loadingHistory = true;
      if (clearUserFilter) {
        _historyFilterUserId = null;
        _historyFilterLabel = null;
      } else if (filterUserId != null) {
        _historyFilterUserId = filterUserId;
      }
    });
    try {
      final res = await widget.client.getHistory(
        userId: uid,
        platform: _historyPlatform.isEmpty ? null : _historyPlatform,
        status: _historyStatus.isEmpty ? null : _historyStatus,
        search: _historySearchController.text,
        dateRange: _historyDateRange,
        sortBy: _historySort,
        page: targetPage,
        limit: 20,
      );
      if (!mounted) return;
      setState(() {
        _history = res.items;
        _historyTotal = res.total;
        _historyPage = targetPage;
      });
    } catch (e) {
      _showSnack('فشل تحميل السجل: $e', isError: true);
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
    }
  }

  // ------------------------------------------------------------------
  // Actions
  // ------------------------------------------------------------------

  Future<void> _togglePause(bool pause) async {
    setState(() => _togglingPause = true);
    try {
      final newState = await widget.client.setPaused(pause);
      await _loadStats();
      _showSnack(
        newState
            ? 'تم إيقاف التحميلات مؤقتاً (وضع الصيانة).'
            : 'تم استئناف عمل البوت بنجاح.',
      );
    } catch (e) {
      _showSnack('فشل تغيير الحالة: $e', isError: true);
    } finally {
      if (mounted) setState(() => _togglingPause = false);
    }
  }

  Future<void> _toggleTunnel(bool start) async {
    setState(() => _togglingTunnel = true);
    try {
      final tInfo = start
          ? await widget.client.startTunnel()
          : await widget.client.stopTunnel();
      await _loadStats();
      if (start) {
        if (tInfo.running && tInfo.url.isNotEmpty) {
          _showSnack('تم تشغيل النفق بنجاح: ${tInfo.url}');
        } else {
          _showSnack('تعذّر تشغيل النفق: ${tInfo.error}', isError: true);
        }
      } else {
        _showSnack('تم إيقاف نفق Cloudflare.');
      }
    } catch (e) {
      _showSnack('خطأ في النفق: $e', isError: true);
    } finally {
      if (mounted) setState(() => _togglingTunnel = false);
    }
  }

  Future<void> _updateSettings(
    Map<String, dynamic> updates, {
    String? successMsg,
  }) async {
    setState(() => _savingSettings = true);
    try {
      await widget.client.updateSettings(updates);
      await _loadStats();
      if (successMsg != null) _showSnack(successMsg);
    } catch (e) {
      _showSnack('فشل حفظ الإعدادات: $e', isError: true);
    } finally {
      if (mounted) setState(() => _savingSettings = false);
    }
  }

  Future<void> _cancelLiveJob(String jobId) async {
    try {
      await widget.client.cancelJob(jobId);
      _showSnack('تم إرسال أمر إلغاء التحميل.');
      await Future.wait([_loadLiveJobs(), _loadStats()]);
    } catch (e) {
      _showSnack('تعذّر الإلغاء: $e', isError: true);
    }
  }

  Future<void> _clearCache() async {
    try {
      final deleted = await widget.client.clearCache();
      await _loadStats();
      _showSnack('تم تفريغ الكاش ($deleted عنصر).');
    } catch (e) {
      _showSnack('فشل تفريغ الكاش: $e', isError: true);
    }
  }

  Future<void> _sendBroadcast() async {
    final text = _broadcastController.text.trim();
    if (text.isEmpty) {
      _showSnack('اكتب نص الرسالة الجماعية أولاً.', isError: true);
      return;
    }
    setState(() => _sendingBroadcast = true);
    try {
      final res = await widget.client.sendBroadcast(text);
      _broadcastController.clear();
      _showSnack('تم الإرسال: نجح ${res.sent} | فشل ${res.failed}');
    } catch (e) {
      _showSnack('فشل الإرسال الجماعي: $e', isError: true);
    } finally {
      if (mounted) setState(() => _sendingBroadcast = false);
    }
  }

  Future<void> _exportCsv({required bool isUsers}) async {
    try {
      final csv = isUsers
          ? await widget.client.exportUsersCsv()
          : await widget.client.exportHistoryCsv(
              userId: _historyFilterUserId,
              platform: _historyPlatform.isEmpty ? null : _historyPlatform,
              status: _historyStatus.isEmpty ? null : _historyStatus,
              search: _historySearchController.text,
              dateRange: _historyDateRange,
              sortBy: _historySort,
            );
      await Clipboard.setData(ClipboardData(text: csv));
      _showSnack('تم نسخ تقرير CSV إلى الحافظة (جاهز للصق في Excel أو ملف).');
    } catch (e) {
      _showSnack('فشل التصدير: $e', isError: true);
    }
  }

  Future<void> _checkForUpdates({bool silent = false}) async {
    if (_checkingUpdate) return;
    setState(() => _checkingUpdate = true);
    try {
      final info = await _updater.checkForUpdate();
      if (!mounted) return;
      setState(() => _updateInfo = info);
      if (info.hasUpdate) {
        await _showUpdateDialog(info);
      } else if (!silent) {
        _showSnack('أنت تستخدم أحدث إصدار بالفعل (v$appVersion).');
      }
    } catch (e) {
      if (!silent) {
        _showSnack('تعذّر التحقق من التحديثات: $e', isError: true);
      }
    } finally {
      if (mounted) setState(() => _checkingUpdate = false);
    }
  }

  Future<void> _showUpdateDialog(ReleaseUpdateInfo info) async {
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Row(
          children: [
            const Icon(Icons.system_update_rounded),
            const SizedBox(width: 8),
            Expanded(child: Text('تحديث جديد متوفر (${info.tagName})')),
          ],
        ),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('الإصدار الحالي: v$appVersion  ←  الجديد: ${info.tagName}'),
              if (info.releaseNotes.isNotEmpty) ...[
                const SizedBox(height: 12),
                const Text(
                  'ما الجديد:',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 4),
                Text(info.releaseNotes),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('لاحقاً'),
          ),
          FilledButton.icon(
            onPressed: () async {
              Navigator.pop(ctx);
              final uri = Uri.tryParse(info.bestOpenUrl);
              if (uri != null) {
                await launchUrl(uri, mode: LaunchMode.externalApplication);
              }
            },
            icon: const Icon(Icons.download_rounded),
            label: const Text('تحميل التحديث'),
          ),
        ],
      ),
    );
  }

  // ------------------------------------------------------------------
  // User Moderation & Limits Dialogs
  // ------------------------------------------------------------------

  Future<void> _openUserLimitsDialog(UserItem user) async {
    final vidCtrl = TextEditingController(text: '${user.quota.videoLimit}');
    final mbCtrl = TextEditingController(text: '${user.quota.mbLimit}');
    final fileCtrl = TextEditingController(text: '${user.quota.maxFileMb}');
    final durCtrl = TextEditingController(text: '${user.quota.maxDurationMin}');
    int selRes = user.quota.maxResolution;

    final action = await showDialog<String>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text('حدود ${user.displayName}'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  'ضع 0 لأي خانة غير محدودة (أو اضغط إرجاع للافتراضي).',
                  style: Theme.of(ctx).textTheme.bodySmall,
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: vidCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'عدد الفيديوهات اليومي',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: mbCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'الحجم اليومي (MB)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: fileCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'أقصى حجم للملف الواحد (MB)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: durCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'أقصى مدة للفيديو (دقائق)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<int>(
                  initialValue: selRes,
                  decoration: const InputDecoration(
                    labelText: 'أقصى دقة مسموحة',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(value: 0, child: Text('مفتوح (حسب الفيديو)')),
                    DropdownMenuItem(value: 2160, child: Text('2160p (4K)')),
                    DropdownMenuItem(value: 1080, child: Text('1080p (Full HD)')),
                    DropdownMenuItem(value: 720, child: Text('720p (HD)')),
                    DropdownMenuItem(value: 480, child: Text('480p')),
                    DropdownMenuItem(value: 360, child: Text('360p')),
                  ],
                  onChanged: (v) => setDialogState(() => selRes = v ?? 0),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, 'reset'),
              child: const Text('إرجاع للافتراضي'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('إلغاء'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, 'save'),
              child: const Text('حفظ'),
            ),
          ],
        ),
      ),
    );

    if (action == null) return;
    try {
      if (action == 'reset') {
        await widget.client.updateUserQuota(userId: user.userId, reset: true);
        _showSnack('تم إرجاع ${user.displayName} للحدود الافتراضية.');
      } else {
        await widget.client.updateUserQuota(
          userId: user.userId,
          videoLimit: int.tryParse(vidCtrl.text.trim()) ?? 0,
          mbLimit: int.tryParse(mbCtrl.text.trim()) ?? 0,
          maxFileMb: int.tryParse(fileCtrl.text.trim()) ?? 0,
          maxDurationMin: int.tryParse(durCtrl.text.trim()) ?? 0,
          maxResolution: selRes,
        );
        _showSnack('تم حفظ الحدود المخصصة لـ ${user.displayName}.');
      }
      await _loadUsers();
    } catch (e) {
      _showSnack('فشل الحفظ: $e', isError: true);
    }
  }

  Future<void> _openBanDialog(UserItem user) async {
    if (user.isBanned) {
      try {
        await widget.client.setUserBan(userId: user.userId, banned: false);
        _showSnack('تم فك حظر ${user.displayName}.');
        await Future.wait([_loadUsers(), _loadStats()]);
      } catch (e) {
        _showSnack('فشل فك الحظر: $e', isError: true);
      }
      return;
    }

    final reasonCtrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('حظر ${user.displayName}'),
        content: TextField(
          controller: reasonCtrl,
          decoration: const InputDecoration(
            labelText: 'سبب الحظر (اختياري)',
            border: OutlineInputBorder(),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('إلغاء'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('تأكيد الحظر'),
          ),
        ],
      ),
    );
    if (ok == true) {
      try {
        await widget.client.setUserBan(
          userId: user.userId,
          banned: true,
          reason: reasonCtrl.text.trim(),
        );
        _showSnack('تم حظر ${user.displayName}.');
        await Future.wait([_loadUsers(), _loadStats()]);
      } catch (e) {
        _showSnack('فشل الحظر: $e', isError: true);
      }
    }
  }

  Future<void> _openDirectMessageDialog(UserItem user) async {
    final msgCtrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('رسالة خاصة إلى ${user.displayName}'),
        content: TextField(
          controller: msgCtrl,
          maxLines: 4,
          decoration: const InputDecoration(
            hintText: 'اكتب رسالتك للمستخدم...',
            border: OutlineInputBorder(),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('إلغاء'),
          ),
          FilledButton.icon(
            onPressed: () => Navigator.pop(ctx, true),
            icon: const Icon(Icons.send_rounded),
            label: const Text('إرسال'),
          ),
        ],
      ),
    );
    if (ok == true && msgCtrl.text.trim().isNotEmpty) {
      try {
        await widget.client.sendDirectMessage(
          userId: user.userId,
          text: msgCtrl.text.trim(),
        );
        _showSnack('تم إرسال الرسالة إلى ${user.displayName}.');
      } catch (e) {
        _showSnack('فشل الإرسال: $e', isError: true);
      }
    }
  }

  Future<void> _openCookieDialog(String platform) async {
    final ctrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('رفع Cookies لمنصة ${platform.toUpperCase()}'),
        content: TextField(
          controller: ctrl,
          maxLines: 8,
          textDirection: TextDirection.ltr,
          decoration: const InputDecoration(
            hintText: '# Netscape HTTP Cookie File\n...',
            border: OutlineInputBorder(),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('إلغاء'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('حفظ الكوكيز'),
          ),
        ],
      ),
    );
    if (ok == true && ctrl.text.trim().isNotEmpty) {
      try {
        await widget.client.uploadCookie(platform, ctrl.text);
        await _loadCookies();
        _showSnack('تم حفظ ملف cookies/$platform.txt بنجاح.');
      } catch (e) {
        _showSnack('فشل حفظ الكوكيز: $e', isError: true);
      }
    }
  }

  Future<void> _openUserSheet(UserItem user) async {
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) {
        final q = user.quota;
        return Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 28),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    CircleAvatar(
                      radius: 24,
                      child: Text(
                        user.displayName.characters.first.toUpperCase(),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            user.displayName,
                            style: Theme.of(ctx).textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.bold,
                                ),
                          ),
                          Text(
                            '${user.username.isNotEmpty ? "@${user.username} • " : ""}ID: ${user.userId}',
                            style: Theme.of(ctx).textTheme.bodySmall,
                          ),
                        ],
                      ),
                    ),
                    if (user.isOwner)
                      const Chip(label: Text('👑 المالك'))
                    else if (user.isAdmin)
                      const Chip(label: Text('🛡️ مشرف'))
                    else if (user.isBanned)
                      const Chip(label: Text('🚫 محظور'))
                    else if (user.approvalStatus == 'pending')
                      const Chip(label: Text('⏳ بانتظار الموافقة')),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    Chip(label: Text('ناجحة: ${user.successCount}')),
                    Chip(label: Text('فاشلة: ${user.failedCount}')),
                    Chip(label: Text('الإجمالي: ${formatBytes(user.totalBytes)}')),
                    Chip(
                      label: Text(
                        q.isCustom ? 'حدود مخصصة' : 'حدود افتراضية',
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'الاستهلاك والحدود المطبّقة',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          'يومي: ${q.usedVideos24h}/${q.videoLimit > 0 ? q.videoLimit : "∞"} فيديو • '
                          '${q.usedMb24h.toStringAsFixed(1)}/${q.mbLimit > 0 ? "${q.mbLimit}MB" : "∞"}',
                        ),
                        Text(
                          'للملف الواحد: حجم ${q.maxFileMb > 0 ? "${q.maxFileMb}MB" : "افتراضي"} • '
                          'مدة ${q.maxDurationMin > 0 ? "${q.maxDurationMin}د" : "∞"} • '
                          'دقة ${q.maxResolution > 0 ? "${q.maxResolution}p" : "∞"}',
                        ),
                        if (user.isBanned && user.banReason.isNotEmpty)
                          Text(
                            'سبب الحظر: ${user.banReason}',
                            style: TextStyle(
                              color: Theme.of(ctx).colorScheme.error,
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
                if (user.approvalStatus == 'pending') ...[
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: () async {
                            Navigator.pop(ctx);
                            await widget.client.setUserApproval(
                              userId: user.userId,
                              status: 'approved',
                            );
                            _showSnack('تمت الموافقة على ${user.displayName}.');
                            await Future.wait([_loadUsers(), _loadStats()]);
                          },
                          icon: const Icon(Icons.check_rounded),
                          label: const Text('موافقة'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: () async {
                            Navigator.pop(ctx);
                            await widget.client.setUserApproval(
                              userId: user.userId,
                              status: 'rejected',
                            );
                            _showSnack('تم رفض ${user.displayName}.');
                            await Future.wait([_loadUsers(), _loadStats()]);
                          },
                          icon: const Icon(Icons.close_rounded),
                          label: const Text('رفض'),
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.icon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _openUserLimitsDialog(user);
                      },
                      icon: const Icon(Icons.tune_rounded),
                      label: const Text('تعديل الحدود'),
                    ),
                    FilledButton.tonalIcon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        setState(() {
                          _tabIndex = 2;
                          _historyFilterLabel =
                              '${user.displayName} (${user.userId})';
                        });
                        _loadHistory(page: 1, filterUserId: user.userId);
                      },
                      icon: const Icon(Icons.video_library_rounded),
                      label: const Text('فيديوهاته'),
                    ),
                    OutlinedButton.icon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _openDirectMessageDialog(user);
                      },
                      icon: const Icon(Icons.mail_rounded),
                      label: const Text('رسالة خاصة'),
                    ),
                    if (!user.isOwner)
                      OutlinedButton.icon(
                        onPressed: () {
                          Navigator.pop(ctx);
                          _openBanDialog(user);
                        },
                        icon: Icon(
                          user.isBanned
                              ? Icons.lock_open_rounded
                              : Icons.block_rounded,
                        ),
                        label: Text(user.isBanned ? 'فك الحظر' : 'حظر'),
                      ),
                  ],
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  // ------------------------------------------------------------------
  // TAB 0: Dashboard + Cloudflare Tunnel + Live Active Downloads
  // ------------------------------------------------------------------

  Widget _buildDashboardTab() {
    if (_loadingStats && _stats == null) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_statsError != null && _stats == null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(_statsError!),
            const SizedBox(height: 12),
            FilledButton(
              onPressed: _loadStats,
              child: const Text('إعادة المحاولة'),
            ),
          ],
        ),
      );
    }

    final s = _stats!;
    final scheme = Theme.of(context).colorScheme;
    final maxPlatformCount = s.byPlatform.values.isEmpty
        ? 1
        : s.byPlatform.values.reduce((a, b) => a > b ? a : b);

    return RefreshIndicator(
      onRefresh: () => Future.wait([_loadStats(), _loadLiveJobs()]),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Bot Live Status Card
          Card(
            color: s.paused
                ? scheme.errorContainer.withValues(alpha: 0.45)
                : scheme.primaryContainer.withValues(alpha: 0.35),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Icon(
                        s.paused
                            ? Icons.pause_circle_filled_rounded
                            : Icons.check_circle_rounded,
                        size: 38,
                        color: s.paused ? scheme.error : Colors.greenAccent,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${s.botName} ${s.botUsername.isNotEmpty ? "(@${s.botUsername})" : ""}',
                              style: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.bold,
                              ),
                            ),
                            const SizedBox(height: 3),
                            Text(
                              '${s.paused ? "متوقف مؤقتاً" : "يعمل الآن"} • ${s.mode} (${s.maxFileSizeMb >= 1000 ? "2GB" : "50MB"}) • ${s.approvalRequired ? "🔒 بالموافقة" : "🌍 مفتوح للجميع"}',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      FilledButton.tonalIcon(
                        onPressed: _togglingPause
                            ? null
                            : () => _togglePause(!s.paused),
                        icon: Icon(
                          s.paused
                              ? Icons.play_arrow_rounded
                              : Icons.pause_rounded,
                        ),
                        label: Text(s.paused ? 'استئناف البوت' : 'إيقاف مؤقت'),
                      ),
                      OutlinedButton.icon(
                        onPressed: _savingSettings
                            ? null
                            : () => _updateSettings(
                                  {'approval_required': !s.approvalRequired},
                                  successMsg: !s.approvalRequired
                                      ? 'تم تفعيل وضع موافقة المشرف للمستخدمين الجدد.'
                                      : 'أصبح البوت مفتوحاً للجميع.',
                                ),
                        icon: Icon(
                          s.approvalRequired
                              ? Icons.public_rounded
                              : Icons.verified_user_rounded,
                        ),
                        label: Text(
                          s.approvalRequired
                              ? 'فتح للجميع'
                              : 'إلزام الموافقة',
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Cloudflare Tunnel Remote Access Card
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(
                        Icons.cloud_done_rounded,
                        color: s.tunnel.running
                            ? Colors.greenAccent
                            : scheme.onSurfaceVariant,
                      ),
                      const SizedBox(width: 8),
                      const Expanded(
                        child: Text(
                          'الوصول عن بُعد من الإنترنت (Cloudflare Tunnel)',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                      ),
                      FilledButton.tonalIcon(
                        onPressed: _togglingTunnel
                            ? null
                            : () => _toggleTunnel(!s.tunnel.running),
                        icon: _togglingTunnel
                            ? const SizedBox(
                                width: 14,
                                height: 14,
                                child:
                                    CircularProgressIndicator(strokeWidth: 2),
                              )
                            : Icon(
                                s.tunnel.running
                                    ? Icons.stop_rounded
                                    : Icons.rocket_launch_rounded,
                                size: 18,
                              ),
                        label: Text(s.tunnel.running ? 'إيقاف' : 'تشغيل'),
                      ),
                    ],
                  ),
                  if (s.tunnel.running && s.tunnel.url.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: SelectableText(
                            s.tunnel.url,
                            textDirection: TextDirection.ltr,
                            style: TextStyle(
                              color: scheme.primary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                        IconButton(
                          tooltip: 'نسخ الرابط',
                          icon: const Icon(Icons.copy_rounded, size: 18),
                          onPressed: () async {
                            await Clipboard.setData(
                              ClipboardData(text: s.tunnel.url),
                            );
                            _showSnack('تم نسخ رابط النفق للاتصال من أي شبكة.');
                          },
                        ),
                      ],
                    ),
                  ] else if (s.tunnel.error.isNotEmpty) ...[
                    const SizedBox(height: 6),
                    Text(
                      s.tunnel.error,
                      style: TextStyle(color: scheme.error, fontSize: 12),
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Live Active Downloads Monitor
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const Icon(Icons.bolt_rounded, color: Colors.amberAccent),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'التحميلات الجارية الآن (${_liveJobs.length} / ${s.maxConcurrentDownloads})',
                          style: const TextStyle(fontWeight: FontWeight.bold),
                        ),
                      ),
                      IconButton(
                        tooltip: 'تحديث الجارية',
                        icon: const Icon(Icons.refresh_rounded, size: 18),
                        onPressed: _loadLiveJobs,
                      ),
                    ],
                  ),
                  if (_liveJobs.isEmpty)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        'لا توجد تحميلات جارية في هذه اللحظة.',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    )
                  else
                    ..._liveJobs.map(
                      (j) => ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(
                          '${j.userName} • ${j.platform.toUpperCase()} (${j.stage})',
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        subtitle: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              j.title.isNotEmpty ? j.title : j.url,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                            const SizedBox(height: 4),
                            LinearProgressIndicator(
                              value: j.progressPct > 0
                                  ? j.progressPct / 100.0
                                  : null,
                            ),
                          ],
                        ),
                        trailing: IconButton(
                          tooltip: 'إلغاء التحميل',
                          icon: Icon(
                            Icons.cancel_rounded,
                            color: scheme.error,
                          ),
                          onPressed: () => _cancelLiveJob(j.jobId),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),

          // KPI Grid
          LayoutBuilder(
            builder: (context, constraints) {
              final cols = constraints.maxWidth > 760 ? 4 : 2;
              return GridView.count(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                crossAxisCount: cols,
                mainAxisSpacing: 10,
                crossAxisSpacing: 10,
                childAspectRatio: 1.85,
                children: [
                  _StatCard(
                    title: 'المستخدمون',
                    value: '${s.totalUsers}',
                    icon: Icons.people_rounded,
                    color: Colors.blueAccent,
                  ),
                  _StatCard(
                    title: 'بانتظار الموافقة',
                    value: '${s.pendingUsers}',
                    icon: Icons.hourglass_top_rounded,
                    color: Colors.orangeAccent,
                  ),
                  _StatCard(
                    title: 'التحميلات الناجحة',
                    value: '${s.totalDownloads}',
                    icon: Icons.download_done_rounded,
                    color: Colors.greenAccent,
                  ),
                  _StatCard(
                    title: 'توفير الكاش',
                    value: formatBytes(s.cacheSavedBytes),
                    icon: Icons.flash_on_rounded,
                    color: Colors.cyanAccent,
                  ),
                  _StatCard(
                    title: 'جدد (24 ساعة)',
                    value: '${s.users24h}',
                    icon: Icons.person_add_rounded,
                    color: Colors.tealAccent,
                  ),
                  _StatCard(
                    title: 'تحميلات (24س)',
                    value: '${s.downloads24h}',
                    icon: Icons.today_rounded,
                    color: Colors.amberAccent,
                  ),
                  _StatCard(
                    title: 'الفاشلة',
                    value: '${s.failedDownloads}',
                    icon: Icons.error_outline_rounded,
                    color: Colors.redAccent,
                  ),
                  _StatCard(
                    title: 'المحظورون',
                    value: '${s.bannedUsers}',
                    icon: Icons.block_rounded,
                    color: Colors.pinkAccent,
                  ),
                ],
              );
            },
          ),
          const SizedBox(height: 14),

          // Platform Breakdown
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'التحميلات حسب المنصة',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 12),
                  if (s.byPlatform.isEmpty)
                    const Text('لا توجد تحميلات مسجلة بعد.')
                  else
                    ...s.byPlatform.entries.map((entry) {
                      final ratio = entry.value / maxPlatformCount;
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Text(entry.key.toUpperCase()),
                                Text(
                                  '${entry.value}',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.bold,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            ClipRRect(
                              borderRadius: BorderRadius.circular(6),
                              child: LinearProgressIndicator(
                                value: ratio,
                                minHeight: 8,
                              ),
                            ),
                          ],
                        ),
                      );
                    }),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  // ------------------------------------------------------------------
  // TAB 1: Users (Search + Filters + Sort + Moderation + CSV)
  // ------------------------------------------------------------------

  Widget _buildUsersTab() {
    final totalPages = (_usersTotal / 25).ceil().clamp(1, 9999);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 6),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _userSearchController,
                  decoration: InputDecoration(
                    hintText: 'ابحث بالاسم أو اليوزر أو ID...',
                    prefixIcon: const Icon(Icons.search_rounded),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.clear_rounded),
                      onPressed: () {
                        _userSearchController.clear();
                        _loadUsers(page: 1);
                      },
                    ),
                    isDense: true,
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(14),
                    ),
                  ),
                  onSubmitted: (_) => _loadUsers(page: 1),
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filledTonal(
                tooltip: 'تصدير CSV',
                icon: const Icon(Icons.download_rounded),
                onPressed: () => _exportCsv(isUsers: true),
              ),
            ],
          ),
        ),
        SizedBox(
          height: 42,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            children: [
              for (final f in const [
                ('all', 'الكل'),
                ('pending', '⏳ بانتظار الموافقة'),
                ('banned', '🚫 المحظورون'),
                ('custom_limits', '⚙️ حدود مخصصة'),
                ('admins', '👑 المشرفون'),
              ])
                Padding(
                  padding: const EdgeInsets.only(left: 6),
                  child: ChoiceChip(
                    label: Text(f.$2),
                    selected: _usersFilter == f.$1,
                    onSelected: (_) {
                      setState(() => _usersFilter = f.$1);
                      _loadUsers(page: 1);
                    },
                  ),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          child: Row(
            children: [
              Text(
                'الإجمالي: $_usersTotal',
                style: Theme.of(context).textTheme.bodySmall,
              ),
              const Spacer(),
              DropdownButton<String>(
                value: _usersSort,
                isDense: true,
                underline: const SizedBox.shrink(),
                items: const [
                  DropdownMenuItem(value: 'downloads', child: Text('ترتيب: الأكثر تحميلاً')),
                  DropdownMenuItem(value: 'size', child: Text('ترتيب: الأكبر حجماً')),
                  DropdownMenuItem(value: 'recent', child: Text('ترتيب: آخر نشاط')),
                  DropdownMenuItem(value: 'name', child: Text('ترتيب: الاسم')),
                ],
                onChanged: (v) {
                  if (v == null) return;
                  setState(() => _usersSort = v);
                  _loadUsers(page: 1);
                },
              ),
            ],
          ),
        ),
        Expanded(
          child: _loadingUsers
              ? const Center(child: CircularProgressIndicator())
              : RefreshIndicator(
                  onRefresh: () => _loadUsers(),
                  child: _users.isEmpty
                      ? ListView(
                          children: const [
                            SizedBox(height: 80),
                            Center(child: Text('لا يوجد مستخدمون مطابقون.')),
                          ],
                        )
                      : ListView.separated(
                          padding: const EdgeInsets.all(12),
                          itemCount: _users.length,
                          separatorBuilder: (_, _) => const SizedBox(height: 6),
                          itemBuilder: (_, idx) {
                            final u = _users[idx];
                            final q = u.quota;
                            return Card(
                              child: ListTile(
                                onTap: () => _openUserSheet(u),
                                leading: CircleAvatar(
                                  backgroundColor: u.isBanned
                                      ? Colors.redAccent.withValues(alpha: 0.3)
                                      : null,
                                  child: Text(
                                    u.displayName.characters.first
                                        .toUpperCase(),
                                  ),
                                ),
                                title: Row(
                                  children: [
                                    Expanded(
                                      child: Text(
                                        u.displayName,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          fontWeight: FontWeight.bold,
                                        ),
                                      ),
                                    ),
                                    if (u.isBanned)
                                      const Text('🚫 ', style: TextStyle(fontSize: 13)),
                                    if (u.approvalStatus == 'pending')
                                      const Text('⏳ ', style: TextStyle(fontSize: 13)),
                                    if (u.isAdmin)
                                      const Text('👑 ', style: TextStyle(fontSize: 13)),
                                    if (q.isCustom)
                                      const Text('⚙️', style: TextStyle(fontSize: 13)),
                                  ],
                                ),
                                subtitle: Text(
                                  'ID: ${u.userId}${u.username.isNotEmpty ? " • @${u.username}" : ""}\n'
                                  '📥 ${u.successCount} ناجحة • ❌ ${u.failedCount} فاشلة • 💾 ${formatBytes(u.totalBytes)}',
                                ),
                                isThreeLine: true,
                                trailing: IconButton(
                                  tooltip: 'فيديوهاته',
                                  icon: const Icon(Icons.video_library_rounded),
                                  onPressed: () {
                                    setState(() {
                                      _tabIndex = 2;
                                      _historyFilterLabel =
                                          '${u.displayName} (${u.userId})';
                                    });
                                    _loadHistory(page: 1, filterUserId: u.userId);
                                  },
                                ),
                              ),
                            );
                          },
                        ),
                ),
        ),
        if (_usersTotal > 25)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                OutlinedButton(
                  onPressed: _usersPage > 1
                      ? () => _loadUsers(page: _usersPage - 1)
                      : null,
                  child: const Text('السابق'),
                ),
                Text('صفحة $_usersPage / $totalPages'),
                OutlinedButton(
                  onPressed: _usersPage < totalPages
                      ? () => _loadUsers(page: _usersPage + 1)
                      : null,
                  child: const Text('التالي'),
                ),
              ],
            ),
          ),
      ],
    );
  }

  // ------------------------------------------------------------------
  // TAB 2: Advanced History Explorer (User, Platform, Channel, Date, Sort)
  // ------------------------------------------------------------------

  Widget _buildHistoryTab() {
    final totalPages = (_historyTotal / 20).ceil().clamp(1, 9999);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 6),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _historySearchController,
                  decoration: InputDecoration(
                    hintText: 'ابحث بالمستخدم، القناة، العنوان، أو الرابط...',
                    prefixIcon: const Icon(Icons.search_rounded),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.clear_rounded),
                      onPressed: () {
                        _historySearchController.clear();
                        _loadHistory(page: 1);
                      },
                    ),
                    isDense: true,
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(14),
                    ),
                  ),
                  onSubmitted: (_) => _loadHistory(page: 1),
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filledTonal(
                tooltip: 'تصدير CSV',
                icon: const Icon(Icons.download_rounded),
                onPressed: () => _exportCsv(isUsers: false),
              ),
            ],
          ),
        ),
        // Platform Chips
        SizedBox(
          height: 40,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            children: [
              if (_historyFilterUserId != null)
                Padding(
                  padding: const EdgeInsets.only(left: 6),
                  child: InputChip(
                    label: Text(
                      '👤 ${_historyFilterLabel ?? _historyFilterUserId}',
                    ),
                    onDeleted: () =>
                        _loadHistory(page: 1, clearUserFilter: true),
                  ),
                ),
              for (final p in const [
                ('', 'كل المنصات'),
                ('youtube', 'YouTube'),
                ('tiktok', 'TikTok'),
                ('instagram', 'Instagram'),
                ('threads', 'Threads'),
                ('snapchat', 'Snapchat'),
              ])
                Padding(
                  padding: const EdgeInsets.only(left: 6),
                  child: ChoiceChip(
                    label: Text(p.$2),
                    selected: _historyPlatform == p.$1,
                    onSelected: (_) {
                      setState(() => _historyPlatform = p.$1);
                      _loadHistory(page: 1);
                    },
                  ),
                ),
            ],
          ),
        ),
        // Date Range + Status + Sort bar
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                DropdownButton<String>(
                  value: _historyDateRange,
                  isDense: true,
                  underline: const SizedBox.shrink(),
                  items: const [
                    DropdownMenuItem(value: 'all', child: Text('📅 كل التواريخ')),
                    DropdownMenuItem(value: 'today', child: Text('📅 اليوم')),
                    DropdownMenuItem(value: '7d', child: Text('📅 آخر 7 أيام')),
                    DropdownMenuItem(value: '30d', child: Text('📅 آخر 30 يوم')),
                  ],
                  onChanged: (v) {
                    if (v == null) return;
                    setState(() => _historyDateRange = v);
                    _loadHistory(page: 1);
                  },
                ),
                const SizedBox(width: 10),
                DropdownButton<String>(
                  value: _historyStatus,
                  isDense: true,
                  underline: const SizedBox.shrink(),
                  items: const [
                    DropdownMenuItem(value: '', child: Text('الحالة: الكل')),
                    DropdownMenuItem(value: 'success', child: Text('✅ ناجحة')),
                    DropdownMenuItem(value: 'failed', child: Text('❌ فاشلة')),
                  ],
                  onChanged: (v) {
                    if (v == null) return;
                    setState(() => _historyStatus = v);
                    _loadHistory(page: 1);
                  },
                ),
                const SizedBox(width: 10),
                DropdownButton<String>(
                  value: _historySort,
                  isDense: true,
                  underline: const SizedBox.shrink(),
                  items: const [
                    DropdownMenuItem(value: 'date_desc', child: Text('ترتيب: الأحدث')),
                    DropdownMenuItem(value: 'date_asc', child: Text('ترتيب: الأقدم')),
                    DropdownMenuItem(value: 'platform', child: Text('ترتيب: المنصة')),
                    DropdownMenuItem(value: 'user', child: Text('ترتيب: اسم المستخدم')),
                    DropdownMenuItem(value: 'channel', child: Text('ترتيب: القناة')),
                    DropdownMenuItem(value: 'size', child: Text('ترتيب: الحجم')),
                  ],
                  onChanged: (v) {
                    if (v == null) return;
                    setState(() => _historySort = v);
                    _loadHistory(page: 1);
                  },
                ),
              ],
            ),
          ),
        ),
        Expanded(
          child: _loadingHistory
              ? const Center(child: CircularProgressIndicator())
              : RefreshIndicator(
                  onRefresh: () => _loadHistory(),
                  child: _history.isEmpty
                      ? ListView(
                          children: const [
                            SizedBox(height: 80),
                            Center(child: Text('لا توجد نتائج مطابقة للفلتر.')),
                          ],
                        )
                      : ListView.separated(
                          padding: const EdgeInsets.all(12),
                          itemCount: _history.length,
                          separatorBuilder: (_, _) => const SizedBox(height: 8),
                          itemBuilder: (_, idx) {
                            final h = _history[idx];
                            final who = h.firstName.isNotEmpty
                                ? h.firstName
                                : 'ID ${h.userId}';
                            return Card(
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Icon(
                                          h.fromCache
                                              ? Icons.flash_on_rounded
                                              : (h.isSuccess
                                                  ? Icons.check_circle_rounded
                                                  : Icons.cancel_rounded),
                                          size: 18,
                                          color: h.fromCache
                                              ? Colors.cyanAccent
                                              : (h.isSuccess
                                                  ? Colors.greenAccent
                                                  : Colors.redAccent),
                                        ),
                                        const SizedBox(width: 6),
                                        Text(
                                          h.platform.toUpperCase(),
                                          style: const TextStyle(
                                            fontWeight: FontWeight.bold,
                                          ),
                                        ),
                                        if (h.quality.isNotEmpty) ...[
                                          const SizedBox(width: 6),
                                          Text('(${h.quality})'),
                                        ],
                                        if (h.fileSizeBytes > 0) ...[
                                          const SizedBox(width: 6),
                                          Text('• ${formatBytes(h.fileSizeBytes)}'),
                                        ],
                                        const Spacer(),
                                        Text(
                                          formatTimestamp(h.createdAt),
                                          style: Theme.of(context)
                                              .textTheme
                                              .bodySmall,
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 6),
                                    if (h.title.isNotEmpty) ...[
                                      Text(
                                        h.title,
                                        maxLines: 2,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                      const SizedBox(height: 6),
                                    ],
                                    Wrap(
                                      spacing: 6,
                                      runSpacing: 4,
                                      children: [
                                        ActionChip(
                                          visualDensity: VisualDensity.compact,
                                          avatar: const Icon(
                                            Icons.person_rounded,
                                            size: 14,
                                          ),
                                          label: Text('$who (${h.userId})'),
                                          onPressed: () {
                                            setState(() {
                                              _historyFilterLabel =
                                                  '$who (${h.userId})';
                                            });
                                            _loadHistory(
                                              page: 1,
                                              filterUserId: h.userId,
                                            );
                                          },
                                        ),
                                        if (h.channel.isNotEmpty)
                                          ActionChip(
                                            visualDensity:
                                                VisualDensity.compact,
                                            avatar: const Icon(
                                              Icons.tv_rounded,
                                              size: 14,
                                            ),
                                            label: Text(h.channel),
                                            onPressed: () {
                                              _historySearchController.text =
                                                  h.channel;
                                              _loadHistory(page: 1);
                                            },
                                          ),
                                      ],
                                    ),
                                    const SizedBox(height: 6),
                                    SelectableText(
                                      h.url,
                                      textDirection: TextDirection.ltr,
                                      style: TextStyle(
                                        color: Theme.of(context)
                                            .colorScheme
                                            .primary,
                                        fontSize: 12,
                                      ),
                                    ),
                                    const SizedBox(height: 8),
                                    Row(
                                      children: [
                                        FilledButton.tonalIcon(
                                          onPressed: () async {
                                            final uri = Uri.tryParse(h.url);
                                            if (uri != null) {
                                              await launchUrl(
                                                uri,
                                                mode: LaunchMode
                                                    .externalApplication,
                                              );
                                            }
                                          },
                                          icon: const Icon(
                                            Icons.open_in_new_rounded,
                                            size: 16,
                                          ),
                                          label: const Text('فتح الرابط'),
                                        ),
                                        const SizedBox(width: 8),
                                        OutlinedButton.icon(
                                          onPressed: () async {
                                            await Clipboard.setData(
                                              ClipboardData(text: h.url),
                                            );
                                            _showSnack('تم نسخ الرابط.');
                                          },
                                          icon: const Icon(
                                            Icons.copy_rounded,
                                            size: 16,
                                          ),
                                          label: const Text('نسخ'),
                                        ),
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                            );
                          },
                        ),
                ),
        ),
        if (_historyTotal > 20)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                OutlinedButton(
                  onPressed: _historyPage > 1
                      ? () => _loadHistory(page: _historyPage - 1)
                      : null,
                  child: const Text('السابق'),
                ),
                Text('صفحة $_historyPage / $totalPages'),
                OutlinedButton(
                  onPressed: _historyPage < totalPages
                      ? () => _loadHistory(page: _historyPage + 1)
                      : null,
                  child: const Text('التالي'),
                ),
              ],
            ),
          ),
      ],
    );
  }

  // ------------------------------------------------------------------
  // TAB 3: Filters, Platforms, Default Limits, Keywords, Cache & Cookies
  // ------------------------------------------------------------------

  Widget _buildFiltersTab() {
    final s = _stats;
    if (s == null) return const Center(child: CircularProgressIndicator());
    final rt = s.runtimeSettings;

    return RefreshIndicator(
      onRefresh: () => Future.wait([_loadStats(), _loadCookies()]),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Platform Toggles
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '📡 تفعيل وتعطيل المنصات',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 6),
                  ..._platformNames.map((p) {
                    final on = rt.enabledPlatforms[p] != false;
                    return SwitchListTile(
                      dense: true,
                      title: Text(p.toUpperCase()),
                      value: on,
                      onChanged: (v) => _updateSettings(
                        {
                          'enabled_platforms': {p: v},
                        },
                        successMsg: v
                            ? 'تم تفعيل منصة $p'
                            : 'تم تعطيل منصة $p',
                      ),
                    );
                  }),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Global Limits & Default Quotas
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    '🛡️ الحدود العامة والحصص الافتراضية (0 = غير محدود)',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _defVidCtrl,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'فيديوهات يومياً',
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: _defMbCtrl,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'حجم يومي (MB)',
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _defMaxFileCtrl,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'أقصى ملف واحد (MB)',
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: _defMaxDurCtrl,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'أقصى مدة (دقائق)',
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  DropdownButtonFormField<int>(
                    initialValue: _defMaxRes,
                    decoration: const InputDecoration(
                      labelText: 'أقصى دقة فيديو مسموحة للعامة',
                      border: OutlineInputBorder(),
                    ),
                    items: const [
                      DropdownMenuItem(value: 0, child: Text('مفتوح (حتى 4K)')),
                      DropdownMenuItem(value: 2160, child: Text('2160p (4K)')),
                      DropdownMenuItem(value: 1080, child: Text('1080p')),
                      DropdownMenuItem(value: 720, child: Text('720p')),
                      DropdownMenuItem(value: 480, child: Text('480p')),
                      DropdownMenuItem(value: 360, child: Text('360p')),
                    ],
                    onChanged: (v) => setState(() => _defMaxRes = v ?? 0),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: _savingSettings
                        ? null
                        : () => _updateSettings(
                              {
                                'default_daily_video_limit':
                                    int.tryParse(_defVidCtrl.text.trim()) ?? 0,
                                'default_daily_mb_limit':
                                    int.tryParse(_defMbCtrl.text.trim()) ?? 0,
                                'default_max_file_mb':
                                    int.tryParse(_defMaxFileCtrl.text.trim()) ??
                                        0,
                                'default_max_duration_min':
                                    int.tryParse(_defMaxDurCtrl.text.trim()) ??
                                        0,
                                'default_max_resolution': _defMaxRes,
                              },
                              successMsg: 'تم حفظ الحدود العامة بنجاح.',
                            ),
                    icon: const Icon(Icons.save_rounded),
                    label: const Text('حفظ الحدود العامة'),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Blocked Keywords / Channels
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    '🚫 فلتر الكلمات والقنوات المحظورة',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _keywordController,
                          decoration: const InputDecoration(
                            hintText: 'أضف كلمة أو اسم قناة لمنع تحميلها...',
                            border: OutlineInputBorder(),
                            isDense: true,
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton(
                        onPressed: () {
                          final kw = _keywordController.text.trim().toLowerCase();
                          if (kw.isEmpty) return;
                          final next = {...rt.blockedKeywords, kw}.toList();
                          _keywordController.clear();
                          _updateSettings(
                            {'blocked_keywords': next},
                            successMsg: 'تمت إضافة "$kw" لقائمة الحظر.',
                          );
                        },
                        child: const Text('إضافة'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  if (rt.blockedKeywords.isEmpty)
                    Text(
                      'لا توجد كلمات محظورة حالياً.',
                      style: Theme.of(context).textTheme.bodySmall,
                    )
                  else
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: rt.blockedKeywords
                          .map(
                            (kw) => InputChip(
                              label: Text(kw),
                              onDeleted: () {
                                final next = rt.blockedKeywords
                                    .where((x) => x != kw)
                                    .toList();
                                _updateSettings(
                                  {'blocked_keywords': next},
                                  successMsg: 'تمت إزالة "$kw".',
                                );
                              },
                            ),
                          )
                          .toList(),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // File-ID Cache
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      '⚡ التخزين المؤقت الذكي (file_id Cache)',
                      style: TextStyle(fontWeight: FontWeight.bold),
                    ),
                    subtitle: Text(
                      'ملفات مخزّنة: ${s.cacheEntries} • استخدامات: ${s.cacheHits} • وفّر: ${formatBytes(s.cacheSavedBytes)}',
                    ),
                    value: rt.cacheEnabled,
                    onChanged: (v) => _updateSettings(
                      {'cache_enabled': v},
                      successMsg: v ? 'تم تفعيل الكاش السريع.' : 'تم تعطيل الكاش.',
                    ),
                  ),
                  OutlinedButton.icon(
                    onPressed: _clearCache,
                    icon: const Icon(Icons.cleaning_services_rounded),
                    label: const Text('تفريغ الكاش بالكامل'),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // Cookies Manager
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '🍪 إدارة ملفات Cookies للمنصات',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 8),
                  ..._cookies.map(
                    (c) => ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(c.platform.toUpperCase()),
                      subtitle: Text(
                        c.exists
                            ? 'موجود (${formatBytes(c.sizeBytes)})'
                            : 'غير مضاف',
                      ),
                      trailing: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          TextButton(
                            onPressed: () => _openCookieDialog(c.platform),
                            child: Text(c.exists ? 'تحديث' : 'إضافة'),
                          ),
                          if (c.exists)
                            IconButton(
                              icon: const Icon(Icons.delete_outline_rounded),
                              onPressed: () async {
                                await widget.client.deleteCookie(c.platform);
                                await _loadCookies();
                                _showSnack('تم حذف كوكيز ${c.platform}.');
                              },
                            ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  // ------------------------------------------------------------------
  // TAB 4: Broadcast, Multi-Admin, Performance/Alerts/Messages & Updates
  // ------------------------------------------------------------------

  Widget _buildAdminAndSettingsTab() {
    final s = _stats;
    if (s == null) return const Center(child: CircularProgressIndicator());
    final rt = s.runtimeSettings;

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        // Broadcast
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  '📣 إرسال رسالة جماعية (Broadcast)',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _broadcastController,
                  maxLines: 3,
                  decoration: const InputDecoration(
                    hintText: 'اكتب الرسالة التي ستُرسل لجميع المستخدمين النشطين...',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                FilledButton.icon(
                  onPressed: _sendingBroadcast ? null : _sendBroadcast,
                  icon: _sendingBroadcast
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.send_rounded),
                  label: Text(
                    _sendingBroadcast ? 'جاري الإرسال...' : 'إرسال للجميع',
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),

        // Multi-Admin Management
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  '👑 إدارة المشرفين (Multi-Admin)',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 6),
                Text(
                  'المالك الأساسي (.env): ${_owners.join(", ")}',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _newAdminIdController,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'User ID للمشرف الجديد',
                          border: OutlineInputBorder(),
                          isDense: true,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      onPressed: () async {
                        final id = int.tryParse(
                          _newAdminIdController.text.trim(),
                        );
                        if (id == null || id <= 0) {
                          _showSnack('أدخل رقم User ID صحيحاً.', isError: true);
                          return;
                        }
                        try {
                          await widget.client.addAdmin(
                            userId: id,
                            note: _newAdminNoteController.text.trim(),
                          );
                          _newAdminIdController.clear();
                          _newAdminNoteController.clear();
                          await _loadAdmins();
                          _showSnack('تمت إضافة المشرف $id بنجاح.');
                        } catch (e) {
                          _showSnack('فشل الإضافة: $e', isError: true);
                        }
                      },
                      child: const Text('إضافة'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (_extraAdmins.isEmpty)
                  Text(
                    'لا يوجد مشرفون إضافيون حالياً.',
                    style: Theme.of(context).textTheme.bodySmall,
                  )
                else
                  ..._extraAdmins.map(
                    (a) => ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.admin_panel_settings_rounded),
                      title: Text(
                        '${a.firstName.isNotEmpty ? a.firstName : "مشرف"} (${a.userId})',
                      ),
                      subtitle: a.username.isNotEmpty
                          ? Text('@${a.username}')
                          : null,
                      trailing: IconButton(
                        icon: const Icon(Icons.delete_outline_rounded),
                        onPressed: () async {
                          await widget.client.removeAdmin(a.userId);
                          await _loadAdmins();
                          _showSnack('تمت إزالة المشرف ${a.userId}.');
                        },
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),

        // Performance, Alerts, Custom Messages & Tunnel Settings
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  '⚙️ الأداء والتنبيهات والرسائل المخصّصة',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _maxConcCtrl,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'تحميلات متزامنة',
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: TextField(
                        controller: _rateCountCtrl,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'طلبات/نافذة',
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: TextField(
                        controller: _rateWinCtrl,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'النافذة (ث)',
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: const Text('تنبيه الأدمن عند انضمام مستخدم جديد'),
                  value: rt.notifyNewUser,
                  onChanged: (v) => _updateSettings({'notify_new_user': v}),
                ),
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: const Text('تنبيه الأدمن عند طلب موافقة جديد'),
                  value: rt.notifyApprovalRequest,
                  onChanged: (v) =>
                      _updateSettings({'notify_approval_request': v}),
                ),
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: const Text('تشغيل نفق Cloudflare تلقائياً مع البوت'),
                  value: rt.tunnelAutoStart,
                  onChanged: (v) => _updateSettings({'tunnel_auto_start': v}),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _largeAlertCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'تنبيه الأدمن عند تحميل ملف أكبر من (MB) (0=معطّل)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _welcomeArCtrl,
                  maxLines: 2,
                  decoration: const InputDecoration(
                    labelText: 'رسالة الترحيب العربية المخصّصة (اتركه فارغاً للافتراضي)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _maintArCtrl,
                  maxLines: 2,
                  decoration: const InputDecoration(
                    labelText: 'رسالة الصيانة العربية المخصّصة (اختياري)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _tunnelTokenCtrl,
                  textDirection: TextDirection.ltr,
                  decoration: const InputDecoration(
                    labelText: 'Cloudflare Tunnel Token (اختياري لرابط ثابت)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                FilledButton.tonalIcon(
                  onPressed: _savingSettings
                      ? null
                      : () => _updateSettings(
                            {
                              'max_concurrent_downloads':
                                  int.tryParse(_maxConcCtrl.text.trim()) ?? 3,
                              'rate_limit_count':
                                  int.tryParse(_rateCountCtrl.text.trim()) ?? 5,
                              'rate_limit_window_seconds':
                                  int.tryParse(_rateWinCtrl.text.trim()) ?? 60,
                              'notify_large_file_mb':
                                  int.tryParse(_largeAlertCtrl.text.trim()) ?? 0,
                              'welcome_message_ar': _welcomeArCtrl.text.trim(),
                              'maintenance_message_ar': _maintArCtrl.text.trim(),
                              'tunnel_token': _tunnelTokenCtrl.text.trim(),
                            },
                            successMsg: 'تم حفظ إعدادات البوت بنجاح.',
                          ),
                  icon: const Icon(Icons.save_rounded),
                  label: const Text('حفظ إعدادات الأداء والرسائل'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),

        // GitHub Updates Card
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    const Icon(Icons.system_update_rounded),
                    const SizedBox(width: 8),
                    const Expanded(
                      child: Text(
                        'تحديثات التطبيق (GitHub)',
                        style: TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                    ),
                    Chip(label: Text('v$appVersion')),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  _updateInfo != null && _updateInfo!.hasUpdate
                      ? 'يتوفر إصدار جديد: ${_updateInfo!.tagName}'
                      : 'المستودع: $githubRepo',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.tonalIcon(
                        onPressed: _checkingUpdate
                            ? null
                            : () => _checkForUpdates(silent: false),
                        icon: _checkingUpdate
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : const Icon(Icons.refresh_rounded),
                        label: Text(
                          _checkingUpdate
                              ? 'جاري الفحص...'
                              : 'التحقق من التحديثات',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    OutlinedButton.icon(
                      onPressed: () async {
                        final uri = Uri.tryParse(_updater.releasesUrl);
                        if (uri != null) {
                          await launchUrl(
                            uri,
                            mode: LaunchMode.externalApplication,
                          );
                        }
                      },
                      icon: const Icon(Icons.open_in_new_rounded, size: 16),
                      label: const Text('الإصدارات'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),

        // Connection Info
        Card(
          child: ListTile(
            leading: const Icon(Icons.dns_rounded),
            title: const Text('اتصال السيرفر'),
            subtitle: Text(
              widget.client.baseUrl,
              textDirection: TextDirection.ltr,
            ),
            trailing: OutlinedButton.icon(
              onPressed: widget.onDisconnect,
              icon: const Icon(Icons.logout_rounded),
              label: const Text('تغيير السيرفر'),
            ),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final destinations = const [
      (icon: Icons.dashboard_rounded, label: 'الرئيسية'),
      (icon: Icons.people_rounded, label: 'المستخدمون'),
      (icon: Icons.video_library_rounded, label: 'الفيديوهات'),
      (icon: Icons.tune_rounded, label: 'الفلاتر'),
      (icon: Icons.settings_rounded, label: 'الإدارة'),
    ];

    final pages = [
      _buildDashboardTab(),
      _buildUsersTab(),
      _buildHistoryTab(),
      _buildFiltersTab(),
      _buildAdminAndSettingsTab(),
    ];

    final isWide = MediaQuery.of(context).size.width >= 760;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Ali Tube Control v2.0'),
        actions: [
          IconButton(
            tooltip: 'تحديث',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _loadAllInitial,
          ),
        ],
      ),
      body: isWide
          ? Row(
              children: [
                NavigationRail(
                  selectedIndex: _tabIndex,
                  onDestinationSelected: (i) => setState(() => _tabIndex = i),
                  labelType: NavigationRailLabelType.all,
                  destinations: destinations
                      .map(
                        (d) => NavigationRailDestination(
                          icon: Icon(d.icon),
                          label: Text(d.label),
                        ),
                      )
                      .toList(),
                ),
                const VerticalDivider(width: 1),
                Expanded(child: pages[_tabIndex]),
              ],
            )
          : pages[_tabIndex],
      bottomNavigationBar: isWide
          ? null
          : NavigationBar(
              selectedIndex: _tabIndex,
              onDestinationSelected: (i) => setState(() => _tabIndex = i),
              destinations: destinations
                  .map(
                    (d) => NavigationDestination(
                      icon: Icon(d.icon),
                      label: d.label,
                    ),
                  )
                  .toList(),
            ),
    );
  }
}

class _StatCard extends StatelessWidget {
  final String title;
  final String value;
  final IconData icon;
  final Color color;

  const _StatCard({
    required this.title,
    required this.value,
    required this.icon,
    required this.color,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Flexible(
                  child: Text(
                    title,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
                Icon(icon, color: color, size: 18),
              ],
            ),
            Text(
              value,
              style: Theme.of(context).textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
            ),
          ],
        ),
      ),
    );
  }
}
