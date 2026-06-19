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
          'Additional utilities will appear here in a future update.',
          style: Theme.of(context).textTheme.bodyMedium,
        ),
      ],
    );
  }
}
