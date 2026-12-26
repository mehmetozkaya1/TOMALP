"""brain.py testleri. Gerçek model yerine sahte istemci kullanılır."""
import pytest

from assistant.brain import ARGS_PROMPT, MAX_RETRIES, ROUTER_PROMPT, Decision, fill_args, route, think
from assistant.catalog import router_schema, router_text, tool_detail
from assistant.errors import LLMError


class FakeClient:
    """Sahte LLM istemcisi: kendisine ne gönderildiğini kaydeder.
    Tek cevap verilirse hep onu, liste verilirse cevapları sırayla döndürür."""

    def __init__(self, answer):
        self.answers = answer if isinstance(answer, list) else None
        self.answer = answer
        self.calls = []

    def chat(self, messages, schema=None):
        self.calls.append(([dict(m) for m in messages], schema))   # o anki halinin kopyası
        if self.answers is not None:
            return self.answers[len(self.calls) - 1]
        return self.answer


def test_route_returns_model_decision():
    client = FakeClient({"action": "open_app", "message": ""})
    assert route(client, "Not defterini aç") == {"action": "open_app", "message": ""}


def test_route_sends_prompt_and_schema():
    client = FakeClient({"action": "clarify", "message": "Hangi dosya?"})
    route(client, "  Onu sil  ")
    messages, schema = client.calls[0]
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == ROUTER_PROMPT.format(tools=router_text())
    assert "- lock_pc:" in messages[0]["content"]          # araç listesi yerleştirilmiş
    assert "{tools}" not in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "Onu sil"}
    assert schema == router_schema()


def test_prompt_has_no_leading_indentation():
    assert not any(line.startswith(" ") for line in ROUTER_PROMPT.splitlines())


@pytest.mark.parametrize("text", [None, "", "   "])
def test_route_rejects_empty_input(text):
    client = FakeClient({"action": "open_app", "message": ""})
    with pytest.raises(ValueError):
        route(client, text)
    assert client.calls == []          # modele boşuna istek gitmemeli


@pytest.mark.parametrize("answer", [
    {"action": "spotify_ac", "message": ""},   # listede olmayan karar
    {"message": ""},                           # action yok
    {"action": "open_app"},                    # message yok
    {"action": "open_app", "message": 5},      # message metin değil
])
def test_route_rejects_invalid_model_answer(answer):
    with pytest.raises(LLMError):
        route(FakeClient(answer), "Not defterini aç")


# ---------- fill_args ----------

def test_args_prompt_has_no_leading_indentation():
    assert not any(line.startswith(" ") for line in ARGS_PROMPT.splitlines())


def test_fill_args_valid_first_time():
    client = FakeClient({"folder": "Downloads", "pattern": "*.pdf"})
    args = fill_args(client, "İndirilenlerdeki PDF'leri sil", "delete_files")
    assert args == {"folder": "Downloads", "subfolder": "", "pattern": "*.pdf"}   # varsayılanlar eklenmiş
    assert len(client.calls) == 1


def test_fill_args_sends_tool_description_and_schema():
    client = FakeClient({"folder": "Downloads", "pattern": "*.pdf"})
    fill_args(client, "  İndirilenlerdeki PDF'leri sil ", "delete_files")
    messages, schema = client.calls[0]
    detail = tool_detail("delete_files")
    assert messages[0] == {"role": "system", "content": ARGS_PROMPT.format(tool=detail["text"])}
    assert "Geri Dönüşüm Kutusu" in messages[0]["content"]   # sadece ad değil, uzun açıklama gitmeli
    assert messages[1] == {"role": "user", "content": "İndirilenlerdeki PDF'leri sil"}
    assert schema == detail["schema"]


@pytest.mark.parametrize("tool_name", ["lock_pc", "cancel_shutdown"])
def test_fill_args_without_params_does_not_ask(tool_name):
    client = FakeClient({"x": 1})
    assert fill_args(client, "Bilgisayarı kilitle", tool_name) == {}
    assert client.calls == []


def test_fill_args_retries_after_invalid_answer():
    client = FakeClient([
        {"action": "shutdown", "delay_seconds": 0},      # geçersiz: en az 30 olmalı
        {"action": "shutdown", "delay_seconds": 600},    # düzeltilmiş
    ])
    args = fill_args(client, "Bilgisayarı 10 dakika sonra kapat", "shutdown")
    assert args == {"action": "shutdown", "delay_seconds": 600}
    assert len(client.calls) == 2
    second_messages = client.calls[1][0]
    assert second_messages[2] == {"role": "assistant", "content": '{"action": "shutdown", "delay_seconds": 0}'}
    assert second_messages[3]["role"] == "user"
    assert "delay_seconds" in second_messages[3]["content"]     # hata mesajı modele gösterilmeli


def test_fill_args_gives_up_after_max_retries():
    bad = {"action": "shutdown", "delay_seconds": 0}
    client = FakeClient([bad] * (1 + MAX_RETRIES))
    with pytest.raises(LLMError, match="geçerli argüman üretemedi"):
        fill_args(client, "Bilgisayarı hemen kapat", "shutdown")
    assert len(client.calls) == 1 + MAX_RETRIES


