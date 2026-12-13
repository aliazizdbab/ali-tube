class UserQuota {
  final int videoLimit;
  final int mbLimit;
  final int maxFileMb;
  final int maxDurationMin;
  final int maxResolution;
  final int usedVideos24h;
  final int usedBytes24h;
  final bool isCustom;

  const UserQuota({
    required this.videoLimit,
    required this.mbLimit,
    required this.maxFileMb,
    required this.maxDurationMin,
    required this.maxResolution,
    required this.usedVideos24h,
    required this.usedBytes24h,
    required this.isCustom,
  });

  double get usedMb24h => usedBytes24h / (1024 * 1024);

  factory UserQuota.fromJson(Map<String, dynamic> json) {
    return UserQuota(
      videoLimit: (json['video_limit'] as num?)?.toInt() ?? 0,
      mbLimit: (json['mb_limit'] as num?)?.toInt() ?? 0,
      maxFileMb: (json['max_file_mb'] as num?)?.toInt() ?? 0,
      maxDurationMin: (json['max_duration_min'] as num?)?.toInt() ?? 0,
      maxResolution: (json['max_resolution'] as num?)?.toInt() ?? 0,
      usedVideos24h: (json['used_videos_24h'] as num?)?.toInt() ?? 0,
      usedBytes24h: (json['used_bytes_24h'] as num?)?.toInt() ?? 0,
      isCustom: json['is_custom'] == true,
    );
  }
}

class TunnelInfo {
  final bool running;
  final String url;
  final String mode;
  final String error;
  final bool binaryFound;

  const TunnelInfo({
    required this.running,
    required this.url,
    required this.mode,
    required this.error,
    required this.binaryFound,
  });

  factory TunnelInfo.fromJson(Map<String, dynamic> json) {
    return TunnelInfo(
      running: json['running'] == true,
      url: (json['url'] as String?) ?? '',
      mode: (json['mode'] as String?) ?? 'quick',
      error: (json['error'] as String?) ?? '',
      binaryFound: json['binary_found'] == true,
    );
  }
}

class RuntimeSettingsModel {
  final bool botPaused;
  final bool approvalRequired;
  final Map<String, bool> enabledPlatforms;
  final int defaultDailyVideoLimit;
  final int defaultDailyMbLimit;
  final int defaultMaxFileMb;
  final int defaultMaxDurationMin;
  final int defaultMaxResolution;
  final List<String> blockedKeywords;
  final bool cacheEnabled;
  final int maxConcurrentDownloads;
  final int rateLimitCount;
  final int rateLimitWindowSeconds;
  final String welcomeMessageAr;
  final String welcomeMessageEn;
  final String maintenanceMessageAr;
  final String maintenanceMessageEn;
  final bool notifyNewUser;
  final bool notifyApprovalRequest;
  final int notifyLargeFileMb;
  final bool tunnelAutoStart;
  final String tunnelToken;

  const RuntimeSettingsModel({
    required this.botPaused,
    required this.approvalRequired,
    required this.enabledPlatforms,
    required this.defaultDailyVideoLimit,
    required this.defaultDailyMbLimit,
    required this.defaultMaxFileMb,
    required this.defaultMaxDurationMin,
    required this.defaultMaxResolution,
    required this.blockedKeywords,
    required this.cacheEnabled,
    required this.maxConcurrentDownloads,
    required this.rateLimitCount,
    required this.rateLimitWindowSeconds,
    required this.welcomeMessageAr,
    required this.welcomeMessageEn,
    required this.maintenanceMessageAr,
    required this.maintenanceMessageEn,
    required this.notifyNewUser,
    required this.notifyApprovalRequest,
    required this.notifyLargeFileMb,
    required this.tunnelAutoStart,
    required this.tunnelToken,
  });

