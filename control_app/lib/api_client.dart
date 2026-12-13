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

  Future<({List<UserItem> items, int total})> getUsers({
    int page = 1,
    int limit = 30,
    String search = '',
  }) async {
    final query = <String, String>{
      'page': '$page',
      'limit': '$limit',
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

  Future<Map<String, dynamic>> getUserDetail(int userId) async {
    final res = await http
        .get(_uri('/api/users/$userId'), headers: _headers)
        .timeout(const Duration(seconds: 12));
    return _decode(res);
  }

  Future<UserQuota> updateUserQuota({
    required int userId,
    int? videoLimit,
    int? mbLimit,
    bool reset = false,
  }) async {
    final res = await http
        .put(
          _uri('/api/users/$userId/quota'),
          headers: _headers,
          body: jsonEncode({
            'video_limit': videoLimit,
            'mb_limit': mbLimit,
            'reset': reset,
          }),
        )
        .timeout(const Duration(seconds: 12));
    final data = _decode(res);
    return UserQuota.fromJson(
      (data['quota'] as Map<String, dynamic>?) ?? const {},
    );
  }

  Future<void> updateDefaultQuota({
    required int videoLimit,
    required int mbLimit,
  }) async {
    final res = await http
        .put(
          _uri('/api/settings/quota'),
          headers: _headers,
          body: jsonEncode({'video_limit': videoLimit, 'mb_limit': mbLimit}),
        )
        .timeout(const Duration(seconds: 12));
    _decode(res);
  }

  Future<({List<HistoryItem> items, int total})> getHistory({
    int? userId,
    int page = 1,
    int limit = 25,
  }) async {
    final query = <String, String>{
      'page': '$page',
      'limit': '$limit',
      if (userId != null) 'user_id': '$userId',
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
