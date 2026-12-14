"""Registry returning Zendora's exact six functional AI agents in execution order."""

from app.agents.classification_agent import ClassificationAgent
from app.agents.investigation_agent import InvestigationAgent
from app.agents.resolution_agent import ResolutionAgent
from app.agents.retrieve_agent import RetrieveAgent
from app.agents.understand_agent import UnderstandAgent
from app.agents.validation_agent import ValidationAgent
from app.orchestrator.contracts import AgentHandler


def get_functional_agents(*, execute_mutations: bool = True) -> list[AgentHandler]:
    """Return the exact six functional AI agents controlled by ZendoraOrchestrator."""
    return [
        UnderstandAgent(),
        ClassificationAgent(),
        RetrieveAgent(),
        InvestigationAgent(),
        ResolutionAgent(execute_mutations=execute_mutations),
        ValidationAgent(),
    ]
