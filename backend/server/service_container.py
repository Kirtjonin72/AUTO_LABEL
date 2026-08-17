from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.ai.factory import AIEngineFactory
    from backend.services.agent_service import GlobalMiningAgent
    from backend.services.annotation_service import AnnotationService
    from backend.services.pipeline_service import PipelineService
    from backend.services.project_service import ProjectService


class GlobalJobGuard:
    """Serialize resource-intensive jobs across all WebSocket clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_job: str | None = None

    @property
    def active_job(self) -> str | None:
        with self._lock:
            return self._active_job

    def try_acquire(self, job_name: str) -> bool:
        with self._lock:
            if self._active_job is not None:
                return False
            self._active_job = job_name
            return True

    def release(self, job_name: str) -> None:
        with self._lock:
            if self._active_job == job_name:
                self._active_job = None


class ServiceContainer:
    """Lazy service graph so /health and project listing avoid importing torch."""

    __slots__ = ("_factory", "_pipeline", "_agent", "_annotations", "_projects", "job_guard")

    def __init__(self) -> None:
        self._factory: AIEngineFactory | None = None
        self._pipeline: PipelineService | None = None
        self._agent: GlobalMiningAgent | None = None
        self._annotations: AnnotationService | None = None
        self._projects: ProjectService | None = None
        self.job_guard = GlobalJobGuard()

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
