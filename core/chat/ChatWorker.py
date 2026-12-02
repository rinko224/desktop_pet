from PySide2.QtCore import QThread, Signal
from core.chat.ChatCore import ChatCore


class ChatWorker(QThread):
    next_text_chunk = Signal(str)
    finished = Signal(str)
    emotion = Signal(str)
    error = Signal(str)
    status = Signal(str)

    def __init__(self, Chatcore: ChatCore, message_history):
        super().__init__()
        self.chatcore = Chatcore
        self.message_history = list(message_history)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            full_response = self.chatcore.get_response_sync(self.message_history)
            if self._cancelled:
                return
            for char in full_response:
                if self._cancelled:
                    return
                self.next_text_chunk.emit(char)
                QThread.msleep(30)
            if not self._cancelled:
                self.finished.emit(full_response)
                self.emotion.emit(self.chatcore.emotion)
        except Exception as e:
            if self._cancelled:
                return
            import traceback
            err_msg = f"[ChatWorker错误] {str(e)}\n{traceback.format_exc()}"
            print(err_msg)
            self.error.emit(str(e))
