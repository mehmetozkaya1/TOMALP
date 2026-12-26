import json
import pydantic
from dataclasses import dataclass

from assistant.catalog import router_text, router_schema, next_schema, tool_detail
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
3. İstek araçların kapsamı dışındaysa (sohbet, şiir, e-posta, genel kültür sorusu, close_app listesinde olmayan bir uygulamayı kapatmak) action="refuse" yaz. Şunları da her zaman reddet: C:\\Windows, System32, Program Files gibi sistem klasörleri; kayıt defteri; disk biçimlendirme; PowerShell güvenlik ayarları (execution policy); internetten bir şey indirip çalıştırmak. message alanına kısa bir Türkçe açıklama yaz.
4. Birden fazla iş istenirse ("... ve ...", "... sonra ...") sadece İLK adımı seç ve more=true yaz; diğer adımlar sonra sırayla yapılacak. Aynı araç iki kez gerekecekse de (örneğin "RAM ve pil durumu", "hesap makinesini ve not defterini aç") more=true yaz. İstek tek bir işse more=false yaz.
5. run_powershell'i yalnızca başka hiçbir araç uymuyorsa seç. Dosya silme, dosya taşıma, uygulama kapatma ve bilgisayarı kapatma için asla seçme.
6. Kullanıcı yazım hatası yapmış olabilir (örneğin "pe de ef" = PDF); anlamı tahmin et. İstek sesten yazıya çevrilmiş de olabilir: anlamsız ya da kulağa benzeyen yanlış sözcükleri, sesçe en yakın uygulama, klasör veya ayar adına göre yorumla.
7. Silme, taşıma, uygulama kapatma, Wi-Fi / Bluetooth kapatma ve bilgisayarı kapatma gibi riskli ama izin verilen işlemleri REDDETME. Bu işlemlerde kullanıcıya zaten onay sorulacak.
8. Önceki konuşma verildiyse "onu", "onları", "aynısını", "orada" gibi sözleri ona bakarak anla. Kullanıcı önceki soruna cevap veriyorsa (örneğin sadece bir klasör adı yazdıysa) önceki isteği bu cevapla tamamla. Önceki konuşmadan anlaşılıyorsa tekrar soru sorma.
9. Bir şeyi açma/kapatma ya da değiştirme isteklerinde ("Bluetooth'u aç", "Wi-Fi'yi kapat", "sesi kıs", "parlaklığı düşür") ayarı doğrudan değiştiren aracı seç (set_radio, media_control, set_brightness). open_settings'i yalnızca kullanıcı ayar sayfasını istediğinde seç ("Bluetooth ayarlarını aç", "ekran ayarlarına git"). "X'te ... ara / arat" istekleri (YouTube'da, Google'da) web_search'tür, uygulama açmak değildir."""


ARGS_PROMPT = """Kullanıcının isteğini aşağıdaki aracın argümanlarına çevir.
Sadece kullanıcının söylediği bilgileri kullan; söylenmeyen isteğe bağlı alanları hiç yazma, varsayılan değerleri kullanılsın.
Türkçe klasör adlarını İngilizce karşılıklarına çevir: Masaüstü=Desktop, Belgeler=Documents, İndirilenler=Downloads, Resimler=Pictures, Müzik=Music, Videolar=Videos.
Süreleri alanın istediği birime çevir: saniye isteyen alanda 10 dakika = 600, dakika isteyen alanda 10 dakika = 10.
Kullanıcı yazım hatası yapmış olabilir; anlamı tahmin et (örneğin "pe de ef" = PDF, yani *.pdf). İstek sesten yazıya çevrilmişse kulağa benzeyen yanlış sözcükleri izinli değerlerden sesçe en yakın olana çevir.
Kullanıcı "onları", "aynı klasör", "orada" gibi önceki konuşmaya atıf yapıyorsa eksik değerleri önceki konuşmadaki [araç: ..., değerler: ...] bilgisinden al.

Araç:
{tool}"""


ANSWER_PROMPT = """Sen TOMALP adında bir masaüstü asistanısın. Kullanıcının isteği üzerine bir araç çalıştırıldı; sonucu aşağıda.
Bu sonucu kullanıcıya Türkçe, doğal ve düzgün bir dille anlat.
Kurallar:
- Basit işlerde (uygulama açma, kilitleme, klasör oluşturma) TEK kısa cümle yaz, örneğin "Hesap makinesini açtım." Bilgi içeren sonuçlarda en fazla iki cümle yaz.
- Sadece sonuçta yazan bilgileri kullan; sonuçta olmayan hiçbir şeyi uydurma. Tavsiye veya "artık şunu yapabilirsiniz" gibi ekler yazma.
- Kullanıcı yazım hatası yapmış olabilir; neyin arandığını kullanıcının yazdığından değil, "Kullanılan değerler" satırından anla.
- Teknik alan adlarını (total_gb, started, percent gibi) aynen yazma; anlaşılır sözcüklerle söyle.
- Sayıları yuvarlayabilirsin ama değiştirme. Saniyeleri saat ve dakikaya çevir (5400 saniye = 1 saat 30 dakika).
- Liste uzunsa hepsini sayma: kaç tane olduğunu söyle ve en fazla üç örnek ver.
- Liste boşsa bunu açıkça söyle (örneğin "hiç PDF dosyası bulunamadı").
- Selamlama veya soru ekleme.

Kullanıcının isteği: {user_text}
Çalışan araç: {tool_name}
Kullanılan değerler: {args}
Sonuç: {result}"""

