---
paths:
  - "src/**/*.sh"
  - "packaging/**/*.sh"
  - "selinux/**/*.sh"
  - "tools/**/*.sh"
  - "install.sh"
  - ".shellcheckrc"
---

# ShellCheck baseline and conventions

Every shell source under `src/`, `packaging/`, `selinux/` and `tools/`, and `install.sh`, is `bash` and lints
under ShellCheck (0.10) with the repository configuration; CI's `shellcheck` job holds those trees to it. This rule
states that configuration, the cross-library following it turns on, and the findings the code keeps by idiom.

`bash tools/checkers/shellcheck-baseline.sh` is the job's command and a branch's. It lints every tree of the baseline
and not the changed files, because the following reports a name one library adds in a consumer the change did not touch,
and it lints the trees one after another, without a `--severity` override.

`tests/` is outside that baseline. A test file writes an assertion as `condition && pass … || fail …`, which is `SC2015`
at each one, and hands `bash -c` a quoted body, which is `SC2016`. The early-exit reader rule is held over `tests/`
by its own checker ([A reader that exits early fails its pipeline](#a-reader-that-exits-early-fails-its-pipeline)).

## Configuration

`.shellcheckrc` at the repository root governs every lint in the tree (ShellCheck walks up from each file to find it):

- **`external-sources=true`** follows the `source` directives in the tree. Each library `source` names its target
  with a `# shellcheck source=SCRIPTDIR/<rel>` directive, resolved relative to the script; `src/` mirrors the install
  tree, so one directive resolves both in-repo and on the installed system. Following keeps cross-library references
  honest at lint time: a name shared across the source boundary resolves to its definition, and a stale source path
  shows up as `SC1091`.
- **`disable=SC2317,SC2053,SC2010,SC2012`** turns off repo-wide the four codes in [Accepted
  findings](#accepted-findings), so CI's plain `shellcheck` run (no `--severity` override) gates on everything else
  while these stay silent without a per-line disable anywhere. SC2317 (command appears unreachable) marks the fail-soft
  `if ! source "${LIB}"; then <stubs>; fi` fallbacks and functions dispatched indirectly (traps, name lookup), both
  reachable by design.
- **`SC2034`** (variable appears unused) stays on. A library that sets a name for a sourcing script or the test suite
  to read carries an inline `# shellcheck disable=SC2034` at the definition, naming the reader — the control-plane
  constants, the `ai_tools_operator__resolve_owner` outputs (`operator.lib.sh`), the `safe-paths` protected-path list,
  and the `skip-dirs` public output. The check then still catches a genuinely unused name in any consumer.

## Runtime load is fail-closed

The `source` directives are lint-only; the runtime load gates. A missing critical library fails closed. `conf.lib.sh`
shows the three shapes that takes, chosen by what the consumer loses without it: `providers.lib.sh` **requires** it
(without the shared grammar and the trust predicate it can neither parse a manifest nor tell a trusted input
from a planted one), so it returns non-zero and does not define any resolver, and each consumer loads it
as `source … && declare -F <resolver>` and does not resolve any provider on failure — `ai-tools-bootstrap` provisions
Node alone, `ai-tools-launcher-symlink` refuses to repoint; `operator.lib.sh` fails closed *by consequence* — no parser
means no operators resolved, and "no owner" already stops a handback; `skip-dirs.lib.sh` fails **soft**, keeping its
compiled-in defaults, because a skip list is a walk-cost optimization and not an access boundary, so the worst case is
a slower walk rather than a widened boundary. The launch wrapper and the CLI verify `safe-paths.lib.sh`'s guard
functions and `die` otherwise; the root helpers bare-`source` it under `set -e`; every helper that changes a tree
refuses when `secret-patterns.lib.sh` will not load or the operator's pattern file cannot be read, each at the status
[ref-section-h4j6](secret-handling.rule.md#ref-section-h4j6) states; and `msg.lib.sh` is required the same way — it
carries the yes/no decisions (`ai_tools_msg__confirm`), so its consumers refuse rather than run through a private
fallback, with `session-sweep.lib.sh` the one emit-only exception (see [safe-paths](safe-paths.rule.md),
[secret-handling](secret-handling.rule.md), [messaging](messaging.rule.md), and the fail-closed invariant in the root
`CLAUDE.md`). The logger (`log.lib.sh`) and the owner resolver (`operator.lib.sh`) carry faithful fallbacks for their
pure-logging/resolving consumers, because they log or resolve rather than gate — a missing one degrades output or yields
"no owner" (which stops the operation), never a bypassed security decision. The exception is the three helpers
that print an agent-named path to a terminal (`ai-tools-chown`, `ai-tools-lockdown`, `ai-tools-reclaim`): there
`log.lib.sh` also supplies the input sanitizer (`ai_tools_log__sanitize`), a security function, so they require it
fail-closed (`exit 1` if it will not load) rather than degrade to emitting a path raw — see [logging](logging.rule.md).

## Accepted findings

These stay reported and are correct as written; the rationale lives here so the code does not need a per-line disable
for them.

- **SC2053** — unquoted right-hand side of `==` in `[[ ]]`. The secret-name and protected-path loops match a value
  against a *pattern* (`[[ "${base}" == ${pat} ]]`), and the operand arrangement is the secure one: the variable,
  possibly agent-influenced operand (the filename or path) is **quoted** and matches literally, while the **unquoted**
  glob is the pattern, sourced only from operator/root-owned config (the project registry's `!`-globs,
  `secret-patterns`). Quoting the right side would match the pattern literally and defeat the match, so it stays
  unquoted.
- **SC2010 / SC2012** — reading a SELinux context from `ls -Zd`. Each call inspects a single, quoted path, so the result
  is one line and the non-alphanumeric-filename concern these checks raise does not apply. `stat -c '%C'` is
  the lint-clean equivalent; the `ls -Z` read stays for the enforcing-only paths, where a mechanism change is verified
  on an enforcing host.

## What strict mode does that ShellCheck does not report <a id="ref-section-c3u9"></a>

Most scripts here run under `set -euo pipefail`, and these shapes lint clean, pass `bash -n`, and end a script or change
its output without a message. The symptom is a silent no-op, so a path that "does nothing" is traced (`bash -x`,
the exit status) and a suspected line is tried alone in `bash -c 'set -euo pipefail; …'` before it is edited.

- **An assignment takes its command substitution's status.** `x="$(cmd | grep …)"` ends the script when `cmd` fails
  or `grep` does not match, before the `[[ -n "${x}" ]] || die` on the next line can report it; `local x="$(…)"` takes
  `local`'s status and hides the failure instead. `shopt -p <option>` is the common case: it exits non-zero whenever
  the option is off. Where the next line is the check, the substitution ends in `|| true` (`secret-patterns.lib.sh`,
  `nvm-update.sh`'s version lookup).
- **A failed `$(< file)` ends a `set -e` shell whatever follows it.** `x="$(< missing)" || return 1` prints bash's error
  and exits the script before the `||` is read (bash 5.2), where `x="$(cat missing)" || return 1` takes the branch.
  A read that may fail keeps a readability test ahead of it (`ai-tools-stop.sh`'s `pid_start_time`), and one reached
  past that test, a file removed between the two, still ends a `set -e` caller.
- **A redirection on a bare `exec` stays in force.** `exec {fd}< file 2>/dev/null` sends the shell's own stderr
  to `/dev/null` for the rest of the script; `{ exec {fd}< file; } 2>/dev/null` scopes it to the open
  (`ai-tools-chown.sh`).
- **A `read` that splits a line into fields splits on the caller's `IFS`.** A library is sourced into scripts that set
  `IFS=$'\n\t'` (`ai-tools.sh`, `ai-tools-launch.sh`, `nvm-update.sh`, `install.sh`), where `read -r first second`
  and `read -ra list` leave a space-separated line whole in the first field. A library's splitting `read` names its
  separator on the command (`IFS=' ' read -ra …`), or the function its reads run beneath declares `local IFS`
  (`sessions.lib.sh`'s reader entry, `ai_tools_msg__wrap`).
- **An `EXIT` trap runs after the function that set it returns.** A trap expanding that function's `local` then aborts
  under `set -u`, at cleanup and before the cleanup runs, so a path a trap removes is a script global.

### A reader that exits early fails its pipeline <a id="ref-section-d9x2"></a>

`grep -q`, `grep -m`, `head`, `sed … q` and `awk … exit` exit once they have their answer. A producer that writes again
after that takes `SIGPIPE`, and `pipefail` returns 141 for the pipeline: `if producer | grep -q …` takes the no-match
branch on input that matched, and `x="$(producer | head -n 1)"` ends a `set -e` script. A producer that delivers its
output in one `write(2)` has finished before the reader exits, and how much it prints is the host's: a group list,
an ACL or a module listing grows past one write.

So no stage after a pipe is one of those readers. The reader takes the producer's captured output
(`out="$(producer)" || out=""`, then `grep -q … <<<"${out}"`), and a listing too long to hold is cut by a filter
that reads to the end (`awk 'NR <= 50'`). A here-string ends in a newline, so an empty capture reaches the reader as one
empty line. `wc -l` and `mapfile` read it as a line, and `grep` counts or selects it where the pattern accepts an empty
line (`grep -c ''`) or the search is inverted over a pattern that does not (`grep -v pattern`), so a reader of that kind
tests the capture for empty first. The one exception is `head -c` in a pipeline whose status `|| true` discards,
the bound on a stream that must not be read to its end. `tests/unit/pipefail-readers.sh` holds the scripts under `src/`,
`selinux/`, `packaging/`, `tools/` and `tests/`, `install.sh` and the workflows to it.

## Design notes

- **Fix in preference to suppress.** A finding that names an avoidable foot-gun is rewritten. `SC2015` (`A && B || C`)
  reads as `if`/`else`; `msg.lib.sh` writes to its caller-chosen descriptor and guards the exit status alone
  (`>&"${fd}" || true`), so a real write error surfaces (`SC2261` cleared). Following also surfaced set-but-unread
  assignments — the `skip-dirs` fallback stubs and a `relabel` fallback branch — removed at the source.
- **Rationale is centralized.** The repo-wide settings and the accepted findings are documented here. An inline
  `# shellcheck disable=` is reserved for a local one-off with its own reason comment: the `safe-paths`-style `SC2034`
  exports, and the single-quoted `sed` regex in `ai-tools-safedir.sh` whose `$`/`()` are literal metacharacters
  (`SC2016`).
- **A new finding is reviewed, not auto-accepted.** A code outside the accepted set, or an accepted code in a context
  where its rationale does not hold, is a signal to read the code.
