import 'package:autolabel/ui/screens/licenses_screen.dart';
import 'package:flutter/material.dart';

class ToolsWorkspace extends StatelessWidget {
  const ToolsWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('Tools', style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 8),
        Text(
          'Utilities, legal notices, and model attribution.',
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        const SizedBox(height: 24),
        Text(
          'Legal & notices',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        Text(
          'SAM 2.1, SAM 3.1, and CLIP are third-party models with their own license terms.',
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
        const SizedBox(height: 28),
        Text(
          'Utilities',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 12),
        const _ToolCard(
          icon: Icons.swap_horiz,
          title: 'COCO ↔ YOLO converter',
          description: 'Convert between COCO JSON and YOLO label folders.',
          status: 'Coming soon',
        ),
        const SizedBox(height: 12),
        const _ToolCard(
          icon: Icons.photo_library,
          title: 'Dataset merge / split',
          description: 'Merge folders or split train/val sets.',
          status: 'Coming soon',
        ),
        const SizedBox(height: 12),
        const _ToolCard(
          icon: Icons.crop,
          title: 'Batch resize & rename',
          description: 'Normalize image names and dimensions.',
          status: 'Coming soon',
        ),
      ],
    );
  }
}

class _ToolCard extends StatelessWidget {
  const _ToolCard({
    required this.icon,
    required this.title,
    required this.description,
    required this.status,
  });

  final IconData icon;
  final String title;
  final String description;
  final String status;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: ListTile(
        leading: Icon(icon),
        title: Text(title),
        subtitle: Text(description),
        trailing: Chip(label: Text(status)),
      ),
    );
  }
}
