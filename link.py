import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGY = Path.home() / ".local/bin/agy"
LOGIN = ".config/antigravity/credential-user-scope"
AGENT = "independent-reviewer"


def jail():
    cmd = [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--new-session",
        "--clearenv",
        "--setenv",
        "HOME",
        "/home/worker",
        "--setenv",
        "PATH",
        "/bin:/usr/bin",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--ro-bind",
        "/usr",
        "/usr",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/work",
        "--chdir",
        "/work",
    ]
    for d in ["bin", "lib", "lib64", "sbin"]:
        cmd += ["--symlink", "usr/" + d, "/" + d]
    for name in [
        "ssl/certs",
        "resolv.conf",
        "hosts",
        "nsswitch.conf",
        "passwd",
        "group",
        "localtime",
    ]:
        cmd += ["--ro-bind", "/etc/" + name, "/etc/" + name]
    return cmd + [
        "--ro-bind",
        str(AGY),
        "/agy",
        "--ro-bind",
        str(Path.home() / LOGIN),
        "/home/worker/" + LOGIN,
        "--ro-bind",
        str(ROOT / "reviewer.md"),
        "/home/worker/.gemini/config/agents/" + AGENT + ".md",
    ]


import contextlib
import select
import socket
import tempfile


@contextlib.contextmanager
def worker():
    # Only the official runtime uses Secret Service. No OAuth material in Python.
    with tempfile.TemporaryDirectory(prefix="agy-") as tmp:
        bus = tmp + "/bus"
        with contextlib.ExitStack() as stack:
            a, b = [stack.enter_context(x) for x in socket.socketpair()]
            p = subprocess.Popen(
                [
                    "/usr/bin/xdg-dbus-proxy",
                    "--fd=" + str(b.fileno()),
                    f"unix:path=/run/user/{os.getuid()}/bus",
                    bus,
                    "--filter",
                    "--talk=org.freedesktop.secrets",
                ],
                env={},
                pass_fds=(b.fileno(),),
                stderr=subprocess.DEVNULL,
            )
            b.close()
            try:
                if not select.select([a], [], [], 3)[0] or not a.recv(1):
                    raise RuntimeError("keyring proxy unavailable")
                yield jail() + [
                    "--ro-bind",
                    bus,
                    "/run/bus",
                    "--setenv",
                    "DBUS_SESSION_BUS_ADDRESS",
                    "unix:path=/run/bus",
                ]
            finally:
                a.close()
                if p.poll() is None:
                    p.terminate()
                p.wait()


SECRET = re.compile(
    r'(?i)bearer\s+|(?:password|secret|token|api[_-]?key)["\x27]?\s*[:=]|-----BEGIN .*PRIVATE KEY|AIza[\w-]{20}|sk-[\w-]{15}|gh[pousr]_|ya29\.|[\w.+-]+@[\w.-]+\.\w+|@[/~.]|/home/|/root/|[\x00-\x08\x0b-\x1f]'
)


def brief(text):
    if not text.strip() or len(text.encode()) > 32768 or SECRET.search(text):
        raise ValueError("empty, oversized or sensitive brief")
    return text


def allowance(text):
    result = {}
    for window, label in [("weekly", "Weekly"), ("five_hour", "Five Hour")]:
        rows = [
            line.split("\t")
            for line in text.splitlines()
            if line.startswith("Gemini Models\t" + label + " Limit Remaining\t")
        ]
        if len(rows) != 1 or not re.fullmatch(r"(?:[1-9]\d?|100)%", rows[0][2]):
            raise RuntimeError("Gemini quota unavailable or exhausted")
        result[window] = int(rows[0][2][:-1])
    return result


MODELS = ("gemini-4-carbon-medium", "gemini-4-neon-medium")
DENY = {
    "permissions": {
        "deny": [
            k + "(*)"
            for k in (
                "command",
                "read_file",
                "write_file",
                "read_url",
                "execute_url",
                "download_url",
                "mcp",
            )
        ]
    }
}


