from PySide2.QtCore import QThread, Signal
from core.chat.ChatCore import ChatCore


class ChatWorker(QThread):
    next_text_chunk = Signal(str)
    finished = Signal(str)
    emotion = Signal(str)
    error = Signal(str)

    def __init__(self, Chatcore: ChatCore, message_history):
        super().__init__()
        self.chatcore = Chatcore
        self.message_history = message_history

    def run(self):
        try:
            full_response = self.chatcore.get_response_sync(self.message_history)
            for char in full_response:
                self.next_text_chunk.emit(char)
                QThread.msleep(30)
            self.finished.emit(full_response)
            self.emotion.emit(self.chatcore.emotion)
        except Exception as e:
            import traceback
            err_msg = f"[ChatWorker错误] {str(e)}\n{traceback.format_exc()}"
            print(err_msg)
            self.error.emit(str(e))
