import 'package:autolabel/models/create_dataset_mode.dart';
import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/active_project_banner.dart';
import 'package:autolabel/ui/widgets/agent_control_panel.dart';
import 'package:autolabel/ui/widgets/export_format_panel.dart';
import 'package:autolabel/ui/widgets/engine_config_panel.dart';
import 'package:autolabel/ui/widgets/label_folder_panel.dart';
import 'package:autolabel/ui/widgets/progress_panel.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class CreateDatasetWorkspace extends StatelessWidget {
  const CreateDatasetWorkspace({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final mode = state.createDatasetMode;
    final labelFolder = mode == CreateDatasetMode.labelFolder;
    final showEngine = labelFolder || state.labelImagesEnabled;
    final projectBanner = state.activeProject == null
        ? null
        : ActiveProjectBanner(project: state.activeProject!);

    Widget wrapWithBanner(Widget child) {
      if (projectBanner == null) {
        return child;
      }
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          projectBanner,
          const SizedBox(height: 16),
          Expanded(child: child),
        ],
      );
    }

    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 900;
        final modeSwitch = SegmentedButton<CreateDatasetMode>(
          segments: const [
            ButtonSegment(
              value: CreateDatasetMode.download,
              label: Text('Download'),
              icon: Icon(Icons.download),
            ),
            ButtonSegment(
              value: CreateDatasetMode.labelFolder,
              label: Text('Label folder'),
              icon: Icon(Icons.folder),
            ),
          ],
          selected: {mode},
          onSelectionChanged: state.isRunningAgent
              ? null
              : (selection) {
                  if (selection.isNotEmpty) {
                    state.setCreateDatasetMode(selection.first);
                  }
                },
        );

        final actionPanel = labelFolder
            ? const LabelFolderPanel(key: ValueKey('label_folder_panel'))
            : const AgentControlPanel(key: ValueKey('agent_control_panel'));

        final statusColumn = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            actionPanel,
            const SizedBox(height: 16),
            const ProgressPanel(),
          ],
        );

        final engineColumn = SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: const [
              EngineConfigPanel(),
              SizedBox(height: 16),
              ExportFormatPanel(),
            ],
          ),
        );

        final engineOnRight = state.labelImagesEnabled;

        if (wide && showEngine) {
          return Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Align(
                  alignment: Alignment.centerLeft,
                  child: modeSwitch,
                ),
                const SizedBox(height: 16),
                Expanded(
                  child: wrapWithBanner(
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: engineOnRight
                          ? [
                              Expanded(
                                child: SingleChildScrollView(
                                  child: statusColumn,
                                ),
                              ),
                              const SizedBox(width: 16),
                              Expanded(child: engineColumn),
                            ]
                          : [
                              Expanded(child: engineColumn),
                              const SizedBox(width: 16),
                              Expanded(
                                child: SingleChildScrollView(
                                  child: statusColumn,
                                ),
                              ),
                            ],
                    ),
                  ),
                ),
              ],
            ),
          );
        }

        if (wide) {
          return Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Align(
                  alignment: Alignment.centerLeft,
                  child: modeSwitch,
                ),
                const SizedBox(height: 16),
                Expanded(
                  child: wrapWithBanner(
                    Align(
                      alignment: Alignment.topCenter,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 560),
                        child: SingleChildScrollView(
                          child: statusColumn,
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          );
        }

        final baseCount = showEngine ? 5 : 3;
        final itemCount = baseCount + (projectBanner != null ? 1 : 0);
        return ListView.separated(
          padding: const EdgeInsets.all(20),
          itemCount: itemCount,
          separatorBuilder: (_, __) => const SizedBox(height: 16),
          itemBuilder: (_, index) {
            if (projectBanner != null && index == 0) {
              return projectBanner;
            }
            final offset = projectBanner != null ? 1 : 0;
            final realIndex = index - offset;
            if (showEngine) {
              if (state.labelImagesEnabled) {
                return switch (realIndex) {
                  0 => modeSwitch,
                  1 => actionPanel,
                  2 => const EngineConfigPanel(),
                  3 => const ExportFormatPanel(),
                  _ => const ProgressPanel(),
                };
              }
              return switch (realIndex) {
                0 => modeSwitch,
                1 => const EngineConfigPanel(),
                2 => const ExportFormatPanel(),
                3 => actionPanel,
                _ => const ProgressPanel(),
              };
            }
            return switch (realIndex) {
              0 => modeSwitch,
              1 => actionPanel,
              _ => const ProgressPanel(),
            };
          },
        );
      },
    );
  }
}