def check(cmd):
    def query(*args):
        p = subprocess.run(
            cmd + ["/agy", *args],
            check=False,
            input=b"",
            capture_output=True,
            timeout=20,
        )
        if p.returncode:
            raise RuntimeError("CLI account check failed")
        return p.stdout.decode()

    quota = allowance(query("-p", "/usage"))
    if not re.search(r"(?m)^Remaining credits\t0$", query("-p", "/credits")):
        raise RuntimeError("credit status changed; review overage settings")
    names = [row.split("\t")[0] for row in query("models").splitlines()]
    return {"remaining": quota, "models": [m for m in MODELS if names.count(m) == 1]}


import fcntl


def verify_init(d, model):
    cfg = d.get("init", {})
    if (
        d.get("event") != "init"
        or not d.get("conversation_id")
        or cfg.get("agent") != AGENT
        or cfg.get("cwd") != "/work"
        or cfg.get("model") != model
        or cfg.get("permission_mode") != "request-review"
    ):
        raise RuntimeError("unexpected agent or settings")


def events(command, task, model, limit=125):
    deadline = time.monotonic() + limit
    data = json.dumps({"event": "user", "message": {"content": task}}).encode() + b"\n"
    buf = b""
    total = 0
    with subprocess.Popen(
        command,
        env={},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as p:
        try:
            os.set_blocking(p.stdin.fileno(), False)
            started = False
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                r, w, _ = select.select(
                    [p.stdout], [p.stdin] if started and data else [], [], left
                )
                if w:
                    data = data[os.write(p.stdin.fileno(), data) :]
                    if not data:
                        p.stdin.close()
                if not r:
                    continue
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > 4194304:
                    raise RuntimeError("output limit")
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    d = json.loads(line)
                    if not started:
                        verify_init(d, model)
                        started = True
                    yield d
            if (
                data
                or buf.strip()
                or p.wait(timeout=max(0, deadline - time.monotonic()))
            ):
                raise RuntimeError("incomplete run")
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()


def decode(records, model):
    cid = answer = None
    seen = False
    for d in records:
        if cid is None:
            verify_init(d, model)
            cid = d["conversation_id"]
            continue
        k = d["event"]
        item = d[k]
        if answer or item.get("conversation_id") != cid:
            raise RuntimeError("unexpected session")
        if k == "step_update" and item.get("step_type") in (
            "user_input",
            "agent_response",
        ):
            seen |= item["step_type"] == "agent_response"
        elif (
            k == "result"
            and seen
            and item.get("status") == "SUCCESS"
            and item.get("num_turns") == 1
        ):
            text = item["response"].strip()
            if not text or len(text.encode()) > 65536 or SECRET.search(text):
                raise RuntimeError("empty or sensitive response")
            answer = {"agent": AGENT, "model": model, "session": cid, "response": text}
        else:
            raise RuntimeError("non-text step or failed turn")
    if not answer:
        raise RuntimeError("missing result")
    return answer


def main():
    parser = argparse.ArgumentParser(
        description="Run a bounded independent Antigravity assignment. Sanitized text on stdin only."
    )
    parser.add_argument("job", choices=["status", "review", "implement", "tests"])
    parser.add_argument("--model", choices=MODELS, default=MODELS[0])
    args = parser.parse_args()
    if args.job != "status":
        task = brief(sys.stdin.buffer.read(32769).decode())
    with open(__file__, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with worker() as cmd:
            status = check(cmd)
            if args.job == "status":
                return status
            if args.model not in status["models"]:
                raise RuntimeError("model not available")
            command = cmd + [
                "/agy",
                "--no-server",
                "--settings",
                json.dumps(DENY),
                "--agent",
                AGENT,
                "--model",
                args.model,
                "--disable-slash-commands",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--print-timeout",
                "110s",
            ]
            with contextlib.closing(
                events(command, "Assignment: " + args.job + "\n" + task, args.model)
            ) as stream:
                return dict(
                    decode(stream, args.model), remaining_before=status["remaining"]
                )


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        print(json.dumps(main()))
    except (TimeoutError, subprocess.TimeoutExpired):
        sys.exit("Worker timeout; no automatic retry")
    except BlockingIOError:
        sys.exit("Worker busy")
    except RuntimeError as exc:
        sys.exit(str(exc))
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        KeyboardInterrupt,
    ):
        sys.exit("Rejected brief, invalid CLI data or interrupted worker")
