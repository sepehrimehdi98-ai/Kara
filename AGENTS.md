# Engineering instructions

Use Python 3.12, uv, FastAPI and PostgreSQL. Run `uv sync --locked`,
`uv run ruff check .` and `uv run pytest` before reporting completion.
Use the isolated checkout. Keep tenant filtering explicit and test PostgreSQL
policies using application credentials. Use synthetic data for verification.
Keep money in Decimal. Require explicit permission before live AI data transfer,
paid infrastructure or public deployment. The final frontend awaits approved
Figma source. Record verified outcomes and open gates in the engineering reports.
