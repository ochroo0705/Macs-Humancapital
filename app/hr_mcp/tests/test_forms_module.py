"""The MCP token form lives in hr_mcp.forms (a plain module); hr_mcp.admin imports it back under the same name."""

from hr_mcp.forms import McpTokenAddForm


def test_form_importable_from_forms_module() -> None:
    assert McpTokenAddForm.__name__ == "McpTokenAddForm"
