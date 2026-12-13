import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

class ApiException implements Exception {
  final String message;
  final int? statusCode;

  ApiException(this.message, [this.statusCode]);

  @override
  String toString() => message;
}

class AliTubeApiClient {
  final String baseUrl;
  final String apiKey;

  AliTubeApiClient({required String baseUrl, required this.apiKey})
      : baseUrl = baseUrl.endsWith('/')
            ? baseUrl.substring(0, baseUrl.length - 1)
            : baseUrl;

  Map<String, String> get _headers => {
        'X-API-Key': apiKey,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      };

  Uri _uri(String path, [Map<String, String>? query]) {
    final parsed = Uri.parse('$baseUrl$path');
    return query == null ? parsed : parsed.replace(queryParameters: query);
  }

  Map<String, dynamic> _decode(http.Response res) {
    final bodyText = utf8.decode(res.bodyBytes);
    if (res.statusCode == 401) {
      throw ApiException('مفتاح الأمان (API Key) غير صحيح', 401);
    }
    if (res.statusCode < 200 || res.statusCode >= 300) {
      String detail = 'خطأ من السيرفر (${res.statusCode})';
      try {
        final decoded = jsonDecode(bodyText);
        if (decoded is Map && decoded['detail'] != null) {
          detail = decoded['detail'].toString();
        }
      } catch (_) {}
      throw ApiException(detail, res.statusCode);
    }
    return jsonDecode(bodyText) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> ping() async {
    final res = await http
        .get(_uri('/api/ping'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    return _decode(res);
  }

  Future<BotStats> getStats() async {
    final res = await http
        .get(_uri('/api/stats'), headers: _headers)
        .timeout(const Duration(seconds: 12));
    return BotStats.fromJson(_decode(res));
  }

  Future<bool> setPaused(bool paused) async {
    final path = paused ? '/api/bot/pause' : '/api/bot/resume';
    final res = await http
        .post(_uri(path), headers: _headers)
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    return data['paused'] == true;
  }

  Future<RuntimeSettingsModel> updateSettings(
    Map<String, dynamic> updates,
  ) async {
    final res = await http
        .put(
          _uri('/api/settings'),
          headers: _headers,
          body: jsonEncode(updates),
        )
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    return RuntimeSettingsModel.fromJson(
      (data['settings'] as Map<String, dynamic>?) ?? const {},
    );
  }

  Future<({List<UserItem> items, int total})> getUsers({
    int page = 1,
    int limit = 25,
    String search = '',
    String filterBy = 'all',
    String sortBy = 'downloads',
  }) async {
    final query = <String, String>{
      'page': '$page',
      'limit': '$limit',
      'filter_by': filterBy,
      'sort_by': sortBy,
      if (search.trim().isNotEmpty) 'search': search.trim(),
    };
    final res = await http
        .get(_uri('/api/users', query), headers: _headers)
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    final raw = (data['items'] as List<dynamic>?) ?? const [];
    return (
      items: raw
          .map((e) => UserItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      total: (data['total'] as num?)?.toInt() ?? 0,
    );
  }

  Future<UserQuota> updateUserQuota({
    required int userId,
    int? videoLimit,
    int? mbLimit,
    int? maxFileMb,
    int? maxDurationMin,
    int? maxResolution,
    bool reset = false,
  }) async {
    final res = await http
        .put(
          _uri('/api/users/$userId/quota'),
          headers: _headers,
          body: jsonEncode({
            'video_limit': videoLimit,
            'mb_limit': mbLimit,
            'max_file_mb': maxFileMb,
            'max_duration_min': maxDurationMin,
            'max_resolution': maxResolution,
            'reset': reset,
          }),
        )
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    return UserQuota.fromJson(
      (data['quota'] as Map<String, dynamic>?) ?? const {},
    );
  }

  Future<void> setUserBan({
    required int userId,
    required bool banned,
    String reason = '',
  }) async {
    final res = await http
        .post(
          _uri('/api/users/$userId/ban'),
          headers: _headers,
          body: jsonEncode({'banned': banned, 'reason': reason}),
        )
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<void> setUserApproval({
    required int userId,
    required String status,
  }) async {
    final res = await http
        .post(
          _uri('/api/users/$userId/approval'),
          headers: _headers,
          body: jsonEncode({'status': status}),
        )
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<void> sendDirectMessage({
    required int userId,
    required String text,
  }) async {
    final res = await http
        .post(
          _uri('/api/users/$userId/message'),
          headers: _headers,
          body: jsonEncode({'text': text}),
        )
        .timeout(const Duration(seconds: 15));
    _decode(res);
  }

  Future<({List<int> owners, List<ExtraAdminItem> admins})> getAdmins() async {
    final res = await http
        .get(_uri('/api/admins'), headers: _headers)
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    final owners = ((data['owners'] as List<dynamic>?) ?? const [])
        .map((e) => (e as num).toInt())
        .toList();
    final admins = ((data['admins'] as List<dynamic>?) ?? const [])
        .map((e) => ExtraAdminItem.fromJson(e as Map<String, dynamic>))
        .toList();
    return (owners: owners, admins: admins);
  }

  Future<void> addAdmin({required int userId, String note = ''}) async {
    final res = await http
        .post(
          _uri('/api/admins'),
          headers: _headers,
          body: jsonEncode({'user_id': userId, 'note': note}),
        )
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<void> removeAdmin(int userId) async {
    final res = await http
        .delete(_uri('/api/admins/$userId'), headers: _headers)
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<({List<HistoryItem> items, int total})> getHistory({
    int? userId,
    String? platform,
    String? status,
    String search = '',
    String dateRange = 'all',
    String sortBy = 'date_desc',
    int page = 1,
    int limit = 20,
  }) async {
    final query = <String, String>{
      'page': '$page',
      'limit': '$limit',
      'date_range': dateRange,
      'sort_by': sortBy,
      if (userId != null) 'user_id': '$userId',
      if (platform != null && platform.isNotEmpty) 'platform': platform,
      if (status != null && status.isNotEmpty) 'status': status,
      if (search.trim().isNotEmpty) 'search': search.trim(),
    };
    final res = await http
        .get(_uri('/api/history', query), headers: _headers)
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    final raw = (data['items'] as List<dynamic>?) ?? const [];
    return (
      items: raw
          .map((e) => HistoryItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      total: (data['total'] as num?)?.toInt() ?? 0,
    );
  }

  Future<String> exportHistoryCsv({
    int? userId,
    String? platform,
    String? status,
    String search = '',
    String dateRange = 'all',
    String sortBy = 'date_desc',
  }) async {
    final query = <String, String>{
      'date_range': dateRange,
      'sort_by': sortBy,
      if (userId != null) 'user_id': '$userId',
      if (platform != null && platform.isNotEmpty) 'platform': platform,
      if (status != null && status.isNotEmpty) 'status': status,
      if (search.trim().isNotEmpty) 'search': search.trim(),
    };
    final res = await http
        .get(_uri('/api/export/history.csv', query), headers: _headers)
        .timeout(const Duration(seconds: 20));
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw ApiException('فشل تصدير CSV (${res.statusCode})', res.statusCode);
    }
    return utf8.decode(res.bodyBytes);
  }

  Future<String> exportUsersCsv() async {
    final res = await http
        .get(_uri('/api/export/users.csv'), headers: _headers)
        .timeout(const Duration(seconds: 20));
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw ApiException('فشل تصدير CSV (${res.statusCode})', res.statusCode);
    }
    return utf8.decode(res.bodyBytes);
  }

  Future<List<LiveJobItem>> getLiveJobs() async {
    final res = await http
        .get(_uri('/api/jobs'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    final data = _decode(res);
    final raw = (data['items'] as List<dynamic>?) ?? const [];
    return raw
        .map((e) => LiveJobItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<void> cancelJob(String jobId) async {
    final res = await http
        .post(_uri('/api/jobs/$jobId/cancel'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    _decode(res);
  }

  Future<int> clearCache() async {
    final res = await http
        .post(_uri('/api/cache/clear'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    final data = _decode(res);
    return (data['deleted'] as num?)?.toInt() ?? 0;
  }

  Future<List<CookieStatusItem>> getCookies() async {
    final res = await http
        .get(_uri('/api/cookies'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    final data = _decode(res);
    final raw = (data['items'] as List<dynamic>?) ?? const [];
    return raw
        .map((e) => CookieStatusItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<void> uploadCookie(String platform, String content) async {
    final res = await http
        .put(
          _uri('/api/cookies/$platform'),
          headers: _headers,
          body: jsonEncode({'content': content}),
        )
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<void> deleteCookie(String platform) async {
    final res = await http
        .delete(_uri('/api/cookies/$platform'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    _decode(res);
  }

  Future<TunnelInfo> startTunnel() async {
    final res = await http
        .post(_uri('/api/tunnel/start'), headers: _headers)
        .timeout(const Duration(seconds: 25));
    return TunnelInfo.fromJson(_decode(res));
  }

  Future<TunnelInfo> stopTunnel() async {
    final res = await http
        .post(_uri('/api/tunnel/stop'), headers: _headers)
        .timeout(const Duration(seconds: 12));
    return TunnelInfo.fromJson(_decode(res));
  }

  Future<({int sent, int failed, int total})> sendBroadcast(String text) async {
    final res = await http
        .post(
          _uri('/api/broadcast'),
          headers: _headers,
          body: jsonEncode({'text': text}),
        )
        .timeout(const Duration(minutes: 2));
    final data = _decode(res);
    return (
      sent: (data['sent'] as num?)?.toInt() ?? 0,
      failed: (data['failed'] as num?)?.toInt() ?? 0,
      total: (data['total'] as num?)?.toInt() ?? 0,
    );
  }
}
