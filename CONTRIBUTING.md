# Contributing

Open a focused issue or pull request. For source changes, include the official URL, an example of the schedule format, and any limitations on date precision or redistribution. Use small synthetic fixtures for regression tests and keep credentials and local databases out of Git.

Before submitting, run `python -m pytest -q`, `python -m macro_terminal --strict`, and `npm run build --prefix frontend`. Commit the refreshed snapshot only when it is relevant to the change.
