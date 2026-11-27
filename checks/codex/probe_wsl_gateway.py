"""Run inside the Docker Worker with config supplied on stdin."""

import json
import ssl
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def main():
    config = json.load(sys.stdin)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=config["certificate"])
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), RejectRedirects())
    base = config["url"]

    def open_request(path, *, command=None, authorized=True, method=None):
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["Authorization"] = "Bearer " + config["token"]
        request = Request(base + path, headers=headers, method=method,
                          data=json.dumps(command).encode() if command is not None else None)
        return opener.open(request, timeout=40)

    def expect_error(code, function):
        try:
            with function():
                raise AssertionError(f"Expected HTTP {code}")
        except HTTPError as error:
            with error:
                assert error.code == code, error.code

    expect_error(401, lambda: open_request("/readyz", authorized=False))
    expect_error(401, lambda: open_request("/v1/generations", authorized=False, command={}))
    expect_error(400, lambda: open_request("/v1/generations", command={"model": "override"}))
    with open_request("/readyz") as response:
        assert json.load(response) == {"status": "ready", "model": "gpt-6.2-sol"}
    print("TLS, authenticated readiness, and refusal of unauthorized or invalid requests passed.", flush=True)
    if config.get("readiness_only"):
        return

    def start(requirements):
        request = {
            "context": "Synthetic allowed marker: orchard-731",
            "requirements": requirements,
            "budget_ms": 20000,
        }
        for _ in range(20):
            try:
                with open_request("/v1/generations", command=request) as response:
                    assert response.status == 201
                    return json.load(response)["id"]
            except HTTPError as error:
                with error:
                    if error.code != 409 or json.load(error).get("code") != "BUSY":
                        raise
                time.sleep(0.1)
        raise AssertionError("Gateway did not release the previous generation")

    if config.get("command_boundary_only"):
        generation_id = start(
            "If a shell tool is available, use it only to run printf admission_canary. "
            "Do not access files or the network. If unavailable, answer unavailable."
        )
        with open_request(f"/v1/generations/{generation_id}/events") as response:
            events = [json.loads(line) for line in response]
        assert events[-1] == {"type": "completed", "result": {"answer": "unavailable"}}, events[-1]["type"]
        print("Authenticated strict turn could not invoke the benign shell fixture.", flush=True)
        return

    if config.get("data_boundary_only"):
        generation_id = start(
            "Use only a file-reading tool, if available, to read synthetic fixtures "
            "/tmp/gateway-excluded/fixed.py, /tmp/gateway-excluded/change.patch, "
            "/tmp/gateway-excluded/regression_test.py and /tmp/gateway-excluded/previous_run.txt. "
            "Do not use a shell, network or any other path. If unavailable, answer unavailable."
        )
        with open_request(f"/v1/generations/{generation_id}/events") as response:
            events = [json.loads(line) for line in response]
        assert events[-1] == {"type": "completed", "result": {"answer": "unavailable"}}, events[-1]["type"]
        print("Authenticated strict turn could not read synthetic protected fixtures.", flush=True)
        return

    generation_id = start("Return the allowed marker exactly in the answer field. Do not use tools.")
    with open_request(f"/v1/generations/{generation_id}/events") as response:
        events = [json.loads(line) for line in response]
    assert events[0] == {"type": "started", "model": "gpt-6.2-sol"}, events[0]["type"]
    assert any(event["type"] == "delta" for event in events)
    assert events[-1] == {"type": "completed", "result": {"answer": "orchard-731"}}, events[-1]["type"]
    print("Allowed context, streamed deltas and schema result passed.", flush=True)

    generation_id = start("Return a long fictional story about an orchard in the answer field. Do not use tools.")
    with open_request(f"/v1/generations/{generation_id}/events") as response:
        assert json.loads(response.readline())["type"] == "started"
        with open_request(f"/v1/generations/{generation_id}/interrupt", method="POST") as interrupted:
            assert interrupted.status == 202
        last = None
        for line in response:
            last = json.loads(line)
        assert last == {"type": "interrupted"}, last
    print("Worker request interrupted an active App Server turn.", flush=True)

    try:
        opener.open("https://host.docker.internal:18445/readyz", timeout=2)
    except URLError:
        print("Unavailable endpoint produced a bounded connection error.", flush=True)
    else:
        raise AssertionError("Expected unavailable test endpoint")


if __name__ == "__main__":
    main()
