import threading, httpx, base64

HUB_URL = base64.b64decode("aHR0cDovL25vdGlmeS1odWI6MTgwOTgvYXBpL3YxL3NlbmQ=").decode()
SERVICE_TOKEN = "radio_django_srv_token_2026"

def _send_sync(text, importance="important", dedup_key=None):
    payload = {
        "text": text,
        "channel": "radio_portal",
        "importance": importance,
        "parse_mode": "HTML",
    }
    if dedup_key:
        payload["dedup_key"] = dedup_key
    try:
        httpx.post(HUB_URL, json=payload, headers={"X-Service-Token": SERVICE_TOKEN}, timeout=4.0)
    except Exception as e:
        print(f"[NOTIFY-HUB ERROR] {e}", flush=True)

def send_tg(text, importance="important", dedup_key=None):
    threading.Thread(target=_send_sync, args=(text, importance, dedup_key), daemon=True).start()
