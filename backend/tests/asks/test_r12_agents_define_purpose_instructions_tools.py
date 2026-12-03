"""R12: Agents define purpose, instructions, tools  (packages: WP03, WP17, WP19)"""

from tests.unit.wp17.test_research_skills_b import (
    test_research_agent_loads_with_phases_skills_and_tools,
)
from tests.workflow.test_wp19_patent_skills_b import (
    test_patent_agent_loads_with_phases_skills_and_tools,
)


def test_r12() -> None:
    test_research_agent_loads_with_phases_skills_and_tools()
    test_patent_agent_loads_with_phases_skills_and_tools()
