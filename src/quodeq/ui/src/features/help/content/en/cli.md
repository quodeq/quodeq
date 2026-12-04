## Command Line

The dashboard is one subcommand of the `quodeq` CLI. The rest run headless: scripted evaluations, pull-request reviews, and machine-readable exports.

### Commands

| Key | Value |
| --- | --- |
| quodeq | Launch the dashboard. Same as `quodeq dashboard`. If one is already running, it focuses the existing window instead of starting a second server. Once the window is open the terminal is yours again; `--foreground` keeps it attached. `--browser` opens it in your browser instead of the window. Typing the address by hand does not open the app: the local server only answers the window or browser tab quodeq opened. |
| quodeq status | Show whether the window and its API are running, and which evaluations are in progress. It exits with 0 while the window or its API runs and with 3 when neither does, so a script can test it. |
| quodeq stop | Close the window and stop its API, also when the window no longer responds. Running evaluations keep going. |
| quodeq restart | Stop the window and its API, then open Quodeq again. Running evaluations keep going. The Restart now button after an in-app upgrade runs this. |
| quodeq upgrade | Upgrade quodeq with the tool you installed it with: pipx, uv, Homebrew, or the pip of the Python it runs from. `--dry-run` prints the command without running it. The desktop app updates from its own download instead. |
| quodeq evaluate &lt;repo&gt; | Run an evaluation without the UI. Takes a path or URL. |
| quodeq review | Evaluate your current branch and post the findings as a GitHub pull request review. |
| quodeq export sarif | Convert a finished evaluation to a SARIF file. |
| quodeq ci report | Post evaluation results on a GitHub pull request from inside a CI pipeline. |

### Evaluate flags worth knowing

- `--dimensions` a comma-separated subset instead of all dimensions.
- `--branch` and `--scope` analyze a branch (via a temporary worktree) or a subdirectory.
- `--time-limit` total seconds for the run; 0 means unlimited. quodeq scores whatever finished in time.
- `--require-complete` exit with 5 when the run leaves any file unread: cut by the time limit, files that failed, or dimensions not reached. For pipelines and experiments that must not accept a partial run. Files the provider can never send (over the size cap) are listed as excluded in the coverage line and do not count as unread. `QUODEQ_REQUIRE_COMPLETE=1` does the same.
- `--clean-scan` ignore cached findings and re-analyze every file.
- `--evidence-only` collect findings but skip scoring.
- `--diff-from <ref>` analyze only the files changed since a git ref. Evidence only, no scores: grading part of a codebase would mislead.
- `--output <dir>` write the run somewhere other than `~/.quodeq/evaluations`.
- `--dry-run` walk the whole run without calling a model and print the settings it resolved (provider, model, effort, temperature and where each came from): the last line of its output is one JSON object with those settings and the path of their `settings.json`. It evaluates nothing, so it never shows up in History or the scores. Its run folder goes to `~/.quodeq/dry-runs`, whatever `--output` says, and only the last 10 dry runs of each project are kept there.
- `--research` for experiments, see *Research runs* below.

### Research runs

`--research` makes every run of an experiment the same way, with one flag instead of several set by hand.

