import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../api_client.dart';

class ConnectScreen extends StatefulWidget {
  final String initialUrl;
  final String initialKey;
  final void Function(String url, String key) onConnected;

  const ConnectScreen({
    super.key,
    required this.initialUrl,
    required this.initialKey,
    required this.onConnected,
  });

  @override
  State<ConnectScreen> createState() => _ConnectScreenState();
}

class _ConnectScreenState extends State<ConnectScreen> {
  late final TextEditingController _urlController;
  late final TextEditingController _keyController;
  bool _loading = false;
  bool _obscureKey = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    final fallbackUrl = kIsWeb && Uri.base.scheme.startsWith('http')
        ? Uri.base.origin
        : 'http://192.168.1.25:8080';
    _urlController = TextEditingController(
      text: widget.initialUrl.isNotEmpty ? widget.initialUrl : fallbackUrl,
    );
    _keyController = TextEditingController(text: widget.initialKey);
  }

  @override
  void dispose() {
    _urlController.dispose();
    _keyController.dispose();
    super.dispose();
  }

  Future<void> _connect() async {
    final url = _urlController.text.trim();
    final key = _keyController.text.trim();
    if (url.isEmpty || key.isEmpty) {
      setState(() => _error = 'يرجى إدخال عنوان السيرفر ومفتاح الأمان.');
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final client = AliTubeApiClient(baseUrl: url, apiKey: key);
      await client.ping();
      widget.onConnected(url, key);
    } catch (e) {
      setState(() {
        _error = 'تعذّر الاتصال بالبوت:\n$e';
      });
    } finally {
      if (mounted) {
        setState(() => _loading = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440),
            child: Card(
              elevation: 4,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(20),
              ),
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    CircleAvatar(
                      radius: 32,
                      backgroundColor: scheme.primaryContainer,
                      child: Icon(
                        Icons.smart_display_rounded,
                        size: 36,
                        color: scheme.onPrimaryContainer,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      'Ali Tube Control',
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                            fontWeight: FontWeight.bold,
                          ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'لوحة التحكم الكاملة ببوت تيليجرام',
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                            color: scheme.onSurfaceVariant,
                          ),
                    ),
                    const SizedBox(height: 24),
                    TextField(
                      controller: _urlController,
                      textDirection: TextDirection.ltr,
                      decoration: const InputDecoration(
                        labelText: 'عنوان سيرفر البوت (URL)',
                        hintText: 'http://192.168.1.25:8080',
                        prefixIcon: Icon(Icons.link_rounded),
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 16),
                    TextField(
                      controller: _keyController,
                      textDirection: TextDirection.ltr,
                      obscureText: _obscureKey,
                      decoration: InputDecoration(
                        labelText: 'مفتاح الأمان (ADMIN_API_KEY)',
                        prefixIcon: const Icon(Icons.vpn_key_rounded),
                        border: const OutlineInputBorder(),
                        suffixIcon: IconButton(
                          icon: Icon(
                            _obscureKey
                                ? Icons.visibility_rounded
                                : Icons.visibility_off_rounded,
                          ),
                          onPressed: () =>
                              setState(() => _obscureKey = !_obscureKey),
                        ),
                      ),
                      onSubmitted: (_) => _connect(),
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: 14),
                      Container(
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: scheme.errorContainer,
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(
                          _error!,
                          style: TextStyle(color: scheme.onErrorContainer),
                        ),
                      ),
                    ],
                    const SizedBox(height: 20),
                    FilledButton.icon(
                      onPressed: _loading ? null : _connect,
                      style: FilledButton.styleFrom(
                        padding: const EdgeInsets.symmetric(vertical: 14),
                      ),
                      icon: _loading
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.login_rounded),
                      label: Text(_loading ? 'جاري الاتصال...' : 'اتصال بالبوت'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
