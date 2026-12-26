# AgyLink

AgyLink delegates one coding, review or test task at a time to the official Antigravity CLI. Experimental Linux tool for Hermes users, not a model proxy.

Give a second agent a narrow technical question without handing it your repository or chat history. AgyLink reads a brief on standard input, checks the available Gemini allowance and runs a fresh CLI session. The caller gets a JSON result to inspect, not a patch applied to its files.

## Try it

This is a Linux experiment, not a turnkey installer. The tested setup uses Python 3.14, the official `agy` 1.6.4 binary at `~/.local/bin/agy`, a merged `/usr` layout on x86-64, Bubblewrap, `xdg-dbus-proxy`, and an unlocked desktop Secret Service on the user session bus. The CLI must already be signed in and have created its credential scope marker. No Python packages are required.

```sh
python3 link.py status
printf '%s' 'Review this Python default argument: def collect(items=[]): items.append(1); return items' | python3 link.py review
```

`status` contacts the CLI for allowance, credits and model availability. The second command sends the example to Google and uses plan quota. For `implement` and `tests`, substitute a self-contained task. Input is limited to 32 KiB of UTF-8. The default is `gemini-4-carbon-medium`; select `--model gemini-4-neon-medium` only if listed. A missing allowance, nonzero purchased credit balance, unavailable model or unexpected CLI event stops the job. There is no API-key fallback or automatic retry. A quota snapshot is not a billing guarantee.

**Hermes:** use the same commands from the terminal tool in the checkout, with a 210-second outer timeout. Pass only a reviewed brief. Inspect `response` as untrusted text and verify suggestions independently under your normal approvals. This does not install a provider, alter routing or start a server.

## What the boundary does and does not protect

- Bubblewrap gives the CLI a temporary home and workspace, a cleared environment, read-only system files and the login scope marker. The host project is not mounted.
- The official CLI needs networking and can reach Secret Service through a filtered D-Bus connection. That filter is service-wide, **not limited to one credential**. Use a dedicated Linux account with no unrelated secrets. This is not an audited security sandbox.
- The CLI may advertise native tools even with an empty custom tool list. Denial rules and rejecting unexpected events are extra checks, not proof that no action occurred. Rejection cannot undo an action.
- Never submit credentials, private code, personal data or untrusted material. Pattern checks can miss sensitive data. Provider retention policies still apply.

## Verification

```sh
python3 -m unittest -v                  # offline; two integration checks skipped
AGY_LIVE=1 python3 -m unittest -v       # includes the Linux jail and account check
```

Optional: `python3 accept.py --live` spends quota on synthetic tasks and **executes generated Python** in a separate networkless Bubblewrap environment with resource limits. Inspect the harness first and run it only in a disposable environment. It is not part of normal delegation. Never use it to evaluate arbitrary user code.

Independent project, not affiliated with or endorsed by Google or Nous Research. Check the [Antigravity terms](https://antigravity.google/terms/) and [FAQ](https://antigravity.google/docs/faq/) before use. This project calls the unmodified CLI as a task worker, not as an inference endpoint.

No software license is granted at this time.