- It implies `--clean-scan`, `--require-complete` and `--exclusive`. Exclusive only applies on a local model server: cloud APIs and the CLI providers are not queued.
- It sets no time limit. A `--time-limit` you give is still honoured; `QUODEQ_TIME_LIMIT` is not.
- It sets no cap on one dimension's time when the dimension runs as a single agent (otherwise 30 minutes, `QUODEQ_DEFAULT_MAX_DURATION`). A `--max-duration` you give is still honoured; `QUODEQ_MAX_DURATION` and `QUODEQ_DEFAULT_MAX_DURATION` are not. The value is recorded in `settings.json` as `max_duration_s` (`null` means no cap).
- An answer cut off by the output budget is recorded as a failure for its files, like any other failed call. It is not sent again in smaller pieces or with thinking allowed, and the run never turns a model's thinking on part way through.
- Files failing in a row never stop it. It goes through every file and counts the failures; with `--require-complete`, a run with failed files exits with 5. It stops early only when the model server does not answer: `QUODEQ_FAILURE_STREAK` files (5 by default) in a row whose call got no answer (connection refused or reset, the server not found, a timeout, or a server error 5xx) while no file of the run has been analysed yet. A cut answer or a refused request (4xx, such as a prompt too long for the model) is an answer and never counts. A read timeout does count, so a model too slow to answer any file within the read timeout stops the run the same way. A server that accepts the connection and never answers costs one read timeout per call before that call counts: 500 seconds multiplied by `--n-subagents` (600 seconds, not multiplied, for api.openai.com); `QUODEQ_API_READ_TIMEOUT` sets it instead. This early stop only applies to providers quodeq calls directly (local model servers and cloud APIs); the CLI providers (Claude Code, Codex, Gemini and the others) never trigger it. Once one file has been analysed this stop can no longer happen, and a stop that a call already in flight proves wrong is undone: the remaining files are sent. When it does stop, the run fails with exit code 1, as a run whose model never answers does, and `settings.json` records it under `stopped_before_any_success`. Separately, the file pool stops a run whose agents keep failing without reading a file (exit code 4).
- On Ollama, llama.cpp or oMLX it does not start unless the server says which model it serves, for every model the run calls (the file pool's too): for Ollama, the server version and the model digest. A custom endpoint is not checked. A dry run only warns.
- It keeps the files per call (`QUODEQ_FILES_PER_CALL`) and the re-asks that repair a malformed answer.
- It cannot be combined with `--incremental` or `--diff-from`: the command stops with exit code 2.

The run's `settings.json` records `research: true` under `run`, with `exclusive` (true only on a local model server, where the run has it to itself), `adaptive_retries` and `stop_after_failures`, and marks each value the flag set with the source `research`. `--research --dry-run` prints the same record.

### Exit codes of quodeq evaluate

The end of the run prints how many files each dimension read, for example `[15 of 50 files, time limit]`, and a coverage line for the whole run.

| Key | Value |
| --- | --- |
| 0 | The run finished. A run cut by `--time-limit` exits 0 too: it keeps the findings of the files it read, and the next run carries on with the rest. |
| 1 | The run could not start or failed, including a run that gave up waiting for the model server (`--queue-timeout`). |
| 2 | The command line was not valid, or `QUODEQ_QUEUE_CLASS`, `QUODEQ_EXCLUSIVE` or `QUODEQ_QUEUE_TIMEOUT` holds a value that is not one. |
| 4 | A dimension stopped after files failed in a row (the model kept failing). The report is written, but covers only the files read before that. |
| 5 | Only with `--require-complete`: the run left files unread for another reason, such as the time limit. The report is written; the last line says how many files were read and why the rest were not. |

### One run at a time on a local model server

Two quodeq evaluations never use the same local model server (Ollama, oMLX, llama.cpp, or a custom endpoint on this machine) at once. A run that finds the server taken waits its turn, says in its log who it is waiting for, and starts when the server is free. Cloud APIs and the CLI providers are not queued.

- Manual runs go first. Runs from the dashboard and the command line are manual unless told otherwise.
- `--queue-class automated` (or `QUODEQ_QUEUE_CLASS=automated`) marks a run started by a machine, such as a nightly or a pull request review. It waits behind every manual run, and when a manual run arrives while it is running, it finishes the model calls it has in flight, steps aside, and carries on where it was once the manual run ends. Time spent aside still counts toward its `--time-limit`. A stepped-aside run never calls the server without its turn: stopped or out of time while it waits, it ends promptly; if it cannot read the queue to get its turn back, it stops and keeps what it already read.
- `--exclusive` (or `QUODEQ_EXCLUSIVE=1`, also `true`, `yes` or `on`) is for experiments: the run starts only once every run already in line is done, it never steps aside, and every run that arrives after it waits until it ends.
- `--queue-timeout <seconds>` (or `QUODEQ_QUEUE_TIMEOUT`) is how long a run waits before it gives up with exit code 1. Default six hours; 0 waits without limit.
- `QUODEQ_WARM_MODEL=1` loads the Ollama model as soon as the run holds the server, before its first call. For CI, where a cold load of a large model can outlast a call's timeout. The load time is recorded as `model_load_s`.

What the queue did is in the run's `settings.json` under `queue`: the class, whether it was exclusive, how the turn ended (`outcome`: `held`, `timed_out`, or `unavailable` when the queue could not be read), `waited_s` before it started, how many times it stepped aside and for how long (`yields`, `yielded_s`, `yield_intervals`), and how many runs waited behind it (`waited_behind`). The model's own time is the run's duration less `waited_s` and `yielded_s`.

Programs that are not quodeq, such as an open `ollama run` or another app, are outside the queue and can still use the server while a run holds it. So are the assistant chat and the model checks in Settings.

### Without the dashboard

A headless run takes its provider and model from the environment when they are set there, otherwise from what Settings saved.

| Key | Value |
| --- | --- |
| AI_PROVIDER | One of `claude`, `codex`, `gemini`, `agy`, `copilot`, `openrouter`, `custom`, `ollama`, `llamacpp`. |
| AI_MODEL | The model id for that provider. `QUODEQ_MODEL_LIGHT`, `QUODEQ_MODEL_MEDIUM`, `QUODEQ_MODEL_HIGH` and `QUODEQ_MODEL_ORCHESTRATOR` pin a model per tier and take precedence. |
| AI_EFFORT | Reasoning effort for Claude Code (`low`, `medium`, `high`, `xhigh`, `max`) Codex (`low`, `medium`, `high`, `xhigh`, `max`, `ultra`; which ones a model takes depends on the model) or Antigravity (`low`, `medium`, `high`, `xhigh`, `max`), or the thinking level for a local model. Ollama lists each model's own levels and only those are accepted: `none` turns thinking off, `on` turns it on for a model whose thinking is a plain switch, and a model with named levels takes those names (for example `low`, `medium`, `xhigh`). MLX and llama.cpp take `none`, `minimal`, `low`, `medium`, `high`, as does Ollama when it cannot be reached. Unset leaves the CLI default; a local model then starts with thinking off and turns it on when its answers come back cut off. Any other value stops `quodeq evaluate` with exit code 2. |
| AI_TEMPERATURE | The sampling temperature for a local model server (Ollama, MLX or llama.cpp): a number from 0 to 2 with at most two decimals, such as `0.7`. Unset leaves the default, 0.1. Results are cached per temperature, so a new value analyses every file again. A value that is not a number in that range, or any value with another provider, stops `quodeq evaluate` with exit code 2. |
| AI_SEED | A sampling seed for a local model server (Ollama, MLX or llama.cpp): a whole number from 0 to 4294967294, such as `42`. Every model call of the run is sent the same seed. Unset sends no seed. A seed makes answers repeat only on models and servers that honour it; some still vary with a fixed seed (measured: an MLX model on Ollama). Results are cached per seed, so setting one, or changing it, analyses every file again. A value that is not such a number, or any value with another provider, stops `quodeq evaluate` with exit code 2. A run started from the app never sends a seed. |
| QUODEQ_FILES_PER_CALL | The most files one model call carries for a local model server or a cloud API: a whole number from 1 to 3. `1` judges every file on its own, files sent again after a cut-off answer included. Unset keeps the usual batching of up to 3 files per call within the size budget. With `1` a run makes about three times the calls, so it is slower and costlier: it is meant for measuring, not for everyday scans. Results are cached apart from the usual batching, so setting `1` or `2` analyses every file again. A value outside that range, or any value with a CLI agent, stops `quodeq evaluate` with exit code 2. A run started from the app always uses the usual batching. |
| API keys | `ANTHROPIC_API_KEY`, `CODEX_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, or `AI_API_KEY` for a custom endpoint. The CLI providers use the CLI's own sign-in; Ollama and llama.cpp need no key. |
| QUODEQ_REPOS_DIR | Where clones of remote repositories go. Default `~/quodeq/repos`. |
| QUODEQ_REQUIRE_SANDBOX | Set to `1` to make a scan fail when its AI CLI cannot be put in a sandbox, instead of running without one. See *How the CLI is confined* in *AI Providers*. |
| QUODEQ_NO_UPDATE_NOTIFIER | Set to `1` to silence the update check. It is already silent when `CI` is set. |

### In CI

Reviewing pull requests, running in a pipeline and exporting SARIF for code scanning are described together in *Connect to CI*.

> **Every command documents itself**
>
> `quodeq <command> --help` prints the full flag list, including defaults.
