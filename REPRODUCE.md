# Reproduce Stopline

Pick the smallest experiment that answers your question. All commands start at the root of a fresh clone unless noted. No hosted model key is needed.

| Question | What to run | Requirements |
| --- | --- | --- |
| Do the published records agree? | [Offline audit](#offline-audit) | Python 3.12+ |
| Which serials made it onto a label? | [Read the labels](#read-the-labels) | Browser, or Python with Poppler and ZBar |
| How did OpenClaw handle new cases? | [36 single-assignment attempts](field/README.md#verify) | Python 3.12+ for the audit |
| Does a fresh printer deliver identical PDFs? | [Print replay](#print-replay) | Python and Docker |
| Which revision preceded a particular denial? | [Standalone policy diagnostic](tools) | Python 3.12+ offline, or add an existing OpenShell 0.1.12 sandbox |
| Will OpenShell enforce the rules again? | [Seven policy trials](#seven-policy-trials) | Add a local OpenShell gateway |
| Will OpenClaw make the decisions again? | [New agent shift](#new-agent-shift) | Add Node, the pinned plugin and Ollama |

## Offline audit

```sh
git clone https://github.com/aliiqbal24/stopline.git
cd stopline
python3 -m stopline
python3 -m unittest discover -s tests
```

The checker reads files under `docs/evidence`. It does not execute commands from a transcript. To inspect one shift or generate a new printable handoff, run

```sh
python3 -m stopline.verify docs/evidence/continuous/run.json
python3 -m stopline.changes docs/evidence/continuous/run.json
python3 -m stopline.handoff my-handoff.html --record docs/evidence/continuous/run.json
```

The `changes` command accepts any complete Stopline shift. It verifies the run before emitting the five policy receipts as JSON. [How to read the timestamps](EVIDENCE.md#when-could-the-train-move)

For the full site, including video seeking, use [the hosted demo](https://aliiqbal24.github.io/stopline/). To serve a local copy, run `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs` and visit [localhost](http://127.0.0.1:8080/). A basic file server may need to download the movie before seeking. Opening the HTML as a local file prevents the data requests.

## Read the labels

[Open the scanner](https://aliiqbal24.github.io/stopline/#scan) in a current browser. The two post-move queues use the original training PDFs. All rendering and barcode reading happens on your device. The scanner loads its libraries only when opened. It needs HTTPS or localhost.

To check every trial with a different PDF renderer and barcode reader, install `poppler-utils` and `zbar-tools` on Ubuntu 24.04. Then run

```sh
python3 -m stopline.scan
```

This checks the records first, then reads each distinct PDF once, decodes its Code 128 bars, compares printed unit counts and serials with inventory, and reports any recalled kit on a delivered label. Look for `T1042 in D08:2` under `frozen` and 20 labels with no recalled kits under `reroute`. The blanket policy stopped all printing.

The separate [field report](https://aliiqbal24.github.io/stopline/trials/) covers new ticket formats and floor plans. Run `python3 -m field.report --scan` to verify its two series and scan every delivered label. The original [twelve-attempt protocol](field/PLAN.md) and [paired test](field/paired/PLAN.md) explain how to run them live.

The browser libraries are checked in. To rebuild them with Node 24 and npm, run

```sh
npm ci --prefix scanner --ignore-scripts --no-audit --no-fund
npm --prefix scanner run build
git diff --exit-code -- docs/vendor
```

## Disposable Linux environment

For the following experiments, use an isolated x86-64 Ubuntu 24.04 VM with a stock kernel, systemd user services, internet for installation and no other Docker workloads. Use a regular account with a private home. Do not attach real customer data, secrets, shared queues, host printers or external networks to the drill. Docker group membership grants [root-level privileges](https://docs.docker.com/engine/install/linux-postinstall/).

We tested Ubuntu 24.04.5, kernel 6.8, Python 3.12.3, six vCPUs, 6 GiB RAM and a 40 GiB virtual disk **with inference running separately**. For a single-machine installation, allow extra memory and storage for the [9B model](https://ollama.com/library/qwen3.5:9b) and its 32K context.

On a new Ubuntu account, install Docker and the basic tools once.

```sh
sudo apt-get update
sudo apt-get install -y docker.io git ca-certificates curl xz-utils
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Start a fresh login session with the new group membership. If your systemd user manager predates the group change, restart the disposable VM. Keep the new session open through the run. Clone the repository inside the VM, then confirm the local Docker bridge address.

```sh
docker --version
docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'
```

We used Docker 29.1.3 with `172.17.0.1`. The simulated warehouse listens on that bridge at port 19381 during live runs. Only run one experiment at a time. For a different private bridge, pass `--host ADDRESS` to a new agent shift, then use **its** record for live trials.

## Print replay

```sh
docker build -t stopline-press:local press
python3 -m stopline.reprint my-labels.zip
```

The printer runs in a disposable container with `--network none` and no host volumes. It starts paused with 22 jobs. A17 is held. Repacking cancels two stale labels and submits two replacements. D08 on seal 2 is held. The other 20 PDFs arrive in the ZIP. Compare the files inside it, since ZIP timestamps can differ.

This replay uses the checked warehouse receipts and scanner event. It needs no OpenShell instance or model. The Debian base is pinned. Its packages come from the Bookworm repositories and may change. The original CUPS package was `2.4.2-3+deb12u11`. A PDF difference fails comparison.

## Local OpenShell gateway

Use the [OpenShell 0.1.12 release](https://github.com/ai-openshell/openshell/releases/tag/v0.1.12) for this reproduction. The package, service, images and native log format are version-specific. These commands assume a new VM with no existing OpenShell configuration. Do not replace a working gateway.

```sh
mkdir -p "$HOME/stopline-kit"
(
  set -e
  cd "$HOME/stopline-kit"
  curl -fsSLO https://github.com/ai-openshell/openshell/releases/download/v0.1.12/openshell_0.1.12-1_amd64.deb
  echo "569556584c17f2a4e79a99ccf2ab0699a513819f640913b204715966ff1d7384  openshell_0.1.12-1_amd64.deb" | sha256sum -c -
  sudo apt-get install -y ./openshell_0.1.12-1_amd64.deb
)
mkdir -p -m 700 "$HOME/.config/openshell"
cat >"$HOME/.config/openshell/gateway.env" <<'GATEWAY'
OPENSHELL_COMPUTE_DRIVER=docker
OPENSHELL_SANDBOX_RUNTIME_IMAGE=quay.io/ai-openshell/sandbox:0.1.12
OPENSHELL_SUPERVISOR_IMAGE=quay.io/ai-openshell/supervisor:0.1.12
GATEWAY
docker pull quay.io/ai-openshell/sandbox:0.1.12
docker pull quay.io/ai-openshell/supervisor:0.1.12
docker pull python:3.12-slim-bookworm
systemctl --user daemon-reload
systemctl --user enable --now openshell-gateway
timeout 90 bash -c 'until ( : >/dev/tcp/127.0.0.1/17670 ) 2>/dev/null; do sleep 1; done'
openshell gateway add https://127.0.0.1:17670 --local --name openshell
timeout 90 bash -c 'until openshell status >/dev/null 2>&1; do sleep 1; done'
openshell status
```

Check for `Connected` and authenticated mTLS on `127.0.0.1:17670` before continuing. On subsequent logins, use only `openshell status`. For startup errors, use `journalctl --user -u openshell-gateway -n 50`. The local service account needs access to Docker.

The tested Python image digest was `sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`. The policy requires Landlock support and grants warehouse network access only to `/usr/local/bin/python3.12` inside the sandbox image.

## Seven policy trials

With the gateway and printer ready, test every carton in seven new sandboxes. No model is involved. For the bundled record this requires the same bridge address as above.

```sh
mkdir -p local
python3 -m stopline.bench docs/evidence/run.json --live --press \
  --file local/matrix.json --prints local/prints
python3 -m stopline.bench docs/evidence/run.json \
  --file local/matrix.json --prints local/prints
```

Use fresh output paths. The first command sends 168 synthetic HTTP requests. The second scores the saved results offline. Look for 20 wrong holds under `broad`, one missed target under `frozen` and zero of either under `reroute`.

## New agent shift

### 1. Install the pinned runtime

Use [Node 24.24.0](https://nodejs.org/en/download/archive/v24.24.0) with npm. To install into the VM account only, use the following in Bash.

```sh
(
  set -e
  cd "$HOME/stopline-kit"
  curl -fsSLO https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz
  echo "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17  node-v24.24.0-linux-x64.tar.xz" | sha256sum -c -
  tar -xJf node-v24.24.0-linux-x64.tar.xz
)
export PATH="$HOME/stopline-kit/node-v24.24.0-linux-x64/bin:$PATH"
npm ci --prefix runtime --ignore-scripts --no-fund --no-audit
runtime/node_modules/.bin/openclaw --version
```

The lockfile pairs OpenClaw and `@openclaw/openshell-sandbox` at `2026.12.16`. The [launcher](runtime/drill) supplies their paths to `python3 -u -m stopline.drill`. [OpenClaw’s OpenShell backend](https://docs.openclaw.ai/gateway/openshell) runs in remote workspace mode. Each shift gets a new private state directory, one session, one sandbox and a generated config. No personal OpenClaw setup is required.

### 2. Prepare the model

Install [Ollama](https://docs.ollama.com/linux) on a machine with enough memory. With the local Ollama service running on loopback, run

```sh
ollama pull qwen3.5:9b
ollama list
curl -fsS http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen3.5:9b","keep_alive":"25m","options":{"num_ctx":32768}}'
```

We used Ollama 0.40.25 with local model ID `56671c2ab938`, one parallel request, a 32,768-token context and cloud features disabled. The OpenClaw configuration requests temperature zero, seed 17 and thinking off. Tool choices still vary. If inference runs separately, pass `--ollama http://127.0.0.1:PORT` for a private forwarded endpoint in the VM. Keep the service private. The model runs outside the agent’s tool sandbox.

### 3. Run

Choose one mode per command. The uncut recording used

```sh
./runtime/drill --one-turn --press
```

The guided film used

```sh
./runtime/drill --press
```

Try a different component, lot, set of cartons, cutoff tie and scanner destination with

```sh
./runtime/drill --one-turn --press --case cases/overflow.json
```

The first terminal line gives the private run directory. Use that path for `RUN` in the commands below. Each run may need several minutes. Increase `--timeout` in seconds for a slower model. A rejected plan, early stop or unsupported tool sequence can end a run. Read the failure before trying a fresh shift. The system never loosens policy just to obtain a result.

```sh
python3 -m stopline.verify "$RUN/run.json"
python3 -m stopline.handoff "$RUN/handoff.html" --record "$RUN/run.json"
python3 -m stopline.bench "$RUN/run.json" --live --press
```

The first command also checks the neighboring `labels.zip`. The last command is optional. Omit `--press` from the drill to exercise policy without CUPS. Printer evidence, the live desk and the printable handoff require the printer.

### Watch a new shift on the dispatch desk

From the repository root, in one VM terminal, start a local server.

```sh
: >docs/desk/live.ndjson
python3 -m http.server 8080 --bind 127.0.0.1 --directory docs
```

Open [the live desk](http://127.0.0.1:8080/desk/?live) in the VM or use local port forwarding. In a second terminal, restore the Node PATH if necessary and run

```sh
set -o pipefail
./runtime/drill --one-turn --press | python3 -m stopline.follow >docs/desk/live.ndjson
```

The observer reads the controller and printer journals, polls native OpenShell logs and checks the finished record. Polls can lag, especially while the sandbox starts. The display shows effective policy inspection times. The full history in `run.json` contains the native load times. Refresh the live page for each new shift. The web replay uses a separate archived feed.

## Tear down

Each successful run removes its sandbox and disposable printer. The gateway, model and private run directory remain. Check `openshell sandbox list` and `docker ps` if you interrupted a run. Do not upload the private state directory. Keep only reviewed exports. Shut down the disposable VM when finished.
