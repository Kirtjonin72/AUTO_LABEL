import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/model_manager_list.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class ModelsWorkspace extends StatefulWidget {
  const ModelsWorkspace({super.key});

  @override
  State<ModelsWorkspace> createState() => _ModelsWorkspaceState();
}

class _ModelsWorkspaceState extends State<ModelsWorkspace>
    with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) {
        return;
      }
      context.read<AppStateProvider>().refreshModelStatus();
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) {
      context.read<AppStateProvider>().refreshModelStatus();
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    return Align(
      alignment: Alignment.topCenter,
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 28, 24, 32),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 760),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Models',
                style: Theme.of(context).textTheme.headlineSmall,
              ),
              if (state.isRunningAgent) ...[
                const SizedBox(height: 12),
                Text(
                  'You can\'t install or remove models while labeling or downloading.',
                  style: EditorTheme.uiText(
                    color: EditorTheme.danger,
                    fontSize: 12,
                  ),
                ),
              ],
              const SizedBox(height: 28),
              ModelManagerList(enabled: state.canManageModels),
            ],
          ),
        ),
      ),
    );
  }
}
