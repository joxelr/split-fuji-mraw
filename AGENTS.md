# split-fuji-mraw

Splits a Fujifilm Multiple-RAW `.RAF` file into one RAF per image. Python package `split_fuji_mraw` in `src/`.
The README has the usage and `docs/raf-format.md` has the file layout, which is the reference for the code.

## Commands

- Tests: `python3 -m unittest discover -s tests`
- Types: `uv run pyright` (strict, `src` and `web/web_split.py`)
- Format: `uvx ruff format src web/web_split.py` (settings in `pyproject.toml`; ruff is not a dependency)
- Run: `uv run split-fuji-mraw samples/DSCF0001.RAF -o out`. `python src/split_fuji_mraw` does not work, because
  of the relative imports; use `python -m split_fuji_mraw` with `PYTHONPATH=src`.
- Web page: `tools/build_web.sh` writes `web/split_fuji_mraw.whl`, then `python3 -m http.server -d web`. The page runs the
  package with Pyodide. Keep the JavaScript to passing data; the logic stays in Python, where it is tested.
- If `uv` complains about the environment, the shell's `VIRTUAL_ENV` may point at a stale `.venv`: use `env -u VIRTUAL_ENV uv ...`

## Rules

- No runtime dependencies. pyright is a development dependency and nothing else is.
- Python 3.13 or later. New code is fully annotated and passes pyright in strict mode.
- Tests first: write the test, see it fail for the right reason, then write the code.
- The shared test builders are in `tests/support.py`. The tests build RAF files in memory and never need a sample.
- Before committing a change to the code, split `samples/DSCF0001.RAF` and check that the output files are
  byte-identical to what the previous version wrote, unless the change is meant to alter them.
- Comments and docstrings are plain and short. Say why, not what.

## Workflow

- One branch for each change. Commit, push and open the pull request only when asked.
- Never commit anything in `samples/` or `out/`, or any RAF file. They are large, and they hold the photo itself (the preview JPEG) and the camera's metadata.
  Both folders and all RAF files are ignored by Git.
- Do not guess about the file format. The notes are from one X100VI file, so check against the sample and say so
  when something is only an observation.
