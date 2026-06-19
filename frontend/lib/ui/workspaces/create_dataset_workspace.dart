import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/active_project_banner.dart';
import 'package:autolabel/ui/widgets/dataset_control_panel.dart';
import 'package:autolabel/ui/widgets/progress_panel.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class CreateDatasetWorkspace extends StatelessWidget {
  const CreateDatasetWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final projectBanner = state.activeProject == null
        ? null
        : ActiveProjectBanner(project: state.activeProject!);

    return LayoutBuilder(
      builder: (context, constraints) {
        final maxWidth = constraints.maxWidth >= 900 ? 720.0 : double.infinity;

        return Align(
          alignment: Alignment.topCenter,
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: maxWidth),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (projectBanner != null) ...[
                    projectBanner,
                    const SizedBox(height: 16),
                  ],
                  const DatasetControlPanel(
                    key: ValueKey('dataset_control_panel'),
                  ),
                  const SizedBox(height: 16),
                  const ProgressPanel(),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
