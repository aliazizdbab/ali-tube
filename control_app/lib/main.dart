import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_client.dart';
import 'screens/connect_screen.dart';
import 'screens/home_screen.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AliTubeControlApp());
}

class AliTubeControlApp extends StatelessWidget {
  const AliTubeControlApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Ali Tube Control',
      debugShowCheckedModeBanner: false,
      themeMode: ThemeMode.dark,
      darkTheme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: const Color(0xFF4F46E5),
      ),
      builder: (context, child) {
        return Directionality(
          textDirection: TextDirection.rtl,
          child: child ?? const SizedBox.shrink(),
        );
      },
      home: const _AppGate(),
    );
  }
}

class _AppGate extends StatefulWidget {
  const _AppGate();

  @override
  State<_AppGate> createState() => _AppGateState();
}

class _AppGateState extends State<_AppGate> {
  static const _prefUrl = 'server_url';
  static const _prefKey = 'api_key';

  bool _booting = true;
  String _url = '';
  String _key = '';
  bool _connected = false;

  @override
  void initState() {
    super.initState();
    _initConnection();
  }

  Future<void> _initConnection() async {
    final prefs = await SharedPreferences.getInstance();
    String savedUrl = prefs.getString(_prefUrl) ?? '';
    String savedKey = prefs.getString(_prefKey) ?? '';

    // Allow Windows Desktop App / Web Panel auto-login via ?key=...
    if (kIsWeb) {
      final qpKey = Uri.base.queryParameters['key'];
      if (qpKey != null && qpKey.isNotEmpty) {
        savedKey = qpKey;
        if (Uri.base.scheme.startsWith('http')) {
          savedUrl = Uri.base.origin;
        }
      }
    }

    bool ok = false;
    if (savedUrl.isNotEmpty && savedKey.isNotEmpty) {
      try {
        await AliTubeApiClient(baseUrl: savedUrl, apiKey: savedKey).ping();
        ok = true;
      } catch (_) {
        ok = false;
      }
    }

    if (!mounted) return;
    setState(() {
      _url = savedUrl;
      _key = savedKey;
      _connected = ok;
      _booting = false;
    });
  }

  Future<void> _onConnected(String url, String key) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefUrl, url);
    await prefs.setString(_prefKey, key);
    if (!mounted) return;
    setState(() {
      _url = url;
      _key = key;
      _connected = true;
    });
  }

  Future<void> _onDisconnect() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_prefKey);
    if (!mounted) return;
    setState(() {
      _connected = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_booting) {
      return const Scaffold(
        body: Center(child: CircularProgressIndicator()),
      );
    }

    if (!_connected) {
      return ConnectScreen(
        initialUrl: _url,
        initialKey: _key,
        onConnected: _onConnected,
      );
    }

    return HomeScreen(
      client: AliTubeApiClient(baseUrl: _url, apiKey: _key),
      onDisconnect: _onDisconnect,
    );
  }
}
