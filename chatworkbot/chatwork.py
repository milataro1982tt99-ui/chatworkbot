import requests

API_BASE = "https://api.chatwork.com/v2"


class ChatworkClient:
    def __init__(self, token: str, base_url: str = API_BASE, timeout: float = 30):
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def post_message(self, room_id: str, body: str) -> str:
        resp = requests.post(
            f"{self.base_url}/rooms/{room_id}/messages",
            headers={"X-ChatWorkToken": self.token},
            data={"body": body},
            timeout=self.timeout,
        )
        if not resp.ok:
            raise RuntimeError(f"Chatwork API error {resp.status_code}: {resp.text}")
        return str(resp.json()["message_id"])