  factory RuntimeSettingsModel.fromJson(Map<String, dynamic> json) {
    final rawPlats =
        (json['enabled_platforms'] as Map<String, dynamic>?) ?? const {};
    final plats = <String, bool>{
      'youtube': rawPlats['youtube'] != false,
      'instagram': rawPlats['instagram'] != false,
      'threads': rawPlats['threads'] != false,
      'tiktok': rawPlats['tiktok'] != false,
      'snapchat': rawPlats['snapchat'] != false,
    };
    final kws = ((json['blocked_keywords'] as List<dynamic>?) ?? const [])
        .map((e) => e.toString())
        .toList();
    return RuntimeSettingsModel(
      botPaused: json['bot_paused'] == true,
      approvalRequired: json['approval_required'] == true,
      enabledPlatforms: plats,
      defaultDailyVideoLimit:
          (json['default_daily_video_limit'] as num?)?.toInt() ?? 0,
      defaultDailyMbLimit:
          (json['default_daily_mb_limit'] as num?)?.toInt() ?? 0,
      defaultMaxFileMb: (json['default_max_file_mb'] as num?)?.toInt() ?? 0,
      defaultMaxDurationMin:
          (json['default_max_duration_min'] as num?)?.toInt() ?? 0,
      defaultMaxResolution:
          (json['default_max_resolution'] as num?)?.toInt() ?? 0,
      blockedKeywords: kws,
      cacheEnabled: json['cache_enabled'] != false,
      maxConcurrentDownloads:
          (json['max_concurrent_downloads'] as num?)?.toInt() ?? 3,
      rateLimitCount: (json['rate_limit_count'] as num?)?.toInt() ?? 5,
      rateLimitWindowSeconds:
          (json['rate_limit_window_seconds'] as num?)?.toInt() ?? 60,
      welcomeMessageAr: (json['welcome_message_ar'] as String?) ?? '',
      welcomeMessageEn: (json['welcome_message_en'] as String?) ?? '',
      maintenanceMessageAr: (json['maintenance_message_ar'] as String?) ?? '',
      maintenanceMessageEn: (json['maintenance_message_en'] as String?) ?? '',
      notifyNewUser: json['notify_new_user'] != false,
      notifyApprovalRequest: json['notify_approval_request'] != false,
      notifyLargeFileMb: (json['notify_large_file_mb'] as num?)?.toInt() ?? 100,
      tunnelAutoStart: json['tunnel_auto_start'] == true,
      tunnelToken: (json['tunnel_token'] as String?) ?? '',
    );
  }
}

class BotStats {
  final String botName;
  final String botUsername;
  final String mode;
  final int maxFileSizeMb;
  final bool paused;
  final bool approvalRequired;
  final int totalUsers;
  final int users24h;
  final int pendingUsers;
  final int bannedUsers;
  final int totalDownloads;
  final int downloads24h;
  final int failedDownloads;
  final int cacheEntries;
  final int cacheHits;
  final int cacheSavedBytes;
  final int activeJobs;
  final int maxConcurrentDownloads;
  final Map<String, int> byPlatform;
  final RuntimeSettingsModel runtimeSettings;
  final TunnelInfo tunnel;

  const BotStats({
    required this.botName,
    required this.botUsername,
    required this.mode,
    required this.maxFileSizeMb,
    required this.paused,
    required this.approvalRequired,
    required this.totalUsers,
    required this.users24h,
    required this.pendingUsers,
    required this.bannedUsers,
    required this.totalDownloads,
    required this.downloads24h,
    required this.failedDownloads,
    required this.cacheEntries,
    required this.cacheHits,
    required this.cacheSavedBytes,
    required this.activeJobs,
    required this.maxConcurrentDownloads,
    required this.byPlatform,
    required this.runtimeSettings,
    required this.tunnel,
  });

  factory BotStats.fromJson(Map<String, dynamic> json) {
    final rawPlatforms = (json['by_platform'] as Map<String, dynamic>?) ?? {};
    final byPlatform = rawPlatforms.map(
      (k, v) => MapEntry(k, (v as num).toInt()),
    );
    return BotStats(
      botName: (json['bot_name'] as String?) ?? 'Ali Tube',
      botUsername: (json['bot_username'] as String?) ?? '',
      mode: (json['mode'] as String?) ?? 'BotAPI',
      maxFileSizeMb: (json['max_file_size_mb'] as num?)?.toInt() ?? 49,
      paused: json['paused'] == true,
      approvalRequired: json['approval_required'] == true,
      totalUsers: (json['total_users'] as num?)?.toInt() ?? 0,
      users24h: (json['users_24h'] as num?)?.toInt() ?? 0,
      pendingUsers: (json['pending_users'] as num?)?.toInt() ?? 0,
      bannedUsers: (json['banned_users'] as num?)?.toInt() ?? 0,
      totalDownloads: (json['total_downloads'] as num?)?.toInt() ?? 0,
      downloads24h: (json['downloads_24h'] as num?)?.toInt() ?? 0,
      failedDownloads: (json['failed_downloads'] as num?)?.toInt() ?? 0,
      cacheEntries: (json['cache_entries'] as num?)?.toInt() ?? 0,
      cacheHits: (json['cache_hits'] as num?)?.toInt() ?? 0,
      cacheSavedBytes: (json['cache_saved_bytes'] as num?)?.toInt() ?? 0,
      activeJobs: (json['active_jobs'] as num?)?.toInt() ?? 0,
      maxConcurrentDownloads:
          (json['max_concurrent_downloads'] as num?)?.toInt() ?? 3,
      byPlatform: byPlatform,
      runtimeSettings: RuntimeSettingsModel.fromJson(
        (json['runtime_settings'] as Map<String, dynamic>?) ?? const {},
      ),
      tunnel: TunnelInfo.fromJson(
        (json['tunnel'] as Map<String, dynamic>?) ?? const {},
      ),
    );
  }
}

