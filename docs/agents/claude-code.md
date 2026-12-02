# Claude Code options

[Agents](index.md) · **Claude Code** · [Codex](codex.md) · [Setting
names](setting-names.md) — [all docs](../index.md)

Catalog of the Claude Code settings and environment variables that shape
an agent session, what the sandbox sets by default, and what an operator MAY
add. The authoritative, version-current references are Claude Code's own docs:

- Settings keys: <https://code.claude.com/docs/en/settings>
- Environment variables: <https://code.claude.com/docs/en/env-vars>

## Where options are set

A session's configuration comes from these places:

| Layer | File | Owner | Scope |
|---|---|---|---|
| Managed policy | `/etc/claude-code/managed-settings.json` | root; not installed by the package, see [Machine-wide locks](#machine-wide-locks-not-shipped) | every Claude Code user on the host |
| Control-plane defaults | `/opt/ai-tools/.claude/settings.json` (user layer) | `root:ai-tools`, agent cannot edit | every session |
| Structural pins | `ai-tools-run` (`HOME`, `SHELL`, `PATH`) and the agent's session pins, `session-env.d/claude-code.pins.env.sh` (`CLAUDE_CONFIG_DIR`, `NODE_COMPILE_CACHE`, `DISABLE_AUTOUPDATER`) | root-owned, agent cannot edit | every session |
| Per-project overrides | `<project>/.claude/settings.json` (project layer) | operator (agent-writable tree) | one project |
| Per-host project overrides | `<project>/.claude/settings.local.json` (local layer) | operator (agent-writable tree) | one project on one host |

Claude Code merges these by precedence: managed policy > command line > local
project > project > user. The control-plane `settings.json` is the **user**
layer, so a project layer overrides its single-valued keys (`env`,
`modelSettings`) but cannot remove its merged-set keys (`permissions.deny`,
`hooks`). One exception: `"auto"` as a project or local layer's starting mode
does not take effect, so only the user layer can start sessions in auto mode.
See
[`.claude/rules/claude-settings.rule.md`](../../.claude/rules/claude-settings.rule.md).

An edit to `/opt/ai-tools/.claude/settings.json` survives an upgrade:
the package keeps an edited file, and `atr admin system post-upgrade` adds
the hooks a release ships to it without touching your other keys.

## Set by the sandbox

| Option | Value | Where | Purpose |
|---|---|---|---|
| `permissions.defaultMode` | `"default"` | `settings.json` | Sessions start in manual mode: Claude Code asks you before each file edit and each command the `allow` list does not cover. Press `Shift+Tab` in a session to switch to another mode, auto mode among them. See [Choose the permission mode](#choose-the-permission-mode). |
| `permissions.ask` | `Edit`, `NotebookEdit`, `Write` | `settings.json` | Each file edit through Claude Code's own file tools asks you first in auto and accept-edits mode too, where Claude Code would not ask. See [Stop confirming file edits in auto mode](#stop-confirming-file-edits-in-auto-mode). |
| `modelSettings.<model>.effortLevel` | `"medium"` for `claude-fable-5-2` and `claude-opus-5-5` | `settings.json` | Starting effort level for each model listed, Claude Code's own default for those two models. See [Change the effort level or the compaction window](#change-the-effort-level-or-the-compaction-window). |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` | `"1"` | `settings.json` `env` | Opts out of telemetry, error reporting, `/feedback` upload, and the quality survey in one variable. |
| `CLAUDE_CODE_MAX_OUTPUT_TOKENS` | `"131072"` | `settings.json` `env` | Per-response output-token cap. Shapes response length and cost, not what a session may do. |
| `showThinkingSummaries` | `true` | `settings.json` | Re-shows the thinking blocks Claude Code hides by default, so the operator confirming an action sees the reasoning behind it. |
| `verbose` | `true` | `settings.json` | Shows Bash and command output in full rather than truncated. |
| `prefersReducedMotion` | `true` | `settings.json` | Reduces spinner and flash animations. |
| `spinnerTipsEnabled` | `false` | `settings.json` | Hides the tips shown in the spinner. |
| `tui` | `"default"` | `settings.json` | The classic main-screen renderer; `"fullscreen"` is the alternate-screen one. |
| `DISABLE_AUTOUPDATER` | `1` | `session-env.d/claude-code.pins.env.sh` | The agent's Node tree is read-only to the session; updates run out-of-band via the toolchain updater. |
| `HOME`, `SHELL`, `PATH` | sandbox paths | `ai-tools-run` `--setenv` | Structural pins coupled to the sandbox layout — do not override. |
| `CLAUDE_CONFIG_DIR`, `NODE_COMPILE_CACHE` | sandbox paths | `session-env.d/claude-code.pins.env.sh` | The agent's own structural pins, sourced into every session after the integrations so they win over an integration's — do not override. |
| `TERM`, `COLORTERM`, `LANG`/`LC_*`, `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY`, `XDG_RUNTIME_DIR` | forwarded from operator | `ai-tools-run` `--setenv` | Terminal, locale, and outbound-proxy shaping imported by name from the operator's environment. |

`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` subsumes `DISABLE_TELEMETRY`,
`DISABLE_ERROR_REPORTING`, `DISABLE_FEEDBACK_COMMAND`,
and `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY`, so those four need not be set
individually. It does not touch essential Anthropic API traffic or the WebFetch
domain safety check. There is no `DISABLE_FEEDBACK` variable (the `/feedback`
opt-out is `DISABLE_FEEDBACK_COMMAND`).

## Change the effort level or the compaction window

```bash
sudoedit /opt/ai-tools/.claude/settings.json
```

```json
"modelSettings": {
  "claude-fable-5-2": { "effortLevel": "high" },
  "claude-opus-5-5": { "effortLevel": "high" }
},
```

The sandbox ships `medium` effort for Opus 5.5 and Fable 5.2, Claude Code's own
default for those models, and lists both so you can change them in one place.
The `high` entries make each model reason longer on every turn, at the cost
of more tokens per turn. `effortLevel` accepts `low`, `medium`, `high`
and `xhigh`, the highest level a settings file accepts.

Set effort under `modelSettings`, once per model. A top-level `effortLevel`
in this file does not apply to Opus 5.5. A model the file does not list starts
at Claude Code's default for that model.

To set effort for every Claude Code user on the host instead, put the same keys
in managed policy, `/etc/claude-code/managed-settings.json`. There, a top-level
`effortLevel` applies to every model and outranks the value in this file.

Within one session, `/effort` or `claude --effort <level>` raises or lowers
the effort level. The session cannot save that choice, because it cannot write
`settings.json`, so the next session starts from the file again.

The sandbox does not set `autoCompactWindow`, so a session compacts at Claude
Code's default of 400K tokens, the recommended window. To compact only
at the full 1M-token window, set the key in managed policy:

```bash
sudoedit /etc/claude-code/managed-settings.json
```

```json
"autoCompactWindow": 1000000,
```

The repository's reference copy of that file,
`src/etc/claude-code/managed-settings.json`, carries this entry. Every request
past 400K then carries the larger context and costs more, for every Claude Code
user on the host.

Set the window in managed policy rather than in `settings.json`. With a window
larger than 400K in `settings.json`, Claude Code asks at session start whether
to lower it to 400K; set in managed policy, it does not ask. **Keep** leaves
the window as the file sets it, and a lower value chosen there is not saved,
because the session cannot write `settings.json`.

## Choose the permission mode

```bash
sudoedit /opt/ai-tools/.claude/settings.json
```

| Mode | `settings.json` | What asks you |
|---|---|---|
| Manual, the default | `"permissions": { "defaultMode": "default" }` | Each file edit, and each command the `allow` list does not cover. Reads, `allow` entries and commands Claude Code classifies as safe reads run without asking. |
| Auto | `"permissions": { "defaultMode": "auto" }` | Claude Code's classifier approves or blocks each command. The shipped `ask` entries `Edit`, `NotebookEdit` and `Write` keep each edit through Claude Code's file tools asking you. |
| Accept edits | `"permissions": { "defaultMode": "acceptEdits" }` | Each command the `allow` list does not cover; file edits are accepted. The shipped `ask` entries keep edits asking until you remove them. |
| Plan | `"permissions": { "defaultMode": "plan" }` | Nothing while the session reads and plans; it edits and runs commands only after you accept the plan. |

In every mode a `deny` entry refuses and an `ask` entry asks. `Shift+Tab`
switches the mode for one session, and the next session starts in the mode
the file sets. To keep every session out of auto mode, set the lock
in [Permission modes](#permission-modes).

## Stop confirming file edits in auto mode

```bash
sudoedit /opt/ai-tools/.claude/settings.json
```

```json
"ask": [
  "Bash(node /usr/local/lib/ai-tools/typesafe/decide.mjs *)"
],
```

The `Edit`, `NotebookEdit` and `Write` entries are the sandbox's choice, not
part of Claude Code's auto or accept-edits mode. Remove them, as the example
does, for fewer interactions in those modes; manual mode asks before each edit
either way. Keep the `decide` entry: it is the confirmation before a listing
leaves the host.

The entries cover Claude Code's file tools alone: a file changed by a command,
such as `sed -i` or a heredoc, does not ask you. A project's own
`.claude/settings.json` cannot remove them. When an upgrade leaves a newer copy
beside the file, `atr admin system post-upgrade` lists every rule that copy
carries and your file does not, so entries you removed are listed there too;
you need not add them back.

## Background sessions

```bash
atr admin selinux groups enable localipc
```

On a host where SELinux is enforcing, background sessions (`/fork`,
`/background`, `claude --bg`) and messaging between local Claude Code sessions
need the `localipc` policy group, which the command loads. Without it, `/fork`
and `/background` print
`bg manager failed to start: [EACCES] listen … control.sock` and the session
that asked keeps working in the foreground; `claude --bg` from a shell exits
with the same error.

That group widens what every session may do, for every agent on the host: it
also lets a session connect to TCP listeners on unreserved and high ports,
on any address. `atr admin selinux groups` lists what each group grants.
Disable the group with no background session running, so run `atr stop` first:
a background session started while the group was loaded is ended by the next
background request made without it.

## Options an operator MAY add

Set these in a project's `.claude/settings.json` (the `env` block
for environment variables, top-level for keys) to tune one project without
altering the shipped control plane. The structural pins the control plane sets
are the exception — overriding `HOME`/`PATH`/`CLAUDE_CONFIG_DIR` breaks
the session layout.

### Auth and model

| Option | Effect |
|---|---|
| `ANTHROPIC_MODEL` | Override the default model (e.g. `claude-opus-4-8`). |
| `CLAUDE_CODE_SUBAGENT_MODEL` | Separate model for subagents — the main cost lever (pair an Opus main with a Haiku/Sonnet subagent). |
| `CLAUDE_CODE_MAX_OUTPUT_TOKENS` | Cap output length per response. Shipped at `131072`; a project entry overrides that value. |
| `model` (key) | Default-model override as a settings key rather than an env var. |

### Privacy and cost

| Option | Effect |
|---|---|
| `DISABLE_COST_WARNINGS` | Suppress per-session cost warnings (billing managed centrally). |
| `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_FEEDBACK_COMMAND` | Individual opt-outs already covered by the shipped umbrella. |
| `feedbackSurveyRate` (key, 0–1) | Probability the quality survey appears when eligible; `0` suppresses it. |

### Updates

| Option | Effect |
|---|---|
| `DISABLE_UPDATES` | Block all update paths — stricter than the shipped `DISABLE_AUTOUPDATER`. |

### Prompt caching

| Option | Effect |
|---|---|
| `DISABLE_PROMPT_CACHING` | Disable caching globally. |
| `ENABLE_PROMPT_CACHING_1H` | Opt into a 1-hour cache TTL. |
| `FORCE_PROMPT_CACHING_5M` | Force a 5-minute cache TTL. |

### Tool timeouts and limits

Often the fix when a Bash or MCP call hangs.

| Option | Effect |
|---|---|
| `BASH_DEFAULT_TIMEOUT_MS`, `BASH_MAX_TIMEOUT_MS` | Default and maximum Bash command timeout. |
| `BASH_MAX_OUTPUT_LENGTH` | Bash output truncation limit. |
| `MCP_TIMEOUT`, `MCP_TOOL_TIMEOUT` | MCP server-startup and tool-execution timeouts. |
| `MAX_MCP_OUTPUT_TOKENS` | Cap MCP tool output. |

### UI and terminal

| Option | Effect |
|---|---|
| `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` | `"1"` keeps Claude Code from titling the terminal after the conversation, so task text stays out of window lists and tmux status lines. It also keeps the process from being named `claude` in `ps` and in the `atr stop` table. The managed reference copy carries it at `"0"`, titles on. |
| `CLAUDE_CODE_HIDE_CWD` | Hide the working directory in the startup banner. |
| `USE_BUILTIN_RIPGREP` | Use the bundled ripgrep instead of a system one. |
| `showThinkingSummaries` (key) | `true` re-shows thinking blocks (hidden by default since 2.1.69). Shipped `true`; set `false` in a project layer to turn it off. |
| `verbose` (key) | Show full Bash and command output. Shipped `true`; set `false` in a project layer to turn it off. |

### Behavior

| Option | Effect |
|---|---|
| `CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING` | Revert to fixed thinking budgets. |
| `CLAUDE_CODE_DISABLE_AUTO_MEMORY` / `autoMemoryEnabled` (key) | Disable auto memory. |
| `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` / `includeGitInstructions` (key) | Drop the built-in git-workflow guidance from the system prompt. |
| `CLAUDE_CODE_DISABLE_1M_CONTEXT` | Use the standard 200K context instead of 1M. |
| `cleanupPeriodDays` (key) | How long transcripts are retained locally (default 30). |
| `attribution` (key) | Control the git commit / PR attribution trailers; empty string hides them. |
| `autoMode` (key) | Describe your trusted infrastructure to the auto-mode classifier (`environment`) or add to its `allow`/`soft_deny`/`hard_deny` rules. Read from `/opt/ai-tools/.claude/settings.json` and managed policy only; a project layer's is ignored. Start each list with `"$defaults"` to keep the built-in entries. The classifier already reads the session's `CLAUDE.md`, which states the sandbox's boundaries. |

### Permission modes

[Choose the permission mode](#choose-the-permission-mode) lists the modes. Set
these in managed policy, `/etc/claude-code/managed-settings.json`,
where a project layer or a session cannot undo them (see [Machine-wide
locks](#machine-wide-locks-not-shipped)). With `disableAutoMode` set, sessions
start in manual mode:

| Option | Effect |
|---|---|
| `disableAutoMode: "disable"` | Removes `auto` from the `Shift+Tab` cycle and rejects `--permission-mode auto`; a session that would start in auto mode starts in `default`. |
| `permissions.disableBypassPermissionsMode: "disable"` | Rejects `--dangerously-skip-permissions` and the `bypassPermissions` mode. |

### Debugging and observability

| Option | Effect |
|---|---|
| `ANTHROPIC_LOG=debug` | Enable API request logging. |
| `OTEL_LOGS_EXPORTER`, `OTEL_METRICS_EXPORTER`, `OTEL_TRACES_EXPORTER` | Configure or disable (`none`) OpenTelemetry exporters. |
| `OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_CONTENT` | Emit prompts / tool I/O in OTel spans. |

## Machine-wide locks (not shipped)

To make a setting unoverridable by any project or session, place it in managed
policy at `/etc/claude-code/managed-settings.json` (root-owned,
world-readable). This is host-global — it governs every Claude Code user
on the machine, not just the sandbox account — so the package does not install
it. The repository carries a reference copy,
[`src/etc/claude-code/managed-settings.json`](../../src/etc/claude-code/managed-settings.json),
which an administrator copies into place by hand. A session reads the file
when it starts, so an edit applies to the sessions started after it.

A `model` key there sets the model a session starts with; it is not a lock,
and `/model` still changes it for the session. The reference copy names
`claude-fable-5-2`: set a model your plan offers before you deploy it.
