import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/core/terms_acceptance.dart';
import 'package:autolabel/ui/screens/licenses_screen.dart';
import 'package:flutter/material.dart';

/// First-run terms. [onAccepted] is set only for that gate.
/// Without it, the same text opens from Legal with a back button.
class TermsScreen extends StatefulWidget {
  const TermsScreen({super.key, this.onAccepted});

  final VoidCallback? onAccepted;

  @override
  State<TermsScreen> createState() => _TermsScreenState();
}

class _TermsScreenState extends State<TermsScreen> {
  bool _agreed = false;
  bool _saving = false;
  String? _error;

  bool get _gate => widget.onAccepted != null;

  Future<void> _accept() async {
    if (!_agreed || _saving) {
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await TermsAcceptance.accept();
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _saving = false;
        _error = 'Could not save your acceptance. Try again.';
      });
      return;
    }
    if (!mounted) {
      return;
    }
    widget.onAccepted?.call();
  }

  void _openLicenses() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const LicensesScreen()),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: _gate
          ? null
          : AppBar(
              title: const Text('Terms of use'),
            ),
      body: Align(
        alignment: Alignment.topCenter,
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(24, 36, 24, 32),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: EditorTheme.panelBg,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: EditorTheme.border),
              ),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(28, 28, 28, 24),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Terms of use', style: theme.textTheme.headlineSmall),
                    const SizedBox(height: 8),
                    Text(
                      'Read these before you use AUTOLABEL.',
                      style: EditorTheme.uiText(
                        color: EditorTheme.muted,
                        fontSize: 15,
                      ),
                    ),
                    const SizedBox(height: 24),
                    const _Term(
                      title: 'What this app does',
                      body:
                          'AUTOLABEL runs on this computer. It downloads the models you choose and uses them to label your images.',
                    ),
                    const _Term(
                      title: 'Model licenses',
                      body:
                          'SAM 2.1, SAM 3.1, Florence-2, and CLIP each have their own license. Using a model means you accept that license.',
                    ),
                    const _Term(
                      title: 'Photos from the web',
                      body:
                          'Photos found on the web keep their original copyright. Check the license before you publish them or use them commercially.',
                    ),
                    const _Term(
                      title: 'Your datasets',
                      body:
                          'You choose what to label and what you do with the results.',
                    ),
                    TextButton.icon(
                      onPressed: _openLicenses,
                      icon: const Icon(Icons.article_outlined, size: 18),
                      label: const Text('Read model licenses'),
                    ),
                    if (_gate) ...[
                      const SizedBox(height: 8),
                      InkWell(
                        onTap: _saving
                            ? null
                            : () => setState(() => _agreed = !_agreed),
                        borderRadius: BorderRadius.circular(8),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Checkbox(
                                value: _agreed,
                                onChanged: _saving
                                    ? null
                                    : (value) => setState(
                                          () => _agreed = value ?? false,
                                        ),
                              ),
                              const SizedBox(width: 4),
                              Expanded(
                                child: Padding(
                                  padding: const EdgeInsets.only(top: 10),
                                  child: Text(
                                    'I have read these terms and I accept them.',
                                    style: EditorTheme.uiText(fontSize: 15),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      if (_error != null) ...[
                        const SizedBox(height: 8),
                        Text(
                          _error!,
                          style: EditorTheme.uiText(
                            color: EditorTheme.danger,
                            fontSize: 14,
                          ),
                        ),
                      ],
                      const SizedBox(height: 16),
                      Row(
                        children: [
                          TextButton(
                            onPressed: _saving ? null : () => exit(0),
                            child: const Text('Quit'),
                          ),
                          const Spacer(),
                          FilledButton(
                            onPressed: _agreed && !_saving ? _accept : null,
                            child: Text(_saving ? 'Saving...' : 'Accept'),
                          ),
                        ],
                      ),
                    ],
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

class _Term extends StatelessWidget {
  const _Term({required this.title, required this.body});

  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 6),
          Text(
            body,
            style: EditorTheme.uiText(fontSize: 15).copyWith(height: 1.45),
          ),
        ],
      ),
    );
  }
}
