from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from backend.ai.factory import AIEngineFactory
    from backend.services.agent_service import GlobalMiningAgent
    from backend.services.annotation_service import AnnotationService
    from backend.services.pipeline_service import PipelineService
    from backend.services.project_service import ProjectService


class ServiceContainer:
    """Lazy service graph so /health and project listing avoid importing torch."""

    __slots__ = ("_factory", "_pipeline", "_agent", "_annotations", "_projects")

    def __init__(self) -> None:
        self._factory: AIEngineFactory | None = None
        self._pipeline: PipelineService | None = None
        self._agent: GlobalMiningAgent | None = None
        self._annotations: AnnotationService | None = None
        self._projects: ProjectService | None = None

    @property
    def projects(self) -> ProjectService:
        if self._projects is None:
            from backend.services.project_service import ProjectService

            self._projects = ProjectService()
        return self._projects

    @property
    def annotations(self) -> AnnotationService:
        if self._annotations is None:
            from backend.services.annotation_service import AnnotationService

            self._annotations = AnnotationService()
        return self._annotations

    @property
    def factory(self) -> AIEngineFactory:
        if self._factory is None:
            from backend.ai.factory import AIEngineFactory

            self._factory = AIEngineFactory()
        return self._factory

    @property
    def pipeline_service(self) -> PipelineService:
        if self._pipeline is None:
            from backend.services.pipeline_service import PipelineService

            self._pipeline = PipelineService(self.factory)
        return self._pipeline

    @property
    def agent(self) -> GlobalMiningAgent:
        if self._agent is None:
            from backend.services.agent_service import GlobalMiningAgent

            self._agent = GlobalMiningAgent(self.factory, self.pipeline_service)
        return self._agent
