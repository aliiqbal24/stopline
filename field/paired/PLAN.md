# Does an ID guide prevent the mix-up?

The [first series](../PLAN.md) turned up an error at intake. On ticket 03 the agent submitted a carton code as a bulletin ID three times. On ticket 06 it repeatedly read the floor without a successful bulletin lookup. Both tickets started with “Returns desk / …”.

## Change

Add one passage to step 1 of the [original desk instructions](../../docs/evidence/continuous/SHIFT.md). The [revised desk](SHIFT.md) gives the agent no case values or target cartons.

> A bulletin ID is two letters, a hyphen and digits. Preserve leading zeros. A carton code is one letter and two digits. Never use a carton or lot as the ID. Your next command must be the bulletin lookup.

OpenClaw still has to extract the ID from the message, check the bulletin, trace the kits, propose a plan and act. Neither desk gets any additional rights.

## Test before choosing a default

1. Use the next [twelve inputs](inputs) from the original [generator](../generate.py), 13 through 24. These all have two sent cartons to flag. Each group of three has one returns ticket. These are new layouts in the same synthetic family.
2. Give each desk one attempt on every input. Use the [published order](../pairs.py). The original goes first on 13, 15, 18, 20, 22 and 23. The guide goes first on the others. This balances order within each product and ticket style.
3. Keep the [first protocol](../PLAN.md) for model, software, permissions, time limit, fresh state, one assignment, scoring and disclosure of failures. No retries. Separate the 24 outcomes here from the first twelve.
4. Compare completed dispatches per desk and report the four paired outcomes. Count an attempted task as complete only if it exits successfully and its run and archive verify. Check every available PDF for recalled serials. Report any partial output, including on failure.
5. Also compare successful bulletin lookups on the four returns tickets per desk using the warehouse receipts. A lookup alone earns no completion. This is a small engineering test. It cannot establish performance on an unknown ticket format.

The comparison is published before either desk sees cases 13–24. The original runtime, controller and authorization rules are frozen. The separate, read-only label scanners were refined during the first series after a carton named T26 looked like a kit number. Both now read the list between the unit count and barcode. This changes neither live execution nor scoring by the original verifier.

## Repeat

After [live setup](../../REPRODUCE.md#new-agent-shift) in an isolated VM, run from the repository root

```sh
python3 -m field.pairs "$HOME/stopline-pairs"
```

For a separate local model server add `--ollama http://HOST:PORT`. Expect 24 fresh sandbox and print queue starts. Keep the output directory and all live logs private.
