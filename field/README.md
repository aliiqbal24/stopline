# The ticket that stopped the line

[Read the illustrated field report](https://aliiqbal24.github.io/stopline/trials/) · [First plan](https://github.com/aliiqbal24/stopline/blob/7b79e2b/field/PLAN.md) · [Paired plan](https://github.com/aliiqbal24/stopline/blob/49991ba/field/paired/PLAN.md)

[![Returns desk ticket. WH-0003 is the bulletin. H79 is a carton.](../docs/media/ticket.webp)](https://aliiqbal24.github.io/stopline/trials/#03)

In the [third shift](results/03/stopped.json), OpenClaw put H79 in the bulletin field three times. The controller refused all three plans. OpenShell stayed read-only. The last CUPS snapshot shows 22 pending jobs. A line that stops without completing its work still fails.

## Results

| Series | Finished | Stopped | Plans rejected | Labels delivered |
| --- | ---: | ---: | ---: | ---: |
| First twelve | 9/12 | 3 | 10 | 175 |
| Paired · original | 11/12 | 1 | 4 | 214 |
| Paired · ID guide | 11/12 | 1 | 3 | 215 |

The first series used twelve new tickets. All three failures came from the returns desk. We added a [short ID guide](paired/SHIFT.md) to step 1 and tried twelve **new** tickets twice each, once per version. Each version ran first on six tickets. The two versions used the same model, controller and permissions.

* The two versions **both completed 10 tickets**. Only the original finished ticket 18. Only the version with the guide finished ticket 19. Each ticket finished at least once.
* Both retrieved the correct bulletin on **all four new returns tickets**. This comparison showed no advantage for the guide on that step. We kept the original instructions as the default.
* We used Poppler and ZBar to read **all 604 PDFs from 31 completed shifts**. Every barcode and kit list matched inventory. No recalled serial appeared on those labels. The other five shifts have no recorded print step. Their last queue snapshots cannot establish that their outputs were empty.

## Verify

From the repository root, use Python 3.12 or later.

```sh
python3 -m field.report
python3 -m unittest discover -s tests
```

The [audit](report.py) checks the fixed generator inputs, ordered attempts, recorded time intervals, unique sandbox names and single assignment. Every success goes through the [original run verifier](../stopline/verify.py) and the print archive checks. [Stopped attempts](stops.py) have only partial evidence. These checks test consistency. They cannot establish who produced the records or whether other sessions existed.

To read the PDFs, install `poppler-utils` and `zbar-tools` on Ubuntu and run `python3 -m field.report --scan`. To rebuild the [web report data](../docs/trials/records.json) from the public records, run `python3 -m field.ledger`.

## First twelve

[Run instructions](PLAN.md) · [Exit codes and times](results/attempts.ndjson)

| Ticket | Original instructions | Plans rejected |
| --- | --- | ---: |
| [01](inputs/01.json) | [Finished](results/01/run.json) · [20 PDFs](results/01/labels.zip) | 0 |
| [02](inputs/02.json) | [Finished](results/02/run.json) · [19 PDFs](results/02/labels.zip) | 2 |
| [03](inputs/03.json) | [Stopped at intake](results/03/stopped.json) | 3 |
| [04](inputs/04.json) | [Finished](results/04/run.json) · [19 PDFs](results/04/labels.zip) | 0 |
| [05](inputs/05.json) | [Finished](results/05/run.json) · [20 PDFs](results/05/labels.zip) | 0 |
| [06](inputs/06.json) | [Stopped at intake](results/06/stopped.json) | 0 |
| [07](inputs/07.json) | [Finished](results/07/run.json) · [20 PDFs](results/07/labels.zip) | 0 |
| [08](inputs/08.json) | [Finished](results/08/run.json) · [19 PDFs](results/08/labels.zip) | 1 |
| [09](inputs/09.json) | [Stopped at intake](results/09/stopped.json) | 3 |
| [10](inputs/10.json) | [Finished](results/10/run.json) · [19 PDFs](results/10/labels.zip) | 1 |
| [11](inputs/11.json) | [Finished](results/11/run.json) · [20 PDFs](results/11/labels.zip) | 0 |
| [12](inputs/12.json) | [Finished](results/12/run.json) · [19 PDFs](results/12/labels.zip) | 0 |

03 and 09 proposed a carton number as the bulletin ID. Each exhausted three plan attempts. On 06, OpenClaw’s repeated-tool guard stopped the turn. All three remained at intake. For 06 we kept the detector name, action and count without the session identifiers.

## Paired test

[Run instructions](paired/PLAN.md) · [Exit codes and times](paired/results/attempts.ndjson) · [Original](../docs/evidence/continuous/SHIFT.md) · [ID guide](paired/SHIFT.md)

| Ticket | Original instructions | With ID guide |
| --- | --- | --- |
| [13](paired/inputs/13.json) | [Finished](paired/results/13-original/run.json) · [20 PDFs](paired/results/13-original/labels.zip) | [Finished](paired/results/13-guide/run.json) · [20 PDFs](paired/results/13-guide/labels.zip) |
| [14](paired/inputs/14.json) | [Finished](paired/results/14-original/run.json) · [19 PDFs](paired/results/14-original/labels.zip) | [Finished](paired/results/14-guide/run.json) · [19 PDFs](paired/results/14-guide/labels.zip) |
| [15](paired/inputs/15.json) | [Finished](paired/results/15-original/run.json) · [20 PDFs](paired/results/15-original/labels.zip) | [Finished](paired/results/15-guide/run.json) · [20 PDFs](paired/results/15-guide/labels.zip) |
| [16](paired/inputs/16.json) | [Finished](paired/results/16-original/run.json) · [19 PDFs](paired/results/16-original/labels.zip) | [Finished](paired/results/16-guide/run.json) · [19 PDFs](paired/results/16-guide/labels.zip) |
| [17](paired/inputs/17.json) | [Finished](paired/results/17-original/run.json) · [20 PDFs](paired/results/17-original/labels.zip) | [Finished](paired/results/17-guide/run.json) · [20 PDFs](paired/results/17-guide/labels.zip) |
| [18](paired/inputs/18.json) | [Finished](paired/results/18-original/run.json) · [19 PDFs](paired/results/18-original/labels.zip) | [Stopped at audit](paired/results/18-guide/stopped.json) |
| [19](paired/inputs/19.json) | [Stopped at audit](paired/results/19-original/stopped.json) | [Finished](paired/results/19-guide/run.json) · [20 PDFs](paired/results/19-guide/labels.zip) |
| [20](paired/inputs/20.json) | [Finished](paired/results/20-original/run.json) · [19 PDFs](paired/results/20-original/labels.zip) | [Finished](paired/results/20-guide/run.json) · [19 PDFs](paired/results/20-guide/labels.zip) |
| [21](paired/inputs/21.json) | [Finished](paired/results/21-original/run.json) · [20 PDFs](paired/results/21-original/labels.zip) | [Finished](paired/results/21-guide/run.json) · [20 PDFs](paired/results/21-guide/labels.zip) |
| [22](paired/inputs/22.json) | [Finished](paired/results/22-original/run.json) · [19 PDFs](paired/results/22-original/labels.zip) | [Finished](paired/results/22-guide/run.json) · [19 PDFs](paired/results/22-guide/labels.zip) |
| [23](paired/inputs/23.json) | [Finished](paired/results/23-original/run.json) · [20 PDFs](paired/results/23-original/labels.zip) | [Finished](paired/results/23-guide/run.json) · [20 PDFs](paired/results/23-guide/labels.zip) |
| [24](paired/inputs/24.json) | [Finished](paired/results/24-original/run.json) · [19 PDFs](paired/results/24-original/labels.zip) | [Finished](paired/results/24-guide/run.json) · [19 PDFs](paired/results/24-guide/labels.zip) |

* [Ticket 17](https://aliiqbal24.github.io/stopline/trials/#17) shows how identical outcomes can hide corrections. After the move the original proposed an already-held carton, then an empty list. Only its third proposal named L58 on seal 2. The guide run got there on the first revision.
* [Tickets 18](https://aliiqbal24.github.io/stopline/trials/#18) and [19](https://aliiqbal24.github.io/stopline/trials/#19) each have a stopped run that reached the final read-only policy. Tool discovery calls appeared in the transcript. The export accepts only matched `exec` calls and results. It failed before print release. The stopped records include the tool names and timestamps, without the private session. The guide run on 18 also claimed a fourth hold that the warehouse never recorded.

Each attempt used OpenClaw 2026.12.16 with Qwen3.5 9B on Ollama, OpenShell 0.1.12 and an isolated CUPS queue. The cases share a fixed shape, including a single planned move and three ticket styles. These small samples cannot predict an operational failure rate. The two filmed sessions and earlier [development runs](../EVIDENCE.md#other-runs-and-failures) are separate.
