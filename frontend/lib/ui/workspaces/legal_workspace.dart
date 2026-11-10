import 'package:autolabel/ui/screens/licenses_screen.dart';
import 'package:autolabel/ui/screens/terms_screen.dart';
import 'package:flutter/material.dart';

class LegalWorkspace extends StatelessWidget {
  const LegalWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('Legal', style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 8),
        Text(
          'Terms of use and licenses for the models this app uses.',
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        const SizedBox(height: 24),
        Card(
          child: ListTile(
            leading: const Icon(Icons.description_outlined),
            title: const Text('Terms of use'),
            subtitle: const Text('The terms you accepted to use this app'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const TermsScreen()),
              );
            },
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Third-party models',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        Text(
          'SAM 2.1, SAM 3.1, and CLIP each have their own license.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: 12),
        Card(
          child: ListTile(
            leading: const Icon(Icons.gavel_outlined),
            title: const Text('Licenses & third-party notices'),
            subtitle: const Text(
              'SAM 2.1 (Apache 2.0), SAM 3.1 (SAM License), CLIP',
            ),
            trailing: const Icon(Icons.chevron_right),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const LicensesScreen()),
              );
            },
          ),
        ),
      ],
    );
  }
}
