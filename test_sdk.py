import os
import sys

# Add libs to path to import local notify-python package
sys.path.append(os.path.join(os.path.dirname(__file__), "libs/notify-python"))

from notify_python import NotifyClient


def run_demo():
    base_url = os.getenv("NOTIFY_BASE_URL", "http://localhost:8000")
    api_key = os.getenv("NOTIFY_API_KEY", "")
    if not api_key:
        raise RuntimeError("Set NOTIFY_API_KEY in your environment before running this demo.")

    print(f"Initializing NotifyClient for {base_url}...")
    client = NotifyClient(base_url=base_url, api_key=api_key)

    print("Sending test notification to 'user_123'...")
    response = client.send_notification(
        channel="user_123",
        title="System Alert",
        body="This is a test notification sent via the Python SDK client!",
        category="info",
        payload={"alert_level": "info", "triggered_by": "demonstration_script"},
    )
    print("Notification Sent Successfully!")
    print("Response:", response)


if __name__ == "__main__":
    run_demo()
