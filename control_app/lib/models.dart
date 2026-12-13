class UserQuota {
  final int videoLimit;
  final int mbLimit;
  final int usedVideos24h;
  final int usedBytes24h;
  final bool isCustom;

  const UserQuota({
    required this.videoLimit,
    required this.mbLimit,
    required this.usedVideos24h,
    required this.usedBytes24h,
    required this.isCustom,
  });

  double get usedMb24h => usedBytes24h / (1024 * 1024);

  factory UserQuota.fromJson(Map<String, dynamic> json) {
    return UserQuota(
      videoLimit: (json['video_limit'] as num?)?.toInt() ?? 0,
      mbLimit: (json['mb_limit'] as num?)?.toInt() ?? 0,
      usedVideos24h: (json['used_videos_24h'] as num?)?.toInt() ?? 0,
      usedBytes24h: (json['used_bytes_24h'] as num?)?.toInt() ?? 0,
      isCustom: json['is_custom'] == true,
    );
  }
}

class BotStats {
  final String botName;
  final String botUsername;
  final String mode;
  final int maxFileSizeMb;
  final bool paused;
  final int totalUsers;
  final int users24h;
  final int totalDownloads;
  final int downloads24h;
  final int failedDownloads;
  final int activeJobs;
  final int maxConcurrentDownloads;
  final Map<String, int> byPlatform;
  final int defaultVideoLimit;
  final int defaultMbLimit;

  const BotStats({
    required this.botName,
    required this.botUsername,
    required this.mode,
    required this.maxFileSizeMb,
    required this.paused,
    required this.totalUsers,
    required this.users24h,
    required this.totalDownloads,
    required this.downloads24h,
    required this.failedDownloads,
    required this.activeJobs,
    required this.maxConcurrentDownloads,
    required this.byPlatform,
    required this.defaultVideoLimit,
    required this.defaultMbLimit,
  });

  factory BotStats.fromJson(Map<String, dynamic> json) {
    final rawPlatforms = (json['by_platform'] as Map<String, dynamic>?) ?? {};
    final byPlatform = rawPlatforms.map(
      (k, v) => MapEntry(k, (v as num).toInt()),
    );
    final defQ = (json['default_quota'] as Map<String, dynamic>?) ?? {};
    return BotStats(
      botName: (json['bot_name'] as String?) ?? 'Ali Tube',
      botUsername: (json['bot_username'] as String?) ?? '',
      mode: (json['mode'] as String?) ?? 'BotAPI',
      maxFileSizeMb: (json['max_file_size_mb'] as num?)?.toInt() ?? 49,
      paused: json['paused'] == true,
      totalUsers: (json['total_users'] as num?)?.toInt() ?? 0,
      users24h: (json['users_24h'] as num?)?.toInt() ?? 0,
      totalDownloads: (json['total_downloads'] as num?)?.toInt() ?? 0,
      downloads24h: (json['downloads_24h'] as num?)?.toInt() ?? 0,
      failedDownloads: (json['failed_downloads'] as num?)?.toInt() ?? 0,
      activeJobs: (json['active_jobs'] as num?)?.toInt() ?? 0,
      maxConcurrentDownloads:
          (json['max_concurrent_downloads'] as num?)?.toInt() ?? 3,
      byPlatform: byPlatform,
      defaultVideoLimit: (defQ['video_limit'] as num?)?.toInt() ?? 0,
      defaultMbLimit: (defQ['mb_limit'] as num?)?.toInt() ?? 0,
    );
  }
}

class UserItem {
  final int userId;
  final String username;
  final String firstName;
  final String language;
  final bool isAdmin;
  final int successCount;
  final int failedCount;
  final int totalBytes;
  final UserQuota quota;

  const UserItem({
    required this.userId,
    required this.username,
    required this.firstName,
    required this.language,
    required this.isAdmin,
    required this.successCount,
    required this.failedCount,
    required this.totalBytes,
    required this.quota,
  });

  String get displayName => firstName.isNotEmpty ? firstName : 'مستخدم $userId';

  factory UserItem.fromJson(Map<String, dynamic> json) {
    return UserItem(
      userId: (json['user_id'] as num).toInt(),
      username: (json['username'] as String?) ?? '',
      firstName: (json['first_name'] as String?) ?? '',
      language: (json['language'] as String?) ?? 'ar',
      isAdmin: json['is_admin'] == true,
      successCount: (json['success_count'] as num?)?.toInt() ?? 0,
      failedCount: (json['failed_count'] as num?)?.toInt() ?? 0,
      totalBytes: (json['total_bytes'] as num?)?.toInt() ?? 0,
      quota: UserQuota.fromJson(
        (json['quota'] as Map<String, dynamic>?) ?? const {},
      ),
    );
  }
}

class HistoryItem {
  final int id;
  final int userId;
  final String firstName;
  final String username;
  final String platform;
  final String title;
  final String url;
  final String mediaType;
  final String quality;
  final int fileSizeBytes;
  final String status;
  final double createdAt;

  const HistoryItem({
    required this.id,
    required this.userId,
    required this.firstName,
    required this.username,
    required this.platform,
    required this.title,
    required this.url,
    required this.mediaType,
    required this.quality,
    required this.fileSizeBytes,
    required this.status,
    required this.createdAt,
  });

  bool get isSuccess => status == 'success';

  factory HistoryItem.fromJson(Map<String, dynamic> json) {
    return HistoryItem(
      id: (json['id'] as num?)?.toInt() ?? 0,
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      firstName: (json['first_name'] as String?) ?? '',
      username: (json['username'] as String?) ?? '',
      platform: (json['platform'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      url: (json['url'] as String?) ?? '',
      mediaType: (json['media_type'] as String?) ?? 'video',
      quality: (json['quality'] as String?) ?? '',
      fileSizeBytes: (json['file_size_bytes'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? 'success',
      createdAt: (json['created_at'] as num?)?.toDouble() ?? 0,
    );
  }
}

String formatBytes(int bytes) {
  if (bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  double size = bytes.toDouble();
  for (final u in units) {
    if (size < 1024 || u == units.last) {
      return u == 'B' ? '${size.toInt()} B' : '${size.toStringAsFixed(1)} $u';
    }
    size /= 1024;
  }
  return '${size.toStringAsFixed(1)} TB';
}

String formatTimestamp(double unixSeconds) {
  if (unixSeconds <= 0) return '';
  final dt = DateTime.fromMillisecondsSinceEpoch((unixSeconds * 1000).round());
  final y = dt.year.toString().padLeft(4, '0');
  final m = dt.month.toString().padLeft(2, '0');
  final d = dt.day.toString().padLeft(2, '0');
  final h = dt.hour.toString().padLeft(2, '0');
  final min = dt.minute.toString().padLeft(2, '0');
  return '$y-$m-$d $h:$min';
}
