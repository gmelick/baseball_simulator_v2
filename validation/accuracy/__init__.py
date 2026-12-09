"""The sim-vs-closing-line accuracy comparison, and the tools that read its reports.

:mod:`validation.accuracy.accuracy_comparison` is the command line
(``python -m validation.accuracy.accuracy_comparison``). It runs these stages:

* :mod:`validation.accuracy.selection` — which games a run scores, and the
  frozen inputs it scores them with;
* :mod:`validation.accuracy.replay` — each game's replay and scoring, in one
  process or over a pool of worker processes;
* :mod:`validation.accuracy.pricing` — the closing prices: the graded book's
  row, the best price a bettor could take, and the margin that prices a
  one-sided bet;
* :mod:`validation.accuracy.grading` — what really happened, and one accuracy
  record per priced market;
* :mod:`validation.accuracy.report` — the accuracy table;
* :mod:`validation.accuracy.hypothetical_return` — the opt-in dollar-return table.

:mod:`validation.accuracy.records` holds the record the stages pass along and
the market vocabulary. :mod:`validation.accuracy.confidence` holds the
statistics both tables share. The stages that log use the logger
``"accuracy_comparison"``. The stages import each other by relative import.

Three tools read the comparison's JSON reports.
:mod:`validation.accuracy.pair_accuracy` pairs two reports of one game list.
:mod:`validation.accuracy.market_skill` prints the per-market skill table.
:mod:`validation.accuracy.calibrate_markets` fits the per-market calibration maps.
"""