@pytest.mark.parametrize("answer", [
    {"folder": "Windows", "pattern": "*"},                # izinli klasör değil
    {"folder": "Downloads", "pattern": "*", "fazla": 1},  # fazladan alan
    {"folder": "Downloads"},                              # zorunlu alan eksik
    ["Downloads", "*.pdf"],                               # sözlük değil
])
def test_fill_args_invalid_answers_are_not_accepted(answer):
    with pytest.raises(LLMError):
        # Her denemede aynı hatalı cevap (liste olarak vermek: sırayla verilecek cevaplar).
        fill_args(FakeClient([answer] * (1 + MAX_RETRIES)), "Bir şeyleri sil", "delete_files")


def test_fill_args_unknown_tool():
    with pytest.raises(KeyError):
        fill_args(FakeClient({}), "x", "boyle_bir_arac_yok")


# ---------- think ----------

class RouteThenArgs:
    """Birinci çağrıda route cevabını, ikinci çağrıda argüman cevabını veren sahte istemci."""

    def __init__(self, route_answer, args_answer=None):
        self.answers = [route_answer, args_answer]
        self.calls = 0

    def chat(self, messages, schema=None):
        self.calls += 1
        return self.answers[self.calls - 1]


def test_think_tool_call(read_logs):
    client = RouteThenArgs({"action": "delete_files", "message": ""}, {"folder": "Downloads", "pattern": "*.pdf"})
    d = think(client, "İndirilenlerdeki PDF'leri sil")
    assert d == Decision(kind="tool_call", tool="delete_files",
                         args={"folder": "Downloads", "subfolder": "", "pattern": "*.pdf"})
    assert client.calls == 2
    log = [e for e in read_logs() if e["event"] == "decision"][-1]["data"]
    assert log["kind"] == "tool_call" and log["tool"] == "delete_files"


@pytest.mark.parametrize("kind", ["clarify", "refuse"])
def test_think_clarify_or_refuse_skips_second_step(read_logs, kind):
    client = RouteThenArgs({"action": kind, "message": "Hangi dosya?"})
    d = think(client, "Onu sil")
    assert d == Decision(kind=kind, message="Hangi dosya?")
    assert client.calls == 1                       # argüman adımına geçilmemeli
    log = [e for e in read_logs() if e["event"] == "decision"][-1]["data"]
    assert log["kind"] == kind and log["message"] == "Hangi dosya?"


def test_think_tool_without_params_asks_once():
    client = RouteThenArgs({"action": "lock_pc", "message": ""})
    assert think(client, "Bilgisayarı kilitle") == Decision(kind="tool_call", tool="lock_pc", args={})
    assert client.calls == 1


# ---------- answer: araç sonucunu doğal cümleye çevirme ----------

from assistant.brain import MAX_RESULT_CHARS, answer


def test_answer_returns_model_sentence_stripped():
    client = FakeClient("  RAM'inin %73'ü dolu, 4.2 GB boş.\n")
    assert answer(client, "RAM ne durumda", "system_info", {"percent": 73.0}) == "RAM'inin %73'ü dolu, 4.2 GB boş."


def test_answer_sends_request_tool_and_result_without_schema():
    client = FakeClient("Tamam.")
    answer(client, "İndirilenlerdeki PDF'ler", "list_files", {"files": ["özet.pdf"], "count": 1})
    messages, schema = client.calls[0]
    assert schema is None                                    # düz metin istenir
    text = messages[-1]["content"]
    assert "İndirilenlerdeki PDF'ler" in text and "list_files" in text
    assert "özet.pdf" in text                                # Türkçe harf \u00f6 olmadan
    for placeholder in ("{user_text}", "{tool_name}", "{args}", "{result}"):
        assert placeholder not in text                       # doldurulmamış yer tutucu kalmadı


def test_answer_shows_used_args_to_model():
    # "pe de ef" gibi yazım hatalarında model neyin arandığını args'tan anlasın.
    client = FakeClient("PDF yok.")
    answer(client, "Masaüstünde pe de ef var mı", "list_files", {"files": []},
           args={"folder": "Desktop", "pattern": "*.pdf"})
    assert '"pattern": "*.pdf"' in client.calls[0][0][-1]["content"]


def test_answer_truncates_long_results():
    client = FakeClient("Çok dosya var.")
    huge = {"files": [f"dosya_{i}.txt" for i in range(2000)]}
    answer(client, "listele", "list_files", huge)
    text = client.calls[0][0][-1]["content"]
    assert "kesildi" in text
    assert len(text) < MAX_RESULT_CHARS + 2000              # istem + kesilmiş sonuç


@pytest.mark.parametrize("bad", ["", "   \n", None, {"oops": 1}])
def test_answer_rejects_empty_or_non_text(bad):
    with pytest.raises(LLMError):
        answer(FakeClient(bad), "RAM ne durumda", "system_info", {"percent": 73.0})


