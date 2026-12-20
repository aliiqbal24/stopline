# Which policy was active at the 403?

[`whichpolicy.py`](whichpolicy.py) is a read-only diagnostic for short OpenShell sessions. It fits in one file and runs with Python 3.12+ and the standard library.

A request that worked a minute ago now gets a 403. You see the same policy hash three times. Which revision preceded the denial, and when did that path disappear from the rules?

## Try it offline

From the repository root, run

```sh
python3 tools/whichpolicy.py --record tools/returns.json --routes
```

The [example](returns.json) is a separate test of a mock returns service. We allowed one approval, withdrew it, allowed a different approval and withdrew that one. After each withdrawal, we repeated the request inside the sandbox. Both received HTTP 403.

```text
OpenShell   /   returns-demo   /   observed HTTP decisions
Rev   Native load (UTC)          Hash          Allowed  Denied
v1    2026-12-20T13:24:54.646Z   76e0108a67be        1       0
v2    2026-12-20T13:25:04.628Z   aed3b44423cf        1       0
v3    2026-12-20T13:25:14.643Z   76e0108a67be        1       1   hash = v1
v4    2026-12-20T13:25:24.656Z   8f7be7b62828        1       0
v5    2026-12-20T13:25:34.668Z   76e0108a67be        1       1   hash = v1

v3  2026-12-20T13:25:15.446Z  DENIED  POST 172.17.0.1:19499/returns/47/approve
    Last listed in v2. Removed in v3.
v5  2026-12-20T13:25:35.242Z  DENIED  POST 172.17.0.1:19499/returns/91/approve
    Last listed in v4. Removed in v5.
```

The service saw five of seven requests. The export contains the five effective policy inspections and the sandbox’s load and decision events. The native decision records contain verdicts. The HTTP status came from the client.

Now try the [uncut OpenClaw shift](https://aliiqbal24.github.io/stopline/desk/#denied).

```sh
python3 tools/whichpolicy.py --record docs/evidence/continuous/run.json --routes
```

Find B04 under v3. [The dispatch receipt](https://aliiqbal24.github.io/stopline/#policy/3/uncut) also shows the controller’s clock and the scanner move.

## Read your own sandbox

Copy just [the script](https://raw.githubusercontent.com/aliiqbal24/stopline/main/tools/whichpolicy.py) to a machine with an authenticated OpenShell CLI. Inspect it first. Substitute the name of a running test sandbox in the active gateway and workspace.

```sh
python3 whichpolicy.py --sandbox my-sandbox
python3 whichpolicy.py --sandbox my-sandbox --json
```

The default report omits hosts and paths. JSON includes full hashes, literal change counts, every observed HTTP decision and both gateway and sandbox load times. Add `--routes` to see literal host, port, method and path tuples from policy documents. Those details, sandbox identifiers and hashes may be sensitive. Keep your report local.

The script calls only `sandbox get`, `policy list`, `policy get` and `logs`. It compares the identity, revision history and effective policy before and after the read. It pairs consecutive revisions with ordered `CONFIG:LOADED` events, checks every hash and groups HTTP decisions by the preceding native load. A missing load, a tie at a load boundary or a change in the observed sandbox stops the report. [OpenShell’s policy commands](https://docs.nvidia.com/openshell/dev/how-it-works/policies/manage-policies) describe effective and stored revisions.

## Limits

* Tested with OpenShell 0.1.12 on Linux. Use one stable sandbox with no restarts, sandbox-level policy, up to 50 consecutive loaded revisions and the initial load still visible in the last 5,000 log lines. Retry after log delivery settles. The tool can only count decisions it sees. It cannot detect every dropped event.
* Route comparisons cover **literal** REST allow entries with explicit enforcement, host, port, method and simple path. They ignore query strings and do not evaluate patterns, binaries, providers or other policy conditions. A removed literal is a clue. Read the native verdict for the decision. An allowed decision alone cannot prove the destination accepted a request.
* This is a reconstruction from trusted local records. For a complete Stopline evidence check, run `python3 -m stopline`. The [tests](../tests/test_whichpolicy.py) compare this independent reader with the full verifier across 436 decisions in 38 completed runs.