class UserItem {
  final int userId;
  final String username;
  final String firstName;
  final String language;
  final bool isOwner;
  final bool isAdmin;
  final bool isBanned;
  final String banReason;
  final String approvalStatus;
  final int successCount;
  final int failedCount;
  final int totalBytes;
  final UserQuota quota;

  const UserItem({
    required this.userId,
    required this.username,
    required this.firstName,
    required this.language,
    required this.isOwner,
    required this.isAdmin,
    required this.isBanned,
    required this.banReason,
    required this.approvalStatus,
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
      isOwner: json['is_owner'] == true,
      isAdmin: json['is_admin'] == true,
      isBanned: json['is_banned'] == true,
      banReason: (json['ban_reason'] as String?) ?? '',
      approvalStatus: (json['approval_status'] as String?) ?? 'approved',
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
  final String channel;
  final String url;
  final String mediaType;
  final String quality;
  final int fileSizeBytes;
  final String status;
  final bool fromCache;
  final double createdAt;

  const HistoryItem({
    required this.id,
    required this.userId,
    required this.firstName,
    required this.username,
    required this.platform,
    required this.title,
    required this.channel,
    required this.url,
    required this.mediaType,
    required this.quality,
    required this.fileSizeBytes,
    required this.status,
    required this.fromCache,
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
      channel: (json['channel'] as String?) ?? '',
      url: (json['url'] as String?) ?? '',
      mediaType: (json['media_type'] as String?) ?? 'video',
      quality: (json['quality'] as String?) ?? '',
      fileSizeBytes: (json['file_size_bytes'] as num?)?.toInt() ?? 0,
      status: (json['status'] as String?) ?? 'success',
      fromCache: json['from_cache'] == true,
      createdAt: (json['created_at'] as num?)?.toDouble() ?? 0,
    );
  }
}

class LiveJobItem {
  final String jobId;
  final int userId;
  final String userName;
  final String platform;
  final String url;
  final String title;
  final String stage;
  final int progressPct;

  const LiveJobItem({
    required this.jobId,
    required this.userId,
    required this.userName,
    required this.platform,
    required this.url,
    required this.title,
    required this.stage,
    required this.progressPct,
  });

  factory LiveJobItem.fromJson(Map<String, dynamic> json) {
    return LiveJobItem(
      jobId: (json['job_id'] as String?) ?? '',
      userId: (json['user_id'] as num?)?.toInt() ?? 0,
      userName: (json['user_name'] as String?) ?? '',
      platform: (json['platform'] as String?) ?? '',
      url: (json['url'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      stage: (json['stage'] as String?) ?? 'downloading',
      progressPct: (json['progress_pct'] as num?)?.toInt() ?? 0,
    );
  }
}

class CookieStatusItem {
  final String platform;
  final bool exists;
  final int sizeBytes;

  const CookieStatusItem({
    required this.platform,
    required this.exists,
    required this.sizeBytes,
  });

  factory CookieStatusItem.fromJson(Map<String, dynamic> json) {
    return CookieStatusItem(
      platform: (json['platform'] as String?) ?? '',
      exists: json['exists'] == true,
      sizeBytes: (json['size_bytes'] as num?)?.toInt() ?? 0,
    );
  }
}

class ExtraAdminItem {
  final int userId;
  final String firstName;
  final String username;
  final String note;

  const ExtraAdminItem({
    required this.userId,
    required this.firstName,
    required this.username,
    required this.note,
  });

  factory ExtraAdminItem.fromJson(Map<String, dynamic> json) {
    return ExtraAdminItem(
      userId: (json['user_id'] as num).toInt(),
      firstName: (json['first_name'] as String?) ?? '',
      username: (json['username'] as String?) ?? '',
      note: (json['note'] as String?) ?? '',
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