# ---------- konuşma hafızası ----------

from assistant.brain import history_text

HISTORY = [{"user": "İndirilenlerdeki PDF'leri listele",
            "assistant": 'İki PDF var. [araç: list_files, değerler: {"folder": "Downloads", "pattern": "*.pdf"}]'}]


@pytest.mark.parametrize("empty", [None, []])
def test_history_text_empty(empty):
    assert history_text(empty) == ""


def test_history_text_lists_turns_in_order():
    two = HISTORY + [{"user": "Hesap makinesini aç", "assistant": "Açtım."}]
    text = history_text(two)
    assert text.startswith("Önceki konuşma")
    assert text.index("Kullanıcı: İndirilenlerdeki") < text.index("TOMALP: İki PDF") < text.index("Kullanıcı: Hesap")


def test_route_without_history_prompt_unchanged():
    client = FakeClient({"action": "open_app", "message": ""})
    route(client, "Not defterini aç")
    assert client.calls[0][0][0]["content"] == ROUTER_PROMPT.format(tools=router_text())


def test_route_and_fill_args_get_history():
    # Hafızadaki JSON'daki süslü parantezler .format()'u bozmamalı.
    client = FakeClient([{"action": "delete_files", "message": ""}, {"folder": "Downloads", "pattern": "*.pdf"}])
    think(client, "Onları sil", HISTORY)
    assert len(client.calls) == 2                            # route + fill_args
    for messages, _ in client.calls:
        system = messages[0]["content"]
        assert "Önceki konuşma" in system and '"pattern": "*.pdf"' in system
        assert messages[-1]["content"] == "Onları sil"     # şimdiki istek ayrı mesaj olarak kalır


# ---------- çok adımlı görev: ilk karardaki 'more' bayrağı ----------

@pytest.mark.parametrize("more, expected", [(True, True), (False, False), (None, False), ("evet", False)])
def test_think_passes_more_flag(more, expected):
    route_answer = {"action": "lock_pc", "message": ""}
    if more is not None:
        route_answer["more"] = more
    decision = think(FakeClient([route_answer]), "Bilgisayarı kilitle")   # lock_pc: argümansız, tek çağrı
    assert decision.more is expected


# ---------- çok adımlı görev: steps_text ve next_step ----------

from assistant.brain import MAX_STEP_RESULT_CHARS, NEXT_PROMPT, next_step, steps_text
from assistant.catalog import next_schema

STEPS = [{"tool": "create_folder", "args": {"folder": "Desktop", "name": "Rapor"},
          "result": {"path": "C:\\Users\\x\\Desktop\\Rapor", "created": True}}]


def test_steps_text_numbers_steps():
    two = STEPS + [{"tool": "list_files", "args": {"folder": "Desktop"}, "result": {"count": 0}}]
    lines = steps_text(two).splitlines()
    assert lines[0] == '1. create_folder {"folder": "Desktop", "name": "Rapor"} -> {"path": "C:\\\\Users\\\\x\\\\Desktop\\\\Rapor", "created": true}'
    assert lines[1].startswith("2. list_files ")


def test_steps_text_truncates_each_result():
    big = [{"tool": "list_files", "args": {}, "result": {"files": ["ç" * 50] * 200}}]
    text = steps_text(big)
    assert "kesildi" in text and len(text) < MAX_STEP_RESULT_CHARS + 200


def test_next_step_finish(read_logs):
    client = FakeClient({"action": "finish", "message": ""})
    d = next_step(client, "Rapor klasörü aç ve PDF'leri taşı", STEPS)
    assert d == Decision(kind="finish")
    messages, schema = client.calls[0]
    assert schema == next_schema()
    assert messages[0]["content"] == NEXT_PROMPT.format(tools=router_text(), user_text="Rapor klasörü aç ve PDF'leri taşı",
                                                        steps=steps_text(STEPS))
    assert read_logs()[-1]["event"] == "next_step"


def test_next_step_tool_uses_step_description_for_args():
    step = "Masaüstündeki PDF'leri Masaüstü\\Rapor klasörüne taşı"
    client = FakeClient([{"action": "move_files", "message": step},
                         {"folder": "Desktop", "pattern": "*.pdf", "dest_folder": "Desktop", "dest_subfolder": "Rapor"}])
    d = next_step(client, "Rapor klasörü aç ve PDF'leri oraya taşı", STEPS)
    assert d.kind == "tool_call" and d.tool == "move_files" and d.message == step
    assert d.args["pattern"] == "*.pdf"
    assert client.calls[1][0][-1]["content"] == step     # argüman aşaması sadece bu adımın tarifini gördü


@pytest.mark.parametrize("bad", [{"action": "clarify", "message": "?"}, {"action": "uydurma", "message": ""},
                                 {"action": "finish", "message": None}, {}])
def test_next_step_rejects_invalid(bad):
    with pytest.raises(LLMError):
        next_step(FakeClient(bad), "x ve y", STEPS)
