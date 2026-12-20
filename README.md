<!-- banner:start -->
<p align="center"><img src="docs/images/banner.png" alt="synth-diff" width="100%"></p>
<!-- banner:end -->

# synth-diff

`synth-diff` is a zero-dependency Python CLI that aggregates **Area (`util-budget`)**, **Timing (`sta-digest`)**, and **Power (`pwr-budget`)** reports into unified PPA regression diffs, multi-version trend tables, Pareto dominance checks, and standalone HTML dashboards.

### Quick start

```sh
git clone https://github.com/Ian684/synth-diff.git
cd synth-diff

python -m synth_diff diff examples/v1_baseline.json examples/v2_pipelined.json --strict
python -m synth_diff diff examples/v1_baseline.json examples/v3_unrolled_bloat.json --strict
python -m synth_diff trend examples/v1_baseline.json examples/v2_pipelined.json examples/v3_unrolled_bloat.json --html ppa_trend.html
```

## Development

Requires Python 3.10+; zero external dependencies.

```sh
python -m unittest discover -s tests -v
python -m compileall -q synth_diff tests
```

## License

Copyright © 2026 Ian684. Licensed under the MIT License; see [LICENSE](LICENSE).
