// Main screen: navigation rail + active workspace.
//
// Each AppWorkspace tab renders a different workspace (Projects, Create, …).
import 'dart:io';

import 'package:autolabel/core/editor_theme.dart';
import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/services/app_update_service.dart';
import 'package:autolabel/ui/workspaces/controls_workspace.dart';
import 'package:autolabel/ui/workspaces/create_dataset_workspace.dart';
import 'package:autolabel/ui/workspaces/editor_workspace.dart';
import 'package:autolabel/ui/workspaces/legal_workspace.dart';
import 'package:autolabel/ui/workspaces/models_workspace.dart';
import 'package:autolabel/ui/workspaces/projects_workspace.dart';
import 'package:autolabel/ui/workspaces/tools_workspace.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<AppStateProvider>().bootstrap();
      _offerUpdate();
    });
  }

  Future<void> _offerUpdate() async {
    if (!Platform.isWindows) {
      return;
    }
    try {
      final update = await AppUpdateService().check();
      if (!mounted || update == null) {
        return;
      }
      final install = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text('Update ${update.version}'),
          content: const Text(
            'A newer AUTOLABEL is available. The AI engine, models, and projects stay on this computer.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Later'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Update'),
            ),
          ],
        ),
      );
      if (install == true && mounted) {
        await AppUpdateService().downloadAndInstall(update);
      }
    } catch (_) {
      // A failed check should not block the app.
    }
  }

  void _selectWorkspace(
      BuildContext context, AppStateProvider state, int index) {
    final workspace = AppWorkspace.values[index];
    if (workspace == AppWorkspace.editor && state.isEditorBlocked) {
      return;
    }
    context.read<AppStateProvider>().setWorkspace(workspace);
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    if (state.isEditorBlocked && state.workspace == AppWorkspace.editor) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!context.mounted) {
          return;
        }
        context.read<AppStateProvider>().setWorkspace(
              AppWorkspace.createDataset,
            );
      });
    }

    return Scaffold(
      body: state.initializing || !state.backendReady
          ? Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (state.initializing) const CircularProgressIndicator(),
                      if (state.statusMessage != null) ...[
                        const SizedBox(height: 20),
                        Text(
                          state.statusMessage!,
                          textAlign: TextAlign.center,
                          style: Theme.of(context).textTheme.bodyMedium,
                        ),
                      ],
                      if (state.bootstrapProgress != null) ...[
                        const SizedBox(height: 16),
                        LinearProgressIndicator(
                          value: state.bootstrapProgress,
                        ),
                      ],
                      if (state.bootstrapIsFirstTimeSetup) ...[
                        const SizedBox(height: 20),
                        Text(
                          'First-time setup may take a few minutes. Please keep the app open.',
                          textAlign: TextAlign.center,
                          style:
                              Theme.of(context).textTheme.bodySmall?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onSurface
                                        .withValues(alpha: 0.65),
                                  ),
                        ),
                      ],
                      if (!state.initializing) ...[
                        const SizedBox(height: 20),
                        FilledButton(
                          onPressed: () => context
                              .read<AppStateProvider>()
                              .bootstrap(),
                          child: const Text('Retry'),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            )
          : Row(
              children: [
                NavigationRail(
                  selectedIndex: state.workspace.index,
                  onDestinationSelected: (index) =>
                      _selectWorkspace(context, state, index),
                  labelType: NavigationRailLabelType.all,
                  destinations: [
                    const NavigationRailDestination(
                      icon: Icon(Icons.folder_special_outlined),
                      label: Text('Projects'),
                    ),
                    const NavigationRailDestination(
                      icon: Icon(Icons.auto_awesome),
                      label: Text('Create'),
                    ),
                    NavigationRailDestination(
                      icon: Opacity(
                        opacity: state.isEditorBlocked ? 0.38 : 1,
                        child: const Icon(Icons.draw),
                      ),
                      label: Text(
                        'Editor',
                        style: TextStyle(
                          color: state.isEditorBlocked
                              ? Theme.of(context)
                                  .colorScheme
                                  .onSurface
                                  .withValues(alpha: 0.38)
                              : null,
                        ),
                      ),
                    ),
                    const NavigationRailDestination(
                      icon: Icon(Icons.memory_outlined),
                      label: Text('Models'),
                    ),
                    const NavigationRailDestination(
                      icon: Icon(Icons.build),
                      label: Text('Tools'),
                    ),
                    const NavigationRailDestination(
                      icon: Icon(Icons.keyboard_outlined),
                      label: Text('Controls'),
                    ),
                    const NavigationRailDestination(
                      icon: Icon(Icons.gavel_outlined),
                      label: Text('Legal'),
                    ),
                  ],
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 20),
                  child: Container(
                    width: 1,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(1),
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        colors: [
                          EditorTheme.border.withValues(alpha: 0),
                          EditorTheme.border.withValues(alpha: 0.45),
                          EditorTheme.border.withValues(alpha: 0.45),
                          EditorTheme.border.withValues(alpha: 0),
                        ],
                        stops: const [0, 0.14, 0.86, 1],
                      ),
                    ),
                  ),
                ),
                Expanded(
                  child: switch (state.workspace) {
                    AppWorkspace.projects => const ProjectsWorkspace(),
                    AppWorkspace.createDataset =>
                      const CreateDatasetWorkspace(),
                    AppWorkspace.editor => const EditorWorkspace(),
                    AppWorkspace.models => const ModelsWorkspace(),
                    AppWorkspace.tools => const ToolsWorkspace(),
                    AppWorkspace.controls => const ControlsWorkspace(),
                    AppWorkspace.legal => const LegalWorkspace(),
                  },
                ),
              ],
            ),
    );
  }
}
