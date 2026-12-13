import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

const String appVersion = '1.0.0';
const String githubRepo = 'aliazizdbab/ali-tube';

class ReleaseUpdateInfo {
  final String latestVersion;
  final String tagName;
  final String releaseNotes;
  final String releasePageUrl;
  final String? downloadUrl;
  final bool hasUpdate;

  const ReleaseUpdateInfo({
    required this.latestVersion,
    required this.tagName,
    required this.releaseNotes,
    required this.releasePageUrl,
    required this.downloadUrl,
    required this.hasUpdate,
  });

  String get bestOpenUrl => downloadUrl ?? releasePageUrl;
}

List<int> _parseSemver(String raw) {
  final cleaned = raw.trim().replaceFirst(RegExp(r'^[vV]'), '').split('+').first.split('-').first;
  return cleaned
      .split('.')
      .map((part) => int.tryParse(part) ?? 0)
      .toList();
}

bool isNewerVersion(String latest, String current) {
  final a = _parseSemver(latest);
  final b = _parseSemver(current);
  final maxLen = a.length > b.length ? a.length : b.length;
  for (var i = 0; i < maxLen; i++) {
    final av = i < a.length ? a[i] : 0;
    final bv = i < b.length ? b[i] : 0;
    if (av != bv) return av > bv;
  }
  return false;
}

class GitHubUpdater {
  final String repo;
  final String currentVersion;

  const GitHubUpdater({
    this.repo = githubRepo,
    this.currentVersion = appVersion,
  });

  String get releasesUrl => 'https://github.com/$repo/releases';

  Future<ReleaseUpdateInfo> checkForUpdate() async {
    final uri = Uri.parse('https://api.github.com/repos/$repo/releases/latest');
    final res = await http.get(
      uri,
      headers: const {
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'AliTubeControl/$appVersion',
      },
    ).timeout(const Duration(seconds: 12));

    if (res.statusCode == 404) {
      return ReleaseUpdateInfo(
        latestVersion: currentVersion,
        tagName: 'v$currentVersion',
        releaseNotes: '',
        releasePageUrl: releasesUrl,
        downloadUrl: null,
        hasUpdate: false,
      );
    }

    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw Exception('GitHub API error (${res.statusCode})');
    }

    final data = jsonDecode(utf8.decode(res.bodyBytes)) as Map<String, dynamic>;
    final tagName = (data['tag_name'] as String?) ?? 'v$currentVersion';
    final latestClean = tagName.replaceFirst(RegExp(r'^[vV]'), '');
    final body = (data['body'] as String?) ?? '';
    final htmlUrl = (data['html_url'] as String?) ?? releasesUrl;
    final assets = (data['assets'] as List<dynamic>?) ?? const [];

    String? preferredDownload;
    for (final raw in assets) {
      if (raw is! Map<String, dynamic>) continue;
      final name = ((raw['name'] as String?) ?? '').toLowerCase();
      final dlUrl = raw['browser_download_url'] as String?;
      if (dlUrl == null || dlUrl.isEmpty) continue;

      if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
        if (name.endsWith('.apk')) {
          preferredDownload = dlUrl;
          break;
        }
      } else if (!kIsWeb && defaultTargetPlatform == TargetPlatform.windows) {
        if (name.contains('windows') &&
            (name.endsWith('.zip') || name.endsWith('.exe'))) {
          preferredDownload = dlUrl;
          break;
        }
      }
    }

    return ReleaseUpdateInfo(
      latestVersion: latestClean,
      tagName: tagName,
      releaseNotes: body.trim(),
      releasePageUrl: htmlUrl,
      downloadUrl: preferredDownload,
      hasUpdate: isNewerVersion(latestClean, currentVersion),
    );
  }
}
