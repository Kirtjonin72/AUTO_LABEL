import 'package:autolabel/models/app_workspace.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/workspaces/controls_workspace.dart';
import 'package:autolabel/ui/workspaces/create_dataset_workspace.dart';
import 'package:autolabel/ui/workspaces/editor_workspace.dart';
import 'package:autolabel/ui/workspaces/legal_workspace.dart';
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
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();

    return Scaffold(
      body: state.initializing
          ? Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const CircularProgressIndicator(),
                  if (state.statusMessage != null) ...[
                    const SizedBox(height: 16),
                    Text(
                      state.statusMessage!,
                      style: Theme.of(context).textTheme.bodyMedium,
                    ),
                  ],
                ],
              ),
            )
          : Row(
              children: [
                NavigationRail(
                  selectedIndex: state.workspace.index,
                  onDestinationSelected: (index) {
                    context.read<AppStateProvider>().setWorkspace(
                          AppWorkspace.values[index],
                        );
                  },
                  labelType: NavigationRailLabelType.all,
                  destinations: const [
                    NavigationRailDestination(
                      icon: Icon(Icons.folder_special_outlined),
                      label: Text('Projects'),
                    ),
                    NavigationRailDestination(
                      icon: Icon(Icons.auto_awesome),
                      label: Text('Create'),
                    ),
                    NavigationRailDestination(
                      icon: Icon(Icons.draw),
                      label: Text('Editor'),
                    ),
                    NavigationRailDestination(
                      icon: Icon(Icons.build),
                      label: Text('Tools'),
                    ),
                    NavigationRailDestination(
                      icon: Icon(Icons.keyboard_outlined),
                      label: Text('Controls'),
                    ),
                    NavigationRailDestination(
                      icon: Icon(Icons.gavel_outlined),
                      label: Text('Legal'),
                    ),
                  ],
                ),
                const VerticalDivider(width: 1),
                Expanded(
                  child: switch (state.workspace) {
                    AppWorkspace.projects => const ProjectsWorkspace(),
                    AppWorkspace.createDataset => const CreateDatasetWorkspace(),
                    AppWorkspace.editor => const EditorWorkspace(),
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
