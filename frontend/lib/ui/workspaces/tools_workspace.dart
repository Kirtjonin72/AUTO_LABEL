import 'package:autolabel/core/constants.dart';
import 'package:autolabel/services/app_update_service.dart';
import 'package:flutter/material.dart';

class ToolsWorkspace extends StatefulWidget {
  const ToolsWorkspace({super.key});

  @override
  State<ToolsWorkspace> createState() => _ToolsWorkspaceState();
}

class _ToolsWorkspaceState extends State<ToolsWorkspace> {
  final _updates = AppUpdateService();
  bool _checking = false;
  bool _downloading = false;
  double? _progress;
  String? _message;
  AppUpdate? _available;

  Future<void> _check() async {
    setState(() {
      _checking = true;
      _message = null;
      _available = null;
    });
    try {
      final update = await _updates.check();
      if (!mounted) {
        return;
      }
      setState(() {
        _available = update;
        _message = update == null
            ? 'AUTOLABEL ${AppConstants.appVersion} is up to date.'
            : 'Version ${update.version} is available. The AI engine, models, and projects stay on this computer.';
      });
    } catch (error) {
      if (!mounted) {
        return;
      }
      setState(() => _message = '$error');
    } finally {
      if (mounted) {
        setState(() => _checking = false);
      }
    }
  }

  Future<void> _install() async {
    final update = _available;
    if (update == null || _downloading) {
      return;
    }
    setState(() {
      _downloading = true;
      _progress = 0;
    });
    try {
      await _updates.downloadAndInstall(
        update,
        onProgress: (value) {
          if (mounted) {
            setState(() => _progress = value);
          }
        },
      );
    } catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _downloading = false;
        _message = '$error';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('Tools', style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 20),
        Text('Updates', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        Text(
          'Installed version ${AppConstants.appVersion}. An update replaces the program only.',
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        const SizedBox(height: 16),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: _checking || _downloading ? null : _check,
            child: Text(_checking ? 'Checking…' : 'Check for updates'),
          ),
        ),
        if (_message != null) ...[
          const SizedBox(height: 16),
          Text(_message!),
        ],
        if (_available != null) ...[
          const SizedBox(height: 16),
          Align(
            alignment: Alignment.centerLeft,
            child: FilledButton(
              onPressed: _downloading ? null : _install,
              child: Text(_downloading ? 'Downloading…' : 'Download and install'),
            ),
          ),
        ],
        if (_progress != null) ...[
          const SizedBox(height: 12),
          LinearProgressIndicator(value: _progress),
        ],
      ],
    );
  }
}