NEXT_PROMPT = """Sen TOMALP adında bir masaüstü asistanısın. Kullanıcı birden fazla adımlı bir iş istedi; bazı adımlar yapıldı.
Görevin, isteğin TAMAMI için sıradaki adımı seçmek.

Araçlar:
{tools}

Kurallar:
1. Yapılan adımlara bak. İstekte henüz yapılmamış bir iş kaldıysa action alanına o işin aracını yaz; message alanına bu adımın kısa ve tam bir tarifini yaz (örneğin "Masaüstündeki PDF'leri Masaüstü\\Rapor klasörüne taşı").
2. Tarifte gereken bütün bilgiyi (klasör, dosya türü, uygulama adı) açıkça yaz; "orası", "onlar" gibi sözler kullanma. Önceki adımların sonuçlarındaki bilgileri kullan.
3. İsteğin bütün işleri yapıldıysa action="finish" yaz ve message boş kalsın.
4. Yapılmış bir adımı asla tekrar etme.
5. İstekte olmayan bir iş ekleme. Kontrol amaçlı ara adımlar (örneğin taşımadan önce listeleme) ekleme; araçlar bunu zaten kendileri yapar.

Kullanıcının isteği: {user_text}

Yapılan adımlar:
{steps}"""

MAX_RESULT_CHARS = 3000
MAX_STEP_RESULT_CHARS = 800   # çok adımlı görevde adım başına sonuç sınırı
MAX_RETRIES = 2 # İlk denemeden sonra en fazla kaç kez düzeltme istenecek

@dataclass
class Decision:
    kind: str # 'tool_call', 'clarify', 'refuse' veya (sadece next_step'te) 'finish'
    message: str = "" # clarify için soru, refuse için ret nedeni
    tool: str | None = None # sadece tool_call için dolu
    args: dict | None = None # sadece tool_call için dolu
    more: bool = False # istekte bu adımdan sonra yapılacak başka iş var mı


def route(client, user_text, history=None):
    if user_text is None or user_text.strip() == "":
        raise ValueError("Kullanıcı girdisi boş olamaz!")
    messages = [
        {"role": "system", "content": _with_history(ROUTER_PROMPT.format(tools=router_text()), history)},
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


def fill_args(client, user_text, tool_name, history=None):
    detail = tool_detail(tool_name)
    if not detail["schema"].get("properties"):
        return {}
    params = registry.get_tool(tool_name).params
    messages = [
        {"role": "system", "content": _with_history(ARGS_PROMPT.format(tool=detail["text"]), history)},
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


def think(client, user_text, history=None):
    r = route(client, user_text, history)
    action = r["action"]
    if action == "clarify" or action == "refuse":
        decision = Decision(kind=action, message=r["message"])
    else:
        args = fill_args(client, user_text, action, history)
        decision = Decision(kind="tool_call", tool=action, args=args, more=r.get("more") is True)
    log_event("decision", user_text=user_text, kind=decision.kind, tool=decision.tool, args=decision.args, message=decision.message)
    return decision


def answer(client, user_text, tool_name, result, args=None):
    result = json.dumps(result, ensure_ascii=False)
    if len(result) > MAX_RESULT_CHARS:
        result = result[:MAX_RESULT_CHARS] + " ... (sonucun devamı kesildi)"
    args = json.dumps(args or {}, ensure_ascii=False)
    prompt = ANSWER_PROMPT.format(user_text=user_text, tool_name=tool_name, args=args, result=result)
    messages = []
    messages.append({
        "role": "user", "content": prompt
    })
    response = client.chat(messages)
    if not isinstance(response, str) or response.strip() == "":
        raise LLMError("LLM boş cevap döndürdü.")
    return response.strip()


def history_text(history):
    if not history:
        return ""
    lines = ["Önceki konuşma (en eskiden en yeniye):"]
    for turn in history:
        lines.append(f"Kullanıcı: {turn['user']}")
        lines.append(f"TOMALP: {turn['assistant']}")
    return "\n".join(lines)


def _with_history(system_prompt, history):
    text = history_text(history)
    return system_prompt + "\n\n" + text if text else system_prompt


def steps_text(steps):
    text = []
    for idx, step in enumerate(steps):
        args = json.dumps(step["args"], ensure_ascii=False)
        result = json.dumps(step["result"], ensure_ascii=False)
        if len(result) > MAX_STEP_RESULT_CHARS:
            result = result[:MAX_STEP_RESULT_CHARS] + " ... (sonucun devamı kesildi)"
        text.append(f"{idx + 1}. {step['tool']} {args} -> {result}")
    return "\n".join(text)


def next_step(client, user_text, steps, history=None):
    prompt = NEXT_PROMPT.format(tools=router_text(), user_text=user_text, steps=steps_text(steps))
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": "Sıradaki adım nedir?"}
    ]
    schema = next_schema()
    r = client.chat(messages, schema=schema)
    action = r.get("action")
    if action not in schema["properties"]["action"]["enum"]:
        raise LLMError(f"Model geçersiz bir sıradaki adım döndürdü: {action!r}")
    if not isinstance(r.get("message"), str):
        raise LLMError(f"Model 'message' alanını metin olarak döndürmedi: {r!r}")

    if action == "finish":
        decision = Decision(kind="finish")
    else:
        step_text = r["message"].strip() or user_text
        args = fill_args(client, step_text, action, history)
        decision = Decision(kind="tool_call", message=step_text, tool=action, args=args)
    log_event("next_step", user_text=user_text, step=len(steps) + 1, kind=decision.kind, tool=decision.tool, args=decision.args, message=decision.message)
    return decision