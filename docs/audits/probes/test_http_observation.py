"""Non-exhaustive ingress observations; closes every audit connection."""
import json
import socket
import time
import httpx


def test_early_denials_skip_correlation_and_security_headers():
    with httpx.Client(base_url="http://api:8000", timeout=10) as c:
        origin = c.get("/api/v1/health", headers={"Origin": "https://audit.invalid"})
        size = c.post("/api/v1/ingest/logs", content=b"x"*(6*1024*1024+1))
    assert origin.status_code == 403 and size.status_code == 413
    assert "x-correlation-id" not in origin.headers and "x-correlation-id" not in size.headers
    assert "x-content-type-options" not in origin.headers and "x-content-type-options" not in size.headers
    print(json.dumps({"probe":"early_denials", "codes":[403,413], "correlation_header":False, "nosniff_header":False}))


def test_partial_unauthenticated_bodies_remain_open():
    sockets = []
    try:
        for _ in range(24):
            connection = socket.create_connection(("api",8000), timeout=3)
            connection.sendall(b"POST /api/v1/ingest/logs HTTP/1.1\r\nHost: api\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n{")
            connection.settimeout(0.02)
            sockets.append(connection)
        time.sleep(5)
        pending = 0
        for connection in sockets:
            try:
                reply = connection.recv(1)
                assert reply == b"", "unexpected response; inspect ingress behavior"
            except socket.timeout:
                pending += 1
        assert pending == 24
        with httpx.Client(base_url="http://api:8000", timeout=5) as client:
            assert client.get("/api/v1/health").status_code == 200
        print(json.dumps({"probe":"partial_bodies", "unauthenticated_open_connections":pending, "wait_seconds":5, "health":200, "outage_demonstrated":False}))
    finally:
        for connection in sockets:
            connection.close()
