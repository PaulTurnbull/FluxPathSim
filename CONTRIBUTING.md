# Contributing

Thank you for your interest. FluxPathSim is maintained in spare time, so please start with a **Discussion** (or an
Issue for a clear bug) before writing code, so we can agree the approach first. Pull requests that arrive without
discussion may be declined or take a long time to review; it is not a judgement on the work.

## What helps most

1. **Validation cases:** motors with published dimensions and measured or FEA results.
2. Bug reports with a design file that reproduces them.
3. Focused fixes with a test that fails before and passes after.

## Ground rules

- **Licensing of contributions.** Contributions are accepted under the Apache License 2.0 (section 5 of the
  license: what you submit is licensed on the same terms). Please add a `Signed-off-by: Your Name <email>` line to
  each commit (`git commit -s`) to certify the [Developer Certificate of Origin](https://developercertificate.org/):
  that you wrote the change or otherwise have the right to submit it under this license.
- **No confidential designs or data.** Do not submit an employer's or customer's proprietary motor design,
  datasheet or test data. Reference designs must be public, made-up or your own.
- **Decisions are recorded.** Changes to the model, inputs or file format get an entry in `DECISIONS.md`
  (the next free D-number) saying what was decided and why.
- **Old design files keep loading.** New inputs are optional with a default that reproduces earlier results; the
  design file format version changes only with a migration.

## Tests

```
pip install -e ".[dev,gui]"
python tools/impact_tests.py --run     # the tests for what you changed (tier T1), usually under 90 s
python -m pytest -q                    # the full suite, about 10-15 minutes
```

The **golden guard** (`tests/test_golden_v1.py`) fixes the results of two reference motors to 1e-9; a change that
moves them needs a decision and `python -m tools.golden_v1 --write --decision Dnn`. See `docs/DEVELOPING.md` for
the test tiers and the impact map (`tests/impact_map.toml`, which must list any new module).

## Use of AI tools

Much of this code was written by an AI model under human direction (see the README). AI-assisted contributions are
welcome on the same terms as any other: you are responsible for them, you must have reviewed and tested them, and
you sign off as above.
