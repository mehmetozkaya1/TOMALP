import threading
import time

from PySide6.QtCore import QObject, Signal, Slot

from assistant.core import Reply
from assistant.errors import LLMError


class AssistantWorker(QObject):
    ready = Signal(float)    
    warm_failed = Signal(str)       
    replied = Signal(object, float)        
    approval_requested = Signal(str, object, str)  

    def __init__(self, assistant_factory):
        super().__init__()
        self._factory = assistant_factory
        self.assistant = None
        self._approval_event = threading.Event()
        self._approval_answer = False
        self._closing = False

    def approver(self, tool_name, args, reason):
        if self._closing:
            return False
        self._approval_answer = False
        self._approval_event.clear()
        self.approval_requested.emit(tool_name, args, reason)
        self._approval_event.wait()
        return self._approval_answer is True and not self._closing

    def answer_approval(self, approved):
        self._approval_answer = approved
        self._approval_event.set()

    def close(self):
        self._closing = True
        self._approval_event.set()

    @Slot()
    def warm_up(self):
        start = time.perf_counter()
        try:
            if self.assistant is None:
                self.assistant = self._factory(self.approver)
            self.assistant.warm_up()
        except LLMError as e:
            self.warm_failed.emit(str(e))
            return
        except Exception as e:
            self.warm_failed.emit(f"{type(e).__name__}: {e}")
            return
        self.ready.emit(time.perf_counter() - start)

    @Slot(str)
    def handle(self, text):
        start = time.perf_counter()
        try:
            reply = self.assistant.handle(text)
        except Exception as e:
            reply = Reply(kind="error", message=f"Beklenmeyen hata: {type(e).__name__}: {e}")
        self.replied.emit(reply, time.perf_counter() - start)
