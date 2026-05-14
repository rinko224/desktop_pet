import sys
import os
import random
import requests
from PIL import Image
from io import BytesIO
from core.util.picture_deal import picture_spilt, pil_to_pixmap
from core.config import config

BACKEND_URL = "http://127.0.0.1:8080"


class LiveSDManager:
    def __init__(self):
        self.livesd: Image = None
        self.character_id: int = None
        self.costume_id: int = None

    def get_live(self):
        return self.livesd

    def gen_live(self, costume_id: int = None):
        url = f"{BACKEND_URL}/api/live2d/{costume_id}"
        response = requests.get(url)
        response.raise_for_status()

        picture = picture_spilt(response.content)
        self.livesd = random.choice(picture)
        self.costume_id = costume_id
        self.character_id = costume_id // 1000 if costume_id else None

    def random_live(self, character_id: int = None):
        if character_id is None:
            url = f"{BACKEND_URL}/api/live2d/random"
        else:
            url = f"{BACKEND_URL}/api/live2d/random/{character_id}"

        response = requests.get(url)
        response.raise_for_status()

        picture = picture_spilt(response.content)
        self.livesd = random.choice(picture)
        self.costume_id = int(response.headers.get("X-Costume-Id", 0))
        self.character_id = int(response.headers.get("X-Character-Id", 0))


if __name__ == '__main__':
    live_sd_manager = LiveSDManager()
    live_sd_manager.random_live(20)
    live_sd_manager.livesd.show()
