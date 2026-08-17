import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

class LicensesScreen extends StatefulWidget {
  const LicensesScreen({super.key});

  @override
  State<LicensesScreen> createState() => _LicensesScreenState();
}

class _LicensesScreenState extends State<LicensesScreen> {
  String _notices = 'Loading...';
  String _samLicense = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final notices =
        await rootBundle.loadString('assets/licenses/THIRD_PARTY_NOTICES.md');
    final sam = await rootBundle.loadString('assets/licenses/SAM-LICENSE.txt');
    if (!mounted) {
      return;
    }
    setState(() {
      _notices = notices;
      _samLicense = sam;
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Licenses & notices'),
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Text(
            'Third-party software and models',
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          Text(
            'AUTOLABEL uses CLIP for image retrieval, SAM 2.1, and optionally SAM 3.1. '
            'By using segmentation features you agree to the applicable model licenses below.',
            style: Theme.of(context).textTheme.bodyMedium,
          ),
          const SizedBox(height: 20),
          SelectableText(_notices,
              style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 24),
          Text('SAM License (full text)',
              style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          SelectableText(_samLicense,
              style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
