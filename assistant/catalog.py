from assistant.tools import registry

def router_text():
    lines = []
    for name, tool in registry.TOOLS.items():
        lines.append(f"- {name}: {tool.summary}")
    return "\n".join(lines)


def router_schema():
    tool_names = list(registry.TOOLS.keys())
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": tool_names + ["clarify", "refuse"]},
            "message": {"type": "string"}
        },
        "required": ["action", "message"]
    }


def tool_detail(tool_name: str):
    tool = registry.TOOLS.get(tool_name)
    if tool is None:
        raise KeyError(f"{tool_name} isimli bir araç bulunmamaktadır, mevcut araçlar: {', '.join(registry.TOOLS.keys())}")
    return {
        "text": f"{tool_name}: {tool.description}",
        "schema": tool.params.model_json_schema()
    }