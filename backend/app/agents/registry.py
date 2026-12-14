"""Registry returning Zendora's exact six functional AI agents in execution order."""

from app.agents.classification_agent import ClassificationAgent
from app.agents.investigation_agent import InvestigationAgent
from app.agents.resolution_agent import ResolutionAgent
from app.agents.retrieve_agent import RetrieveAgent
from app.agents.understand_agent import UnderstandAgent
from app.agents.validation_agent import ValidationAgent
from app.ai.gemini_client import GeminiClient
from app.orchestrator.contracts import AgentHandler


def get_functional_agents(
    *,
    execute_mutations: bool = True,
    gemini: GeminiClient | None = None,
) -> list[AgentHandler]:
    """Return the exact six functional AI agents controlled by ZendoraOrchestrator."""
    return [
        UnderstandAgent(gemini=gemini),
        ClassificationAgent(gemini=gemini),
        RetrieveAgent(),
        InvestigationAgent(),
        ResolutionAgent(execute_mutations=execute_mutations, gemini=gemini),
        ValidationAgent(),
    ]
