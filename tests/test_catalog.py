"""Modele gösterilecek araç kataloğu (catalog.py) testleri."""
import pytest

from assistant.catalog import router_schema, router_text, tool_detail
from assistant.tools import registry


def test_router_text_has_one_line_per_tool():
    lines = router_text().splitlines()
    assert len(lines) == len(registry.TOOLS)
    for line, (name, tool) in zip(lines, registry.TOOLS.items()):
        assert line == f"- {name}: {tool.summary}"


def test_router_text_has_no_long_descriptions():
    # Birinci adımın istemi kısa kalmalı: uzun açıklamalar burada olmamalı.
    text = router_text()
    for tool in registry.TOOLS.values():
        assert tool.description not in text


def test_router_schema_action_choices():
    schema = router_schema()
    enum = schema["properties"]["action"]["enum"]
    assert all(isinstance(item, str) for item in enum)   # iç içe liste ya da birleşik metin olmamalı
    assert enum == list(registry.TOOLS) + ["clarify", "refuse"]
    assert len(enum) == len(set(enum))
    assert schema["required"] == ["action", "message"]
    assert schema["properties"]["message"] == {"type": "string"}


def test_router_schema_follows_registry(monkeypatch):
    # Yeni araç eklenince şema kendiliğinden güncellenmeli.
    monkeypatch.setitem(registry.TOOLS, "yeni_arac", registry.TOOLS["lock_pc"])
    assert "yeni_arac" in router_schema()["properties"]["action"]["enum"]


def test_tool_detail():
    detail = tool_detail("delete_files")
    tool = registry.get_tool("delete_files")
    assert detail["text"] == f"delete_files: {tool.description}"
    assert detail["schema"] == tool.params.model_json_schema()
    assert set(detail["schema"]["properties"]) == {"folder", "subfolder", "pattern"}
    assert "pattern" in detail["schema"]["required"]


@pytest.mark.parametrize("name", ["lock_pc", "cancel_shutdown"])
def test_tool_detail_without_params(name):
    assert tool_detail(name)["schema"].get("properties", {}) == {}


def test_tool_detail_unknown():
    with pytest.raises(KeyError):
        tool_detail("boyle_bir_arac_yok")
