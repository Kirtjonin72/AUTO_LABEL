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
                FilledButton.icon(
                  onPressed: loading ? null : () => _createProject(context),
                  icon: const Icon(Icons.add),
                  label: const Text('New project'),
                ),
              ],
            ),
            const SizedBox(height: 20),
            Expanded(
              child: loading && projects.isEmpty
                  ? const Center(child: CircularProgressIndicator())
                  : projects.isEmpty
                      ? Center(
                          child: Text(
                            'No projects yet. Create one to get started.',
                            style: Theme.of(context).textTheme.bodyLarge,
                          ),
                        )
                      : GridView.builder(
                          gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
                            maxCrossAxisExtent: 280,
                            mainAxisSpacing: 16,
                            crossAxisSpacing: 16,
                            childAspectRatio: 0.72,
                          ),
                          itemCount: projects.length,
                          itemBuilder: (context, index) {
                            final project = projects[index];
                            return ProjectCard(
                              project: project,
                              onOpen: () => context.read<AppStateProvider>().openProject(project),
                              onDelete: () async {
                                final confirmed = await showDialog<bool>(
                                  context: context,
                                  builder: (dialogContext) => AlertDialog(
                                    title: const Text('Delete project?'),
                                    content: Text(
                                      'This removes "${project.name}" and its private annotations. '
                                      'Exported files in ${project.exportDir} are not deleted.',
                                    ),
                                    actions: [
                                      TextButton(
                                        onPressed: () => Navigator.pop(dialogContext, false),
                                        child: const Text('Cancel'),
                                      ),
                                      FilledButton(
                                        onPressed: () => Navigator.pop(dialogContext, true),
                                        child: const Text('Delete'),
                                      ),
                                    ],
                                  ),
                                );
                                if (confirmed == true && context.mounted) {
                                  final provider = context.read<AppStateProvider>();
                                  final deleted = await provider.deleteProject(project.id);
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
