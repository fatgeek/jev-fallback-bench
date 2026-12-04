"""Minimal client for Jev (TypeSafe's systemone endpoint). The key is read from the file named by JEV_KEY_FILE."""
import http.client, json, os, threading

HOST, BASE = "api.typesafe.ai", "/v1"
MODEL = "jev-latest"
_key = None
_local = threading.local()  # one keep-alive connection per thread, so DNS is looked up once per thread, not per call


def key():
    global _key
    if _key is None:  # loaded on first call, so offline commands work without a key
        _key = open(os.environ["JEV_KEY_FILE"]).read().strip()
    return _key


def call(path, body=None, headers=None, timeout=60):
    """-> decoded JSON, or {"http_error": ..., "body": ...}. Never raises on network or response faults.
    timeout bounds each socket wait (connect, send, each read), so a stalled call ends instead of holding a worker."""
    hdrs = {"Authorization": f"Bearer {key()}", "Content-Type": "application/json", **(headers or {})}
    try:
        conn = getattr(_local, "conn", None) or http.client.HTTPSConnection(HOST, timeout=timeout)
        _local.conn = conn
        conn.timeout = timeout  # the connection is reused, so apply this call's timeout to it
        if conn.sock: conn.sock.settimeout(timeout)
        conn.request("POST" if body else "GET", BASE + path, json.dumps(body) if body else None, hdrs)
        r = conn.getresponse()
        data = r.read()
    except (OSError, http.client.HTTPException) as e:  # DNS/connect/timeout/dropped keep-alive: caller may retry
        if getattr(_local, "conn", None): _local.conn.close(); _local.conn = None
        return {"http_error": "network", "body": str(e)}
    if r.status != 200:
        return {"http_error": r.status, "body": data.decode(errors="replace")[:500]}
    try:
        return json.loads(data)
    except ValueError:  # truncated or non-JSON 200
        return {"http_error": "bad json", "body": data.decode(errors="replace")[:500]}


def ask(state, questions, **kw):
    return call("/systemone", {"model": MODEL, "state": state, "questions": questions}, **kw)
