import 'package:autolabel/providers/app_state_provider.dart';
import 'package:autolabel/ui/widgets/create_project_dialog.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

class ProjectsWorkspace extends StatelessWidget {
  const ProjectsWorkspace({super.key});

  Future<void> _createProject(BuildContext context) async {
    final created = await showDialog<bool>(
      context: context,
      builder: (_) => const CreateProjectDialog(),
    );
    if (created == true && context.mounted) {
      await context.read<AppStateProvider>().refreshProjects();
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppStateProvider>();
    final projects = state.projects;
    final loading = state.projectsLoading;

    return Scaffold(
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Projects',
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            Expanded(
              child: loading && projects.isEmpty
                  ? const Center(child: CircularProgressIndicator())
                  : GridView.builder(
                      gridDelegate:
                          const SliverGridDelegateWithMaxCrossAxisExtent(
                        maxCrossAxisExtent: 280,
                        mainAxisSpacing: 16,
                        crossAxisSpacing: 16,
                        childAspectRatio: 0.72,
                      ),
                      itemCount: projects.length + 1,
                      itemBuilder: (context, index) {
                        if (index == 0) {
                          return NewProjectCard(
                            enabled: !loading,
                            onTap: () => _createProject(context),
                          );
                        }
                        final project = projects[index - 1];
                        return ProjectCard(
                          project: project,
                          onOpen: () async {
                            final opened = await context
                                .read<AppStateProvider>()
                                .openProject(project);
                            if (!opened && context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                const SnackBar(
                                  content: Text(
                                    'Editor is locked while automatic labeling '
                                    'is running. Stop it from Create first.',
                                  ),
                                ),
                              );
                            }
                          },
                          onDelete: () async {
                            final confirmed = await showDialog<bool>(
                              context: context,
                              builder: (dialogContext) => AlertDialog(
                                title: const Text('Delete project?'),
                                content: Text(
                                  project.hasImagesDir &&
                                          project.imagesDir.isNotEmpty
                                      ? 'This permanently deletes "${project.name}", '
                                          'its annotations, and the images in '
                                          '${project.imagesDir}.'
                                      : 'This permanently deletes "${project.name}" '
                                          'and its annotations.',
                                ),
                                actions: [
                                  TextButton(
                                    onPressed: () =>
                                        Navigator.pop(dialogContext, false),
                                    child: const Text('Cancel'),
                                  ),
                                  FilledButton(
                                    onPressed: () =>
                                        Navigator.pop(dialogContext, true),
                                    child: const Text('Delete'),
                                  ),
                                ],
                              ),
                            );
                            if (confirmed == true && context.mounted) {
                              final provider = context.read<AppStateProvider>();
                              final deleted =
                                  await provider.deleteProject(project.id);
                              if (!deleted && context.mounted) {
                                ScaffoldMessenger.of(context).showSnackBar(
                                  SnackBar(
                                    content: Text(
                                      provider.statusMessage ??
                                          'Could not delete project',
                                    ),
                                  ),
                                );
                              }
                            }
                          },
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
