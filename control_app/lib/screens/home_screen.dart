import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api_client.dart';
import '../models.dart';
import '../updater.dart';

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

  // Dashboard
  BotStats? _stats;
  bool _loadingStats = true;
  bool _togglingPause = false;
  String? _statsError;

  // Users
  List<UserItem> _users = [];
  int _usersTotal = 0;
  int _usersPage = 1;
  bool _loadingUsers = false;
  final _userSearchController = TextEditingController();

  // History
  List<HistoryItem> _history = [];
  int _historyTotal = 0;
  int _historyPage = 1;
  int? _historyFilterUserId;
  String? _historyFilterLabel;
  bool _loadingHistory = false;

  // Broadcast & default quota
  final _broadcastController = TextEditingController();
  bool _sendingBroadcast = false;
  final _defVidController = TextEditingController();
  final _defMbController = TextEditingController();
  bool _savingDefQuota = false;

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
    _broadcastController.dispose();
    _defVidController.dispose();
    _defMbController.dispose();
    super.dispose();
  }

  Future<void> _loadAllInitial() async {
    await Future.wait([
      _loadStats(),
      _loadUsers(),
      _loadHistory(),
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

  // ------------------------------------------------------------------
  // Data loaders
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
        _defVidController.text = '${s.defaultVideoLimit}';
        _defMbController.text = '${s.defaultMbLimit}';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _statsError = e.toString());
    } finally {
      if (mounted) setState(() => _loadingStats = false);
    }
  }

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

  Future<void> _loadUsers({int? page}) async {
    final targetPage = page ?? _usersPage;
    setState(() => _loadingUsers = true);
    try {
      final res = await widget.client.getUsers(
        page: targetPage,
        limit: 25,
        search: _userSearchController.text,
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

  Future<void> _loadHistory({int? page, int? filterUserId, bool clearFilter = false}) async {
    final targetPage = page ?? _historyPage;
    final uid = clearFilter ? null : (filterUserId ?? _historyFilterUserId);
    setState(() {
      _loadingHistory = true;
      if (clearFilter) {
        _historyFilterUserId = null;
        _historyFilterLabel = null;
      } else if (filterUserId != null) {
        _historyFilterUserId = filterUserId;
      }
    });
    try {
      final res = await widget.client.getHistory(
        userId: uid,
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

  Future<void> _saveDefaultQuota() async {
    final v = int.tryParse(_defVidController.text.trim());
    final m = int.tryParse(_defMbController.text.trim());
    if (v == null || m == null || v < 0 || m < 0) {
      _showSnack('أدخل أرقاماً صحيحة (0 = غير محدود).', isError: true);
      return;
    }
    setState(() => _savingDefQuota = true);
    try {
      await widget.client.updateDefaultQuota(videoLimit: v, mbLimit: m);
      await _loadStats();
      await _loadUsers();
      _showSnack('تم تحديث الحصة الافتراضية لجميع المستخدمين.');
    } catch (e) {
      _showSnack('فشل التحديث: $e', isError: true);
    } finally {
      if (mounted) setState(() => _savingDefQuota = false);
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
  // User Quota Dialog & Detail Sheet
  // ------------------------------------------------------------------

  Future<void> _openUserQuotaDialog(UserItem user) async {
    final vidCtrl = TextEditingController(text: '${user.quota.videoLimit}');
    final mbCtrl = TextEditingController(text: '${user.quota.mbLimit}');

    final action = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('تعديل حصة ${user.displayName}'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              'ضع 0 لجعل الخانة غير محدودة (خلال 24 ساعة).',
              style: Theme.of(ctx).textTheme.bodySmall,
            ),
            const SizedBox(height: 14),
            TextField(
              controller: vidCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(
                labelText: 'عدد الفيديوهات اليومي',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: mbCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(
                labelText: 'الحجم اليومي المسموح (MB)',
                border: OutlineInputBorder(),
              ),
            ),
          ],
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
    );

    if (action == null) return;
    try {
      if (action == 'reset') {
        await widget.client.updateUserQuota(userId: user.userId, reset: true);
        _showSnack('تم إرجاع ${user.displayName} إلى الحصة الافتراضية.');
      } else {
        final v = int.tryParse(vidCtrl.text.trim()) ?? 0;
        final m = int.tryParse(mbCtrl.text.trim()) ?? 0;
        await widget.client.updateUserQuota(
          userId: user.userId,
          videoLimit: v < 0 ? 0 : v,
          mbLimit: m < 0 ? 0 : m,
        );
        _showSnack('تم حفظ الحصة المخصصة لـ ${user.displayName}.');
      }
      await _loadUsers();
    } catch (e) {
      _showSnack('فشل حفظ الحصة: $e', isError: true);
    }
  }

  Future<void> _openUserSheet(UserItem user) async {
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) {
        final q = user.quota;
        final vidText = q.videoLimit > 0 ? '${q.videoLimit}' : 'غير محدود';
        final mbText = q.mbLimit > 0 ? '${q.mbLimit} MB' : 'غير محدود';
        return Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 28),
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
                  if (user.isAdmin)
                    const Chip(label: Text('مشرف')),
                ],
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  Chip(label: Text('ناجحة: ${user.successCount}')),
                  Chip(label: Text('فاشلة: ${user.failedCount}')),
                  Chip(label: Text('الإجمالي: ${formatBytes(user.totalBytes)}')),
                  Chip(
                    label: Text(
                      q.isCustom ? 'الحصة: مخصصة' : 'الحصة: افتراضية',
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'الاستهلاك اليومي (آخر 24 ساعة)',
                        style: TextStyle(fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 6),
                      Text('الفيديوهات: ${q.usedVideos24h} / $vidText'),
                      Text(
                        'الحجم: ${q.usedMb24h.toStringAsFixed(1)} MB / $mbText',
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _openUserQuotaDialog(user);
                      },
                      icon: const Icon(Icons.tune_rounded),
                      label: const Text('تعديل الحصة'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        setState(() {
                          _tabIndex = 2;
                          _historyFilterLabel =
                              '${user.displayName} (${user.userId})';
                        });
                        _loadHistory(page: 1, filterUserId: user.userId);
                      },
                      icon: const Icon(Icons.history_rounded),
                      label: const Text('سجل الفيديوهات'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }

  // ------------------------------------------------------------------
  // Tab Builders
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
      onRefresh: _loadStats,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Bot Live Status Card
          Card(
            color: s.paused
                ? scheme.errorContainer.withValues(alpha: 0.5)
                : scheme.primaryContainer.withValues(alpha: 0.4),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  Icon(
                    s.paused
                        ? Icons.pause_circle_filled_rounded
                        : Icons.check_circle_rounded,
                    size: 40,
                    color: s.paused ? scheme.error : Colors.greenAccent,
                  ),
                  const SizedBox(width: 14),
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
                        const SizedBox(height: 4),
                        Text(
                          '${s.paused ? "متوقف مؤقتاً (صيانة)" : "يعمل الآن"} • وضع ${s.mode} (حد ${s.maxFileSizeMb >= 1000 ? "2GB" : "50MB"})',
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                  FilledButton.tonalIcon(
                    onPressed: _togglingPause
                        ? null
                        : () => _togglePause(!s.paused),
                    icon: Icon(
                      s.paused
                          ? Icons.play_arrow_rounded
                          : Icons.pause_rounded,
                    ),
                    label: Text(s.paused ? 'استئناف' : 'إيقاف مؤقت'),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // Stats Grid
          LayoutBuilder(
            builder: (context, constraints) {
              final cols = constraints.maxWidth > 720 ? 3 : 2;
              return GridView.count(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                crossAxisCount: cols,
                mainAxisSpacing: 10,
                crossAxisSpacing: 10,
                childAspectRatio: 1.9,
                children: [
                  _StatCard(
                    title: 'إجمالي المستخدمين',
                    value: '${s.totalUsers}',
                    icon: Icons.people_rounded,
                    color: Colors.blueAccent,
                  ),
                  _StatCard(
                    title: 'جدد (آخر 24 ساعة)',
                    value: '${s.users24h}',
                    icon: Icons.person_add_rounded,
                    color: Colors.tealAccent,
                  ),
                  _StatCard(
                    title: 'التحميلات الناجحة',
                    value: '${s.totalDownloads}',
                    icon: Icons.download_done_rounded,
                    color: Colors.greenAccent,
                  ),
                  _StatCard(
                    title: 'تحميلات (24 ساعة)',
                    value: '${s.downloads24h}',
                    icon: Icons.today_rounded,
                    color: Colors.amberAccent,
                  ),
                  _StatCard(
                    title: 'التحميلات الفاشلة',
                    value: '${s.failedDownloads}',
                    icon: Icons.error_outline_rounded,
                    color: Colors.redAccent,
                  ),
                  _StatCard(
                    title: 'جارية الآن',
                    value: '${s.activeJobs} / ${s.maxConcurrentDownloads}',
                    icon: Icons.bolt_rounded,
                    color: Colors.purpleAccent,
                  ),
                ],
              );
            },
          ),
          const SizedBox(height: 16),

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
          const SizedBox(height: 16),

          // Default Quota Summary Card
          Card(
            child: ListTile(
              leading: const Icon(Icons.shield_rounded),
              title: const Text('الحصة اليومية الافتراضية لجميع المستخدمين'),
              subtitle: Text(
                'الفيديوهات: ${s.defaultVideoLimit > 0 ? s.defaultVideoLimit : "غير محدود"}  •  '
                'الحجم: ${s.defaultMbLimit > 0 ? "${s.defaultMbLimit} MB" : "غير محدود"}',
              ),
              trailing: TextButton(
                onPressed: () => setState(() => _tabIndex = 3),
                child: const Text('تعديل'),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildUsersTab() {
    final totalPages = (_usersTotal / 25).ceil().clamp(1, 9999);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
          child: TextField(
            controller: _userSearchController,
            decoration: InputDecoration(
              hintText: 'ابحث بالاسم أو اليوزر أو رقم ID...',
              prefixIcon: const Icon(Icons.search_rounded),
              suffixIcon: IconButton(
                icon: const Icon(Icons.clear_rounded),
                onPressed: () {
                  _userSearchController.clear();
                  _loadUsers(page: 1);
                },
              ),
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
              ),
            ),
            onSubmitted: (_) => _loadUsers(page: 1),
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
                          separatorBuilder: (_, _) =>
                              const SizedBox(height: 6),
                          itemBuilder: (_, idx) {
                            final u = _users[idx];
                            final q = u.quota;
                            return Card(
                              child: ListTile(
                                onTap: () => _openUserSheet(u),
                                leading: CircleAvatar(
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
                                    if (q.isCustom)
                                      Container(
                                        padding: const EdgeInsets.symmetric(
                                          horizontal: 8,
                                          vertical: 2,
                                        ),
                                        decoration: BoxDecoration(
                                          color: Colors.amber.withValues(
                                            alpha: 0.2,
                                          ),
                                          borderRadius:
                                              BorderRadius.circular(8),
                                        ),
                                        child: const Text(
                                          'حد مخصص',
                                          style: TextStyle(fontSize: 11),
                                        ),
                                      ),
                                  ],
                                ),
                                subtitle: Text(
                                  'ID: ${u.userId}${u.username.isNotEmpty ? " • @${u.username}" : ""}\n'
                                  '📥 ${u.successCount} ناجحة • ❌ ${u.failedCount} فاشلة • 💾 ${formatBytes(u.totalBytes)}',
                                ),
                                isThreeLine: true,
                                trailing: IconButton(
                                  tooltip: 'تعديل الحصة',
                                  icon: const Icon(Icons.tune_rounded),
                                  onPressed: () => _openUserQuotaDialog(u),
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

  Widget _buildHistoryTab() {
    final totalPages = (_historyTotal / 20).ceil().clamp(1, 9999);
    return Column(
      children: [
        if (_historyFilterUserId != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
            child: Row(
              children: [
                InputChip(
                  label: Text(
                    'سجل: ${_historyFilterLabel ?? _historyFilterUserId}',
                  ),
                  onDeleted: () => _loadHistory(page: 1, clearFilter: true),
                ),
              ],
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
                            Center(child: Text('لا يوجد سجل تحميلات بعد.')),
                          ],
                        )
                      : ListView.separated(
                          padding: const EdgeInsets.all(12),
                          itemCount: _history.length,
                          separatorBuilder: (_, _) =>
                              const SizedBox(height: 8),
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
                                          h.isSuccess
                                              ? Icons.check_circle_rounded
                                              : Icons.cancel_rounded,
                                          size: 18,
                                          color: h.isSuccess
                                              ? Colors.greenAccent
                                              : Colors.redAccent,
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
                                          Text(
                                            '• ${formatBytes(h.fileSizeBytes)}',
                                          ),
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
                                      const SizedBox(height: 4),
                                    ],
                                    Text(
                                      'المستخدم: $who (${h.userId})',
                                      style:
                                          Theme.of(context).textTheme.bodySmall,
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

  Widget _buildBroadcastAndSettingsTab() {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        // Broadcast card
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Row(
                  children: [
                    Icon(Icons.campaign_rounded),
                    SizedBox(width: 8),
                    Text(
                      'إرسال رسالة جماعية (Broadcast)',
                      style: TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _broadcastController,
                  maxLines: 4,
                  decoration: const InputDecoration(
                    hintText: 'اكتب الرسالة التي ستُرسل لجميع مستخدمي البوت...',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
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
        const SizedBox(height: 16),

        // Default Quota card
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Row(
                  children: [
                    Icon(Icons.tune_rounded),
                    SizedBox(width: 8),
                    Text(
                      'الحصة اليومية الافتراضية لجميع المستخدمين',
                      style: TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  'تُطبّق خلال 24 ساعة لكل المستخدمين الذين ليس لديهم حد مخصص (0 = غير محدود).',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _defVidController,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'عدد الفيديوهات',
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: TextField(
                        controller: _defMbController,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'الحجم (MB)',
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                FilledButton.tonalIcon(
                  onPressed: _savingDefQuota ? null : _saveDefaultQuota,
                  icon: const Icon(Icons.save_rounded),
                  label: const Text('حفظ الحصة الافتراضية'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),

        // GitHub Updates Card
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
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
                          fontSize: 16,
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
                const SizedBox(height: 12),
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
                    const SizedBox(width: 10),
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
                      label: const Text('صفحة الإصدارات'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),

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
      (icon: Icons.history_rounded, label: 'الفيديوهات'),
      (icon: Icons.settings_rounded, label: 'الإذاعة والضبط'),
    ];

    final pages = [
      _buildDashboardTab(),
      _buildUsersTab(),
      _buildHistoryTab(),
      _buildBroadcastAndSettingsTab(),
    ];

    final isWide = MediaQuery.of(context).size.width >= 760;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Ali Tube Control'),
        actions: [
          IconButton(
            tooltip: 'تحديث',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () {
              if (_tabIndex == 0) _loadStats();
              if (_tabIndex == 1) _loadUsers();
              if (_tabIndex == 2) _loadHistory();
              if (_tabIndex == 3) _loadStats();
            },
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
        padding: const EdgeInsets.all(14),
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
                Icon(icon, color: color, size: 20),
              ],
            ),
            Text(
              value,
              style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
            ),
          ],
        ),
      ),
    );
  }
}
