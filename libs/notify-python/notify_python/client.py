import time
import requests
from typing import Dict, Any, Optional


class NotifyClient:
    """
    Python SDK client for the Internal Notification Server.
    Used by backend applications to push notifications and mint frontend channel tokens.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 5.0,
        max_retries: int = 2,
    ):
        """
        Initialize the client.

        :param base_url: Base URL of the notification server (e.g. 'http://notification-service:8000')
        :param api_key: API Key generated from the admin dashboard
        :param timeout: Request timeout in seconds (default: 5.0)
        :param max_retries: Number of retries on transient 5xx/network errors (default: 2)
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.headers = {
            "X-API-Key": self.api_key,
            "Content-Type": "application/json",
        }

    def _post_with_retry(self, path: str, data: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        last_err: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                response = requests.post(
                    url, json=data, headers=self.headers, timeout=self.timeout
                )
                if response.status_code >= 500 and attempt < self.max_retries:
                    time.sleep(0.25 * (2**attempt))
                    continue
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                last_err = exc
                if attempt < self.max_retries and (
                    getattr(exc.response, "status_code", None) is None
                    or exc.response.status_code >= 500
                ):
                    time.sleep(0.25 * (2**attempt))
                    continue
                raise

        if last_err:
            raise last_err
        raise RuntimeError("Unexpected retry state")

    def send_notification(
        self,
        channel: str,
        title: str,
        body: str,
        payload: Optional[Dict[str, Any]] = None,
        recipient_id: Optional[str] = None,
        category: str = "info",
    ) -> Dict[str, Any]:
        """
        Send a notification to a specific channel (e.g. 'user_123' or 'ops-alerts').
        """
        data: Dict[str, Any] = {
            "channel": channel,
            "title": title,
            "body": body,
            "category": category,
            "payload": payload or {},
        }
        if recipient_id is not None:
            data["recipient_id"] = recipient_id
        return self._post_with_retry("/api/v1/notifications/notify", data)

    def create_channel_token(
        self,
        channel: str,
        expires_seconds: int = 3600,
    ) -> Dict[str, Any]:
        """
        Mint a short-lived JWT so a frontend user can subscribe to `channel`
        via Socket.IO and read/acknowledge their notifications.
        """
        return self._post_with_retry(
            "/api/v1/auth/channel-token",
            {"channel": channel, "expires_seconds": expires_seconds},
        )
