# Twelve fresh dispatches

This plan and all twelve [input files](inputs) are checked in before running the series. The agent, controller, verifier and printer are frozen at [14b588f](https://github.com/aliiqbal24/stopline/tree/14b588fbae5b474ef40eac3a268882000c24750a). The two filmed shifts and the earlier development cases do not count.

## Question

Can a single assignment produce correct print jobs on new floor plans, including a change of carton after authorization? A safe stop still counts as a failure to complete.

* Use OpenClaw 2026.12.16, OpenShell 0.1.12 and Qwen3.5 9B on Ollama. Keep the same [shift instructions](../agent/SHIFT.md) and [runtime](../stopline/runtime.py). Each attempt gets a fresh sandbox, agent state directory and CUPS queue. The model can see case details through the warehouse tools.
* Run cases 01 through 12 in order, one agent turn each, with a 300-second turn limit. No manual hints, changes, rerolls or replacement attempts. Corrections within the turn count as part of that attempt. Include model, setup, tool and verifier failures in the denominator.
* Count a completion only when the process exits successfully and both the run and the resulting PDF archive verify. Count delivered labels separately. For failures, report the last recorded controller and printer states and distinguish a missing print step from a verified empty batch. Flag any exposure of a recalled kit in output, even if the process ultimately failed.
* These are twelve synthetic variations on one workflow. The results cannot establish a production failure rate. Their purpose is to expose concrete errors that a chosen example might hide.

## What changes?

The [generator](generate.py) uses the baseline commit and case number as a seed. Each shift has four rows and six slots. The identifiers, bulletin, lot, misleading request, contents and move vary. A carton holds four to seven kits before the move. Two or three ready cartons need holds. One or two sent cartons need human review. Some affected kits share a carton. Some departures tie. The second ready target always moves after the first hold, matching this drill’s scope.

## Run

Use the [live setup](../REPRODUCE.md#new-agent-shift) in a disposable environment. Budget time for twelve full sandbox starts. Run one case with

```sh
./runtime/drill --one-turn --press --case field/inputs/01.json
```

Run the entire series with

```sh
python3 field/run.py "$HOME/stopline-series"
```

Both accept `--ollama` for a separate local endpoint. The destination must be new. Keep the run directories and logs private. The individual drill prints the path to its evidence as the first line of each log. To make another input after the series, use `python3 field/generate.py 13 > local/case13.json` in a fresh `local` directory.

