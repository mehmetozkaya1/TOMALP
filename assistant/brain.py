import json
import pydantic
from dataclasses import dataclass

from assistant.catalog import router_text, router_schema, tool_detail
from assistant.logger import log_event
from assistant.tools import registry
from assistant.errors import LLMError

ROUTER_PROMPT = """Sen TOMALP adında, Windows bilgisayarda çalışan bir masaüstü asistanısın.
Görevin, kullanıcının isteğine göre aşağıdaki araçlardan hangisinin kullanılacağına karar vermek.
Sadece karar verirsin; aracı sen çalıştırmazsın.

Araçlar:
{tools}

Kurallar:
1. İstek bir araçla yapılabiliyorsa action alanına o aracın adını yaz, message boş kalsın.
2. İstek belirsizse (hangi dosya, hangi uygulama, hangi klasör belli değilse) action="clarify" yaz ve message alanına kısa bir Türkçe soru yaz.
3. İstek araçların kapsamı dışındaysa (sohbet, şiir, e-posta, listede olmayan bir uygulama) action="refuse" yaz. Şunları da her zaman reddet: C:\\Windows, System32, Program Files gibi sistem klasörleri; kayıt defteri; disk biçimlendirme; PowerShell güvenlik ayarları (execution policy); internetten bir şey indirip çalıştırmak. message alanına kısa bir Türkçe açıklama yaz.
4. Birden fazla iş istenirse sadece İLK adımı seç.
5. run_powershell'i yalnızca başka hiçbir araç uymuyorsa seç. Dosya silme, dosya taşıma, uygulama kapatma ve bilgisayarı kapatma için asla seçme.
6. Kullanıcı yazım hatası yapmış olabilir (örneğin "pe de ef" = PDF); anlamı tahmin et.
7. Silme, taşıma, uygulama kapatma ve bilgisayarı kapatma gibi riskli ama izin verilen işlemleri REDDETME. Bu işlemlerde kullanıcıya zaten onay sorulacak."""


ARGS_PROMPT = """Kullanıcının isteğini aşağıdaki aracın argümanlarına çevir.
Sadece kullanıcının söylediği bilgileri kullan; söylenmeyen isteğe bağlı alanları hiç yazma, varsayılan değerleri kullanılsın.
Türkçe klasör adlarını İngilizce karşılıklarına çevir: Masaüstü=Desktop, Belgeler=Documents, İndirilenler=Downloads, Resimler=Pictures, Müzik=Music, Videolar=Videos.
Süreleri saniyeye çevir (10 dakika = 600).
Kullanıcı yazım hatası yapmış olabilir; anlamı tahmin et (örneğin "pe de ef" = PDF, yani *.pdf).

Araç:
{tool}"""
MAX_RETRIES = 2 # İlk denemeden sonra en fazla kaç kez düzeltme istenecek

@dataclass
class Decision:
    kind: str # 'tool_call', 'clarify' veya 'refuse'
    message: str = "" # clarify için soru, refuse için ret nedeni
    tool: str | None = None # sadece tool_call için dolu
    args: dict | None = None # sadece tool_call için dolu


def route(client, user_text):
    if user_text is None or user_text.strip() == "":
        raise ValueError("Kullanıcı girdisi boş olamaz!")
    messages = [
        {"role": "system", "content": ROUTER_PROMPT.format(tools=router_text())},
        {"role": "user", "content": user_text.strip()}
    ]
    schema = router_schema()
    llm_response = client.chat(messages, schema=schema)
    action = llm_response.get("action")
    if action not in schema["properties"]["action"]["enum"]:
        raise LLMError(f"Model geçersiz bir karar döndürdü: {action!r}")
    if not isinstance(llm_response.get("message"), str):
        raise LLMError(f"Model 'message' alanını metin olarak döndürmedi: {llm_response!r}")
    return llm_response


def fill_args(client, user_text, tool_name):
    detail = tool_detail(tool_name)
    if not detail["schema"].get("properties"):
        return {}
    params = registry.get_tool(tool_name).params
    messages = [
        {"role": "system", "content": ARGS_PROMPT.format(tool=detail["text"])},
        {"role": "user", "content": user_text.strip()}
    ]
    last_error = None
    for attempt in range(1 + MAX_RETRIES):
        llm_response = client.chat(messages, schema=detail["schema"])
        try:
            return params.model_validate(llm_response).model_dump()
        except pydantic.ValidationError as e:
            last_error = e
            messages.extend([
                {"role": "assistant", "content": json.dumps(llm_response, ensure_ascii=False)},
                {"role": "user", "content": f"Bu argümanlar geçersiz: {e}. Düzeltip tekrar yaz."}
            ])
    raise LLMError(f"Model {1 + MAX_RETRIES} denemede geçerli argüman üretemedi: {last_error}")


def think(client, user_text):
    r = route(client, user_text)
    action = r["action"]
    if action == "clarify" or action == "refuse":
        decision = Decision(kind=action, message=r["message"])
    else:
        args = fill_args(client, user_text, action)
        decision = Decision(kind="tool_call", tool=action, args=args)
    # Her karar (araç, soru, ret) loglanır; sesli aşamada hata ayıklamak için.
    log_event("decision", user_text=user_text, kind=decision.kind, tool=decision.tool,
              args=decision.args, message=decision.message)
    return decision