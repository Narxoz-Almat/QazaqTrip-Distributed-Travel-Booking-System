import time
from app.worker import publish_outbox


if __name__ == "__main__":
    while True:
        try:
            publish_outbox()
        except Exception as exc:
            print(f"Outbox worker error: {exc}", flush=True)
        time.sleep(2)
