enum AgentPhase { idle, mining, labeling, completed, error }

class AgentProgress {
  const AgentProgress({
    required this.phase,
    required this.current,
    required this.target,
    this.message,
    this.detail,
  });

  final AgentPhase phase;
  final int current;
  final int target;
  final String? message;
  final String? detail;

  double get ratio => target == 0 ? 0 : current / target;
}
