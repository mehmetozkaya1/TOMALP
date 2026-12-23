import time
from dataclasses import is_dataclass, asdict
from pydantic import ValidationError

from assistant.tools import registry
from assistant.safety import classify
from assistant.logger import log_event
from assistant.errors import SecurityError
from assistant.tools.registry import RiskLevel


def _make_result(tool_name, status, result=None, error=None):
    return {
        "tool": tool_name,
        "status": status,
        "result": result,
        "error": error,
        "duration_ms": 0
    }


def _run_steps(tool_name, args, approver):
    tool = registry.get_tool(tool_name)
    if tool is None:
        return _make_result(
            tool_name,
            "error",
            error=f"'{tool_name}' adında bir araç yok. Mevcut araçlar: {', '.join(registry.TOOLS.keys())}",
        )

    try:
        validated = tool.params.model_validate(args)
    except ValidationError as e:
        return _make_result(tool_name, "error", error=str(e))
    clean_args = validated.model_dump()

    level, reason = classify(tool, clean_args)
    if level == RiskLevel.FORBIDDEN:
        log_event("rejected", tool=tool_name, args=clean_args, reason=reason)
        return _make_result(tool_name, "rejected", error=reason)

    if level == RiskLevel.APPROVAL:
        # Önizleme: Kullanıcıya neyi onayladığını SOMUT olarak göstermek için
        # (örneğin "şu 4 dosya silinecek: ..."). Önizleme hata verirse (dosya yok,
        # uygulama çalışmıyor vb.) kullanıcıya hiç sorulmadan durulur.
        if tool.preview is not None:
            try:
                preview_text = tool.preview(**clean_args)
            except SecurityError as e:
                return _make_result(tool_name, "rejected", error=str(e))
            except Exception as e:
                return _make_result(tool_name, "error", error=f"{type(e).__name__}: {e}")
            reason = f"{reason}\n{preview_text}"

        if approver is None:
            approved = False
        else:
            approved = approver(tool_name, clean_args, reason)

        if approved is not True:
            log_event("rejected", tool=tool_name, args=clean_args, reason="Kullanıcı onay vermedi.")
            return _make_result(
                tool_name,
                "rejected",
                error="Bu işlem kullanıcı onayı gerektiriyor ve onay verilmedi.",
            )

        log_event("approval", tool=tool_name, args=clean_args)

    try:
        output = tool.func(**clean_args)
    except SecurityError as e:
        return _make_result(tool_name, "rejected", None, error=str(e))
    except Exception as e:
        return _make_result(tool_name, "error", None, error=f"{type(e).__name__}: {e}")
    if is_dataclass(output):
        output = asdict(output)
    return _make_result(tool_name, "ok", result=output)


def execute(tool_name, args, approver=None):
    start_time = time.perf_counter()
    result = _run_steps(tool_name, args, approver)
    end_time = time.perf_counter()
    duration = round((end_time - start_time) * 1000)
    result["duration_ms"] = duration
    log_event("tool_call", tool=tool_name, args=args, status=result["status"], error=result["error"], duration_ms=result["duration_ms"])
    return result