import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/ui/widgets/controls_reference.dart';
import 'package:flutter/material.dart';

class ControlsWorkspace extends StatelessWidget {
  const ControlsWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.topCenter,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 28, 24, 32),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Controls',
                style: Theme.of(context).textTheme.headlineSmall,
              ),
              const SizedBox(height: 6),
              Text(
                'Keyboard shortcuts and canvas controls for the Editor.',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: EditorTheme.muted,
                    ),
              ),
              const SizedBox(height: 28),
              const ControlsReference.full(),
            ],
          ),
        ),
      ),
    );
  }
}
