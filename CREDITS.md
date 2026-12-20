# Credits and disclosure

Stopline was created for the December 2026 OpenClaw Challenge. The original case, controller, warehouse, printer integration, recordings, website and film were built during the entry period. No existing entrant project or footage was used.

**AI disclosure.** The entrant set the brief and delegated the design and execution to OpenAI Codex. Codex developed the concept, wrote and tested the software, produced the film and demo, and drafted the submission. The agent in the recordings is a separate, local OpenClaw agent. Its tool calls and mistakes are included in the evidence.

## Runtime

* [OpenClaw](https://github.com/openclaw/openclaw) and [its OpenShell sandbox plugin](https://docs.openclaw.ai/gateway/openshell), version 2026.12.16. The [npm lockfile](runtime/package-lock.json) lists the runtime dependencies.
* [NVIDIA OpenShell](https://github.com/ai-openshell/openshell/releases/tag/v0.1.12), version 0.1.12. The gateway, supervisor and sandbox images enforce the policies. [Docker](https://www.docker.com/) runs the isolated workloads.
* [Ollama](https://ollama.com/) served [Qwen3.5 9B](https://ollama.com/library/qwen3.5:9b) on local hardware. No paid inference service, carrier, real customer list or cloud credential is required.
* The [printer image](press/Dockerfile) uses Debian Bookworm, [OpenPrinting CUPS](https://github.com/OpenPrinting/cups), [pycups](https://github.com/OpenPrinting/pycups) and [ReportLab](https://www.reportlab.com/opensource/). The host controller and offline verifier use the Python standard library.

## Film, interface and sound

* The miniature train, mechanism, warehouse, mail, printer and title artwork were created for Stopline. The film uses original [Blender](https://www.blender.org/) animation, typography, browser footage and visualizations of the published runs. The uncut companion records the dispatch display from a separate shift. [The Mail Car](docs/media/board.txt), a 24-second animated short, draws its split-flap display from [that shift’s data](docs/evidence/continuous/run.json).
* The narrator is a synthetic voice designed for this production with Qwen3-TTS [VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) and [Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base).
* The two original scores, *The Switchman’s Waltz* and *The Mail Car*, use instrument samples from [Versilian Studios Chamber Orchestra 2, Community Edition](https://github.com/sgossner/VSCO-2-CE), released under [CC0](https://github.com/sgossner/VSCO-2-CE/blob/master/LICENSE). The sound effects and mixes were made for Stopline.
* Production and review tools included NumPy, SciPy, SoundFile, Playwright, Chromium, FFmpeg, gifski, Poppler, axe-core and VMAF. The website uses plain HTML, CSS, JavaScript and local fonts.
* The browser scanner uses [PDF.js](https://github.com/mozilla/pdf.js) ([license](docs/vendor/PDFjs-LICENSE.txt)) and a bundled Code 128 subset of [ZXing](https://github.com/zxing-js/library) ([license](docs/vendor/ZXing-LICENSE.txt)), including [ts-custom-error](docs/vendor/ts-custom-error-LICENSE.txt). [The build script](scanner/build.mjs) uses esbuild. The optional second reader calls [Poppler](https://poppler.freedesktop.org/) and [ZBar](https://github.com/mchehab/zbar).
* Typefaces are licensed under the SIL Open Font License 1.1. The distributed files include notices for [Barlow Condensed](docs/fonts/barlowcondensed-LICENSE.txt), [IBM Plex Mono](docs/fonts/ibmplexmono-LICENSE.txt), [Manrope](docs/fonts/manrope-LICENSE.txt) and the [printer font](press/OFL.txt). The film also uses [Caveat](https://github.com/google/fonts/tree/main/ofl/caveat).

The repository is public for inspection and reproduction of the challenge entry. Third-party projects, fonts, models and samples retain their own terms. The names of the tools and the award identify the technologies and competition. They do not imply endorsement.
