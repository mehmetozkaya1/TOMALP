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
            "message": {"type": "string"},
            # İstekte bu adımdan sonra yapılacak başka iş var mı? Tek adımlı isteklerde
            # fazladan model çağrısı yapılmasın diye ilk kararla birlikte sorulur.
            "more": {"type": "boolean"}
        },
        "required": ["action", "message", "more"]
    }


def next_schema():
    """Çok adımlı görevde sıradaki adımın şeması: bir araç ya da 'finish' (iş bitti)."""
    tool_names = list(registry.TOOLS.keys())
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": tool_names + ["finish"]},
            "message": {"type": "string"}   # sıradaki adımın kısa tarifi
        },
        "required": ["action", "message"]
    }


def _fields_text(schema):
    lines = []
    for name, field in schema.get("properties", {}).items():
        line = f"- {name}: {field.get('description', '')}"
        if "enum" in field:
            line += f" İzinli değerler: {', '.join(field['enum'])}."
        if name not in schema.get("required", []):
            line += f" (İsteğe bağlı, varsayılan: {field.get('default')!r})"
        lines.append(line)
    return "\n".join(lines)


def tool_detail(tool_name: str):
    tool = registry.TOOLS.get(tool_name)
    if tool is None:
        raise KeyError(f"{tool_name} isimli bir araç bulunmamaktadır, mevcut araçlar: {', '.join(registry.TOOLS.keys())}")
    schema = tool.params.model_json_schema()
    text = f"{tool_name}: {tool.description}"
    fields = _fields_text(schema)
    if fields:
        text += f"\n\nAlanlar:\n{fields}"
    return {
        "text": text,
        "schema": schema
    }