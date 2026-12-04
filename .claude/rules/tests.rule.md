---
paths:
  - tests/**
---

# Test organization and invariants

Tests live under `tests/`, split by category, with one shared harness. `tests/run.sh [unit|integration|boundary|all]`
dispatches; the suite as a whole needs root, so it is invoked via `sudo` (the harness derives the unprivileged project
user from `SUDO_USER`). A file that needs root says so itself with `require_root`, and the pure library suites —
the ones that stub what they drive and build fixtures they own — deliberately do not, so they can also be run **directly
as an unprivileged user** during development; the harness then takes the invoker as the project user. Run as root
with **no** sudo context it refuses: there is no unprivileged identity to derive, and fixtures built root-owned would be
skipped by every owner guard under test — a suite that passes with no assertion behind it. It closes with the failure
summary and the `no coverage` notice `tests/run.sh`'s header describes, the notice parsed from `finish()`'s result line,
so a green exit status cannot hide a failing file in a long run or a run with no assertions behind it. Each file runs
under a per-file wall-clock budget (`AI_TOOLS_TEST_FILE_TIMEOUT`, default 600s): a file that blocks — on a terminal
read, a wedged daemon, or a fixture process holding a pipe open — is killed and reported as a failure with its
transcript, rather than hanging the run. That matters beyond convenience because `install.sh` runs this suite as its
verification phase, so an unbounded file stalls an install. `AI_TOOLS_TEST_STRICT=1` turns the notice into a failure,
and strict is the enforcing-host full-install gate (`sudo AI_TOOLS_TEST_STRICT=1 tests/run.sh all`); the container
selftest stays lenient because SELinux is legitimately absent there, so `selinux.sh`'s all-skip is a documented
limitation, not a broken prerequisite.

`tests/run.sh -j N` runs up to N files at once, 4 by default, the CPU count of a GitHub-hosted runner, while
the container selftest passes the count `nproc` reads inside the container; `-j 1` runs them one after another with each
file's output streamed live. The pool takes every file that does not carry the line `# run.sh: serial` in its header,
largest first, each writing to a transcript of its own, and reports each file on one line as it finishes. The serial
pass then runs the marked files one at a time, and a file carrying `# run.sh: serial last`, where one does,
after the rest. A file carries the marker when it touches host state another file reads — the policy's file-context
rules, which `integration/selinux.sh`'s walk rows add, a fixed path in the live toolchain or launcher directory,
the live daemon, the live units, the installed layout, the cgroup root — and names that state in the paragraph after it.
Every other file works inside its testdir and the fixture names [Fixture names and the residue
sweep](#fixture-names-and-the-residue-sweep) gives it, which is what lets it run beside any other. The run prints each
failed file's transcript at the end and keeps the directory `tests/run.sh`'s header names.

Every run closes with its NOTE, SKIP and FAIL rows grouped by file, in that order, so the failures sit beside
the overall line. Each CI selftest leg uploads the transcripts as one zip named for its distribution, the runner image
and the time the suite started, with an `origin.txt` naming the commit and the run. `AI_TOOLS_TEST_TRANSCRIPTS` names
a directory the run creates and keeps, holding each file's transcript, `results.tsv` and `run-info.txt`; the header
states their columns and keys. The run refuses a name that already exists, a symlink among them, because root writes
every file into it. `run-info.txt` reads the checkout's commit from `.git` as data rather than through git, since git
run as root over a tree the sandbox account co-writes executes what its config names. The container selftest writes
the directory into a mount `make rpmtest-<distro> TEST_RESULTS=<dir>` makes, named for the run's UTC start
and distribution, and CI uploads it with an `origin.txt` naming the commit, the ref and the run.

The harness carries a fourth emitter for that reason. `skip` records a check that could not run, and reaching the notice
is the point of it. `note` records a fact about the run that is not a verdict — `references.sh` names which tool it
drove — and does not increment the counter, so it stays out of the notice. `AI_TOOLS_TEST_STRICT=1` then fails a run
only where a check was left unrun. The notice counts a file's passes, so a skip in a file whose other checks passed does
not reach it; `skip_required` is the skip for a prerequisite every full install meets, a skip in a lenient run
and a failure under `AI_TOOLS_TEST_STRICT=1`, and `unit/atr.sh` and `integration/cli.sh` take it for the cases that
drive `atr`'s dispatch.

A skip records a state the host is in, not the vantage the suite runs from. One state is read by one predicate
everywhere it decides a file: `provisioned_agent` (`lib/harness.sh`) succeeds when an enabled agent's stable launcher
link exists, the read the CLI's bootstrap gate, the wrapper's launcher gate and the shim's enabled-set check each make,
and a file that drives any of them past that gate skips through `skip_unprovisioned` at the first case that needs it.
An unprovisioned host therefore reports one skip per file naming the provisioning command, where the same state would
otherwise fail every later case under a code the case did not ask about. `entrypoint_ready <agent>` is the second such
predicate: the agent's launcher resolves to a file its `entrypoint_fcontext` matches, carrying `ai_tools_exec_t`
where confinement is expected, the state the launch preflight, the launcher-symlink helper and the handback `SYMLINK`
verb each require. A case that needs one of them to accept the entrypoint skips through `skip_entrypoint_unready`,
so an entrypoint outside its declared rule fails once, in `integration/selinux.sh`'s declared-rule section, rather than
in every file that reaches those gates.
`is_required_dac_only_host` is the third: `AI_TOOLS_REQUIRE_SELINUX` is in force on a host without SELinux confinement
by its own configuration, the state every launch refuses on. A row whose subject sits past the launch verdict asserts
that refusal there in place of its own outcome, so a host in that state reports the refusal it is in.

**A case driving an agent-agnostic mechanism takes its agent from the enabled set.** The shim, the launcher-symlink
helper and the handback verbs read agent identity from the manifests ([providers](providers.rule.md)), so a case
exercising them reads `provisioned_launchers` or `ready_launchers` (`agent<TAB>launcher` per enabled agent, the second
filtered through `entrypoint_ready`) rather than naming a shipped agent, and a fixture needing a name the resolver does
not have to install takes the synthetic `acme`. A case asserting what one agent's package ships — its manifest fields,
its pins file, its hooks — names that agent, as data. The suite is root, so an assertion that holds only
for an unprivileged caller — the stop helper's own root check, a cgroup file whose mode root reads through, a probe
the services library withholds from non-root — is driven as the projects user through `runuser`, and the CLI's help is
read as that user too, since the CLI refuses root before it prints.

**The suite does not execute a file the sandbox account can write.** The toolchain's `node` and `npm`, an agent's
binaries and anything under the sandbox home are that account's to replace, so a root `execve` of one runs whatever
the account put there, whatever the arguments. A case that needs one of them — a JSON parse through `node`, a command's
`--version` — runs it as the sandbox account through the harness's `as_sandbox`, which is
`ai_tools_sandbox_exec__run_as_sandbox` ([updater](updater.rule.md): no controlling terminal, no inherited descriptor,
a clean environment, each stream through the allowlist, a bound on the run), and what a result line quotes of it reaches
the terminal through the harness's `_san`. A library function that executes such a file requires that identity of its
own process, so a case that drives one as root asserts the refusal and drives the write through `as_sandbox`
over a fixture the account owns. Reading such a file as data (`readlink`, `stat`, a checksum, a bounded `sed`
of a `package.json`) is not execution, and root does it freely. A line-based lint for the rule was measured
and rejected: over the tree it reports heredoc bodies already inside `sudo -u`, arrays and fixture text, and no root
execution.

A skip that every full install emits is a check in the wrong place. An optional host feature outside this project's
install (`pam_namespace` polyinstantiation of `/tmp`) is reported only where it is present; where it is absent,
the default, the file does not print a line for it.

```
tests/
  lib/harness.sh   pass/fail/skip/note, assert_msg(), perm(), check_file(), the fixture name rule + the /tmp testdir + dummy-allowlist fixtures, teardown
  lib/residue.sh   the pre-run sweep: finds and removes what an earlier run left, by that name rule
  lib/cli-spelling.sh  the one table that spells an ai-tools command or option for a test
  lib/cli-stubs.sh     the `sudo` shim and stub root helpers that record what the CLI asks for
  run.sh           dispatcher; sweeps residue first, then aggregates by exit status
  unit/            hermetic helper-logic tests
  integration/     full-install checks (needs a deployed, running system)
  boundary/        confinement checks run as the agent (SANDBOX_USER)
  manual/          operator-run live flow verification (NOT dispatched by run.sh)
```

`manual/` is not dispatched by `run.sh`, because its contents cannot be run the way the suite is: `verify-live-flows.sh`
drives the CLI **as the operator**, which prompts on `/dev/tty`, `sudo`s for each root step, and writes the operator's
own registries — none of which a root-run hermetic suite reproduces. It exists for what only a live run shows (a claim,
lockdown and unclaim completing end to end, `atr status` read from the vantage point that has to read it, and the **live
handback chain** — hook, socket, daemon, `ai-tools-chown` — driven as the sandbox account against a fixture inside
the project that run claimed, since the daemon reads the operator's real allowlist and no automated file may write it),
and it is bounded by two rules that keep a convenience script from becoming a hazard: it works only inside a workspace
`mktemp -d` created for that run — never adopting an existing path, and refusing to remove one outside it — and it
**leaves every installed file untouched**, so a check that would need to write shared runtime state (the updater's
last-run stamp) reads it and asserts agreement instead. A state the host is not already in is skipped rather than
manufactured; the unit suites drive those against fixtures they own.

The SELinux AVC bring-up tooling is **not** part of this suite: it lives with the policy it supports,
under `selinux/avc/` (`run.sh` does not dispatch it). `unit/avc-denials.sh` is the exception for the readers
`avc-denials.sh` judges a run by, which it sources from the checkout: each is driven in the direction that would pass
a run it should not — an unexercised attempt read as denied, a failed `seinfo` read as enforcing, a trail from another
run or one without an exit status read as clean. A tool bash's PATH search did not find reads as denied from a fixture
`PATH` directory that refuses the `stat`, and as absent from one that does not hold the name. A connect with no listener
reads as permitted from the reader's own output, and a failed D-Bus call as denied, or absent, from the bus name's
owner, with `busctl` a shell function serving each reply shape. A copy of `avc-analyze.sh` runs over one fixture record
at a time: each of the probe's deliberate attempts files as a probe under `--probe-run` and as NEW without it,
and a record differing in its command or its permission stays NEW under the flag.

## What a test asserts about a message

A test asserts a **message code** for the identity of a refusal, a warning, or a notice, and greps the message **text**
only for what it says — a count, a path, a named command, a rendered mark. `assert_msg <code> <output> [<what>]`
(`lib/harness.sh`) matches the code on a line of its own, where every emitter and every local `die()`/`warn()` puts
a leading code in plain mode, so one assertion separates two refusals that read alike and the wording stays free
to change ([messaging](messaging.rule.md)). A file whose cases also turn on the exit status defines a local `refused`
helper asserting the code and the status together, since a refusal printed at exit 0 is one a caller reads as success.

A helper taking a code as a parameter takes its **label first**, so the code sits in a later argument and the call reads
as a citation rather than as a second definition of a message its emitter already owns ([messaging](messaging.rule.md)).

A grep over the text stays where what it selects is a **group** of situations rather than one message: a negative
assertion that no refusal of some kind fired, or a skip that steps aside for an environment fact. Where that group is
closed by construction, the grep names each code instead — `wrapper.sh`'s `gate_refused` names each code the launch gate
can raise.

## How a test names a command

A test names an `ai-tools` command by a **key** that `lib/cli-spelling.sh` turns into the tokens the deployed CLI
accepts, and that table is the only place in the suite a command is spelled. A key is the command's path with the binary
in front and a dot for each space, so `ai-tools status` is `ai-tools.status`. The binary is part of the key because
`status` names a command on `ai-tools-admin` as well, and because the key is what a **result line** carries: one
greppable token per command, told apart from the same word in ordinary prose. One removal verb derives its kind
from the path, so its two keys name the kind rather than a command path — `ai-tools.projects.remove.inplace`
and `ai-tools.projects.remove.clone`.

An **option** is written as typed. It carries its own mark, so `--for` is already the one greppable token per option
that a key has to manufacture for a command, and no sentence holds one by accident; the conversion to the resource
grammar respelled commands and left options alone, so there is no second spelling for a key to abstract over. A result
line therefore reads as the invocation does — the command by key, the option after it as an operator types it. Driving
one still goes through `cli_flag`, which is where a rename would land (`--dry-run` losing its short form went
through exactly that seam), and an option that is really a command's other spelling belongs in `cli_cmd_option`, keyed
by command.

The key reaches the suite's own voice, not the assertions alone: a result line, a comment and a section heading all
carry it, so a respelling of the command surface edits that table alone. Where the **spelling itself** is what a file is
about it stays as written — the table's own mapping, `unit/cli-verbs.sh` and `unit/man.sh` reading the CLI's command
paths out of its gating tables and its man page, and the fixtures that stand in for an operator-facing document
or message (`unit/fill-markdown.sh`, `unit/fill-comments.sh`, `unit/msg.sh`), where a key would hold those tools to text
that never occurs. `manual/verify-live-flows.sh` is the one file that spells a command throughout: an operator reads
that run and copies from it, so its headings, result lines and remedies carry the command in the collection form as they
would type it.

A key is one word carrying hyphens and dots, and no backtick marks it, so what keeps it findable is the rule a code span
rests on from the other side: a break falls between words, never inside one. Both fillers hold to it,
and `unit/fill-comments.sh` and `unit/fill-markdown.sh` each pin it against a fixture whose line has too short a tail
to hold a key, so a filler taught to break on a hyphen or a dot would split it there.

The keys are also `integration/cli-flags.sh`'s trace row labels and the key list its surface digest reads
out of the table's `case` entries, so renaming one changes what a trace compares by label. The rest of a trace row —
the exit status, the call log, the state digest — is unaffected, and a baseline is re-recorded after a key rename lands.

## Hermeticity contract

Every test works **only inside its own dedicated `/tmp` testdir** (`mktestdir` sets `TESTDIR`), builds its fixtures
there with **known content defined in the test**, never reads or writes the operator's real files (notably the real
`~/.config/ai-tools/project-registry`), and removes everything it created on exit (the harness `EXIT` trap). A test
never relies on arbitrary pre-existing state, and never touches a path outside its testdir boundary.

**The invoker's process state is not a fixture either.** `run.sh` and the harness do not pin a umask, so a file runs
under whatever `sudo` hands it — `077` on a host whose `login.defs` sets `UMASK 077` — and `runuser` passes that umask
to the command it drives unchanged. A test whose fixture another account reads therefore sets that fixture's modes
explicitly or pins `umask 022` at its top, and one that exercises a verb a umask could change re-drives it
under the stricter values in the same run (`integration/cli-flags.sh`). A command run as the operator through `runuser`
reads that operator's `~/.gitconfig` too, so a fixture commit passes `-c commit.gpgsign=false`: with signing
on, the commit waits on a pinentry prompt the run cannot answer until the per-file timeout kills it.

### Fixture names and the residue sweep

A test that must create a path **outside** its testdir — in the clone area, the control plane, the cgroup root,
the operator's home when `/tmp` is `noexec` — names it by one rule, so a leftover is recognisable as this suite's
and the sweep matches one pattern:

```
.ai-tools-test-<group>-<thing>-XXXXXX
```

`<group>` is the category directory the file runs from (`unit`, `integration`, `boundary`), `<thing>` says what the path
is for (the file's stem for its testdir and log dir; `victim`, `homelock`, `c3`, `relabel` for a single fixture),
and `XXXXXX` is six random alphanumerics. The harness derives the group and stem from the file,
and `mk_fixture_dir`/`mk_fixture_file <var> <parent> <thing>` create the path with `mktemp` and register it for teardown
in one call, assigning it to the caller's variable — assigned rather than printed, because a `$(...)` capture would run
the registration in a subshell and lose it. A path the **agent** is asked to create (the boundary probes) is named
with `ai_test_name <thing>` before it exists and registered by the test. The testdir itself follows the rule
(`/tmp/.ai-tools-test-unit-chown-XXXXXX`), so one pattern covers every fixture the suite makes. Where the CLI names
the path — a clone takes its source's basename or `--dir` — the test hands it a name under the rule, so a clone
that ever lands outside the fixture clone area reads as residue. `on_teardown` accumulates: a file may register several
non-path cleanups, run in order after the path sweep.

`run.sh` runs the **residue sweep** (`lib/residue.sh`) before any category, so a run starts from a host that carries
none of the suite's fixtures: it lists each directory fixtures are born in (`ai_test_residue_sites` declares them) one
level deep for that pattern, removes each match, and prints one line per removal; a match it cannot remove refuses
the run. `sudo tests/run.sh residue` runs the sweep alone. One run of the suite is live at a time: a second run started
while one is live sweeps the first run's fixtures. The manual script names its `--for` drill tree in the clone area
under the same rule (group `manual`), so a tree its removal did not complete is cleared by the sweep, which holds
the root that script never takes.

Two fixtures cannot carry the rule and are listed by their fixed paths instead: `integration/ai-tools-run.sh` probes
entrypoint containment, and then a disabled agent's package, in `/opt/ai-tools/.nvm/versions/node/v0.0.1`
and `integration/symlink-helper.sh` probes the repoint helper's own containment in `v0.0.2`, because each accepts
an entrypoint only at a bare semver version directory. No Node release carries either version, so only those tests
create them, and each test **fails** when its directory already exists: a skip would let residue silently cost
the coverage. The teardown is the harness `EXIT` trap, which also fires on the `SIGTERM` the per-file timeout sends,
so only a `SIGKILL` or a failed `rm` leaves residue for the sweep. The stable launcher directory is a sweep site too:
`integration/symlink-helper.sh` gives a fixture launcher a link there under the name rule to drive the removal form.

No automated file writes live runtime state. The one place a real hook runs is the manual script, where the Stop sweep
advances the shared sweep marker under `.claude` as a session's would; the automated suite never moves that marker,
which the hook advances with `touch -d`, and `touch -d` sets a time only on a file the account owns, so a root-written
marker would stop advancing. No file starts or stops a service: `integration/systemd.sh` reads the sandbox account's
linger record (what keeps its `--user manager` up with no login) and fails when it is absent; a manager down despite
linger is skipped, with the start command named, and the test does not start it.

Nor does a test mutate **global system state** to exercise a helper — the host's local SELinux policy
(`semanage fcontext`) most of all. A helper whose real work *is* to add and then remove a policy entry is therefore
covered only on the branch where it leaves the policy unchanged: the alternative is a teardown that can strand an entry
in the policy store on a failed run, which costs more than the coverage buys. Where that trades away an assertion,
the gap is named at the point it is declined — `integration/selinux.sh` does this
for `ai_tools_relabel__unlabel_project`'s revert path — so a reader meets it as a decision rather than as an absence.

### A fixture root writes by path or executes <a id="ref-section-j9n3"></a>

The suite runs as root and names each fixture by path, so the write-side and execution invariants
[ref-list-b6z9](../../CLAUDE.md#ref-list-b6z9) bind it as they bind a root helper: where an account other than root
and the user who started the run can rename an entry in a directory on that path, or write an entry root made there,
that account chooses the file root writes, changes or executes. The harness (`lib/harness.sh`) holds three steps
against that state, and a step that fails is a failure with no write there, and not a skip:

- `find_unprotected_path_component` reads a directory and each ancestor and names the first one an account outside
  the owners its caller passes can replace an entry in. A caller passes root, and the projects user as well
  where that user owns a directory on the path, the testdir of an unprivileged run or the home a fallback sits
  in: that user started the run, through `sudo` where it runs as root, and an owner passed is not held out of its own
  directory. `mktestdir` runs it over `/tmp` with root alone before it creates the testdir, so every file takes it
  there.
- `clear_default_acl` removes a directory's default ACL and reads it back, since a default ACL replaces the umask
  for every entry created under it.
- The file then creates each entry under `umask 077` and sets its mode after, so no account but the creator opens
  an entry for writing between its creation and its `chmod` and keeps that descriptor.

A file takes the three together over the directory it writes, the testdir or the one it falls back to, where root
executes what it writes there: `unit/startup-path.sh`, which first drives the two predicates over fixtures each must
decide, and the planted-`PATH` row of `integration/ai-tools-run.sh`. The other files that take `agent-installs.sh`'s
fallback beside the projects user's home do not run the chain check over it.

### Root-only test hooks <a id="ref-section-b4y9"></a>

The deployed root helpers read a fixed allowlist path; a test points them at its own dummy allowlist
via the `AI_TOOLS_ALLOWLIST` environment override (`mk_allowlist` writes the dummy and exports it). This override is
a **root-only test hook**, the first of a family of environment names that each move a path a root consumer reads,
so a test drives the real code against fixtures in its testdir. Every hook of the family whose consumer runs as root is
read on one rationale. `sudo` strips the name (`env_reset`, and it is not in `env_keep`). The consumer is reached
as root alone — a root helper, `ai-tools-admin`, `install.sh`, or a daemon whose environment comes from its root-owned
unit, which is how the handback daemon execs the helpers — so neither the operator nor the agent can inject the name
in production, and only a root caller that sets it and execs the consumer directly (the test suite) can redirect it.
A caller who could set it may already write what it redirects. `AI_TOOLS_INSTALLED_CLI` (`install.sh`) belongs
to the family: it moves the deployed CLI the version gate reads its version from, so `unit/install-guards.sh` drives
the gate through `install.sh check-tree`. A hook the CLI reads as the operator states its own rationale in its
paragraph.

The harness redirects the helpers' root-only **file log** the same way: it exports `AI_TOOLS_LOG_DIR` (a root-only test
hook of the family) at a throwaway `/tmp` dir cleaned up on exit, so a helper a test execs directly writes its
`chown.log`/`setgid.log`/… lines there instead of appending to — or raising spurious `ERROR` lines in (a negative-path
test feeds a helper `/etc/passwd`, a missing group, a bogus version) — the production `/var/log/ai-tools` trail.
A helper the **live daemon** execs (`integration/handback.sh`) keeps the real dir, since the daemon does not inherit
the override — the same limitation as `AI_TOOLS_ALLOWLIST`. The journald sink is unaffected, so every line is still
queryable by its per-component tag.

`AI_TOOLS_POSTUPGRADE_ROOT` (`ai-tools-admin`) is the widest of the family in reach: `atr admin system post-upgrade`
reconciles a fixed registry of absolute control-plane paths and the files it finds under a fixed set of config
directories, and this prefixes every one of them, so `unit/postupgrade.sh` drives the real command against a fixture
tree in its testdir. It is unset in production, where the registry paths stand as written.

`AI_TOOLS_ADMIN_COMMANDS_DIR` (`ai-tools-admin`) redirects the directory the admin dispatch discovers its contributed
command domains in, so `unit/admin-commands.sh` drives the real dispatch against fixture fragments in its testdir
instead of the host's own. One reach exceeds the family's: `--help` lists the domains through it ahead of the root
check, so a non-root caller can point the listing at another root-owned directory; `ai-tools-admin`'s header states
why that reach does not add a command.

`AI_TOOLS_ENTRYPOINT_PIN_DIR` (`entrypoint-verify.lib.sh`) carries more weight than the others: the production pin
decides whether a session may launch at all, so a test that wrote a deliberately wrong checksum into it would refuse
every launch on the host until the next reconcile. `integration/ai-tools-run.sh` redirects it at a `mktemp -d` instead
and drives the mismatch refusal through the deployed shim — the feature's actual guarantee, and the one gate that needs
a VALID executable to reach, since every other refusal case exits before it. Its complement (an unpinned entrypoint must
NOT be refused, or an air-gapped host stops launching) is deliberately left to the pure verdict: no other part
of that run is invalid, so driving it would start a real session. The shim marks a launch that carries a non-empty value
under the name on its `entrypoint:` audit line ([launch](launch.rule.md)). Its sibling `AI_TOOLS_ENTRYPOINT_LABEL_DIR`,
which moves the labelling record written beside the pin, carries none of that weight — the record is reported without
gating a launch — so `unit/entrypoint-verify.sh` redirects it at its testdir and writes real records
through the library. `AI_TOOLS_ENTRYPOINT_STALE_DIR`, which moves the stale mark, carries the same weight as the label
record's: the shim reads the mark to word a mismatch refusal it makes whatever the mark says, so
`integration/ai-tools-run.sh` redirects it beside the pin directory, and the audit line does not mark it.

`AI_TOOLS_LAUNCHER_DIR` is read by each consumer of the one directory the stable launcher symlinks live in.
In `ai-tools.sh` it is where the bootstrap gate and `status` read the enabled agents' links, operator-settable there
like `AI_TOOLS_GITCONFIG` since it moves a report and an early refusal and no access decision; `unit/cli-agent-set.sh`
drives the gate through it against fixture manifests and links. In `launch-wrapper.lib.sh` it is where every wrapper's
launcher resolution reads the stable symlink, and `unit/launch-wrapper.sh` drives that resolution and the CWD gates
through it against fixture links; a value there moves which link is read and not what it may resolve to, since
the versioned-shape check and `ai-tools-run`'s re-validation both stand. In `relabel.lib.sh` it redirects
where the entrypoint reconciliation looks for an agent's stable launcher symlink — a use no automated test consumes —
which is what lets the `stale` verdict be driven **end to end on a live host** — point it at a directory whose `claude`
link resolves to a real file the declared pattern does not cover, and `ai-tools-relabel-agent` must print the stale
warning and exit non-zero:

```
sudo bash -c 'n=$(find /opt/ai-tools/.nvm/versions/node/*/lib/node_modules/@anthropic-ai/claude-code/node_modules -name claude -type f | head -1); d=$(mktemp -d); ln -s "$n" "$d/claude"; env AI_TOOLS_LAUNCHER_DIR="$d" /usr/local/libexec/ai-tools/ai-tools-relabel-agent; echo "exit=$?"; rm -rf "$d"'
```

That live-host command is not in the suite because the full function registers a `semanage fcontext` rule, and this
suite does not mutate the host's SELinux policy to test a helper — the same line `integration/selinux.sh` draws
for `ai_tools_relabel__unlabel_project`. That check is safe *because* it re-asserts the rule that is already registered,
leaving the policy store unchanged; a fixture manifest would not, which is why the hook redirects the **launcher**
rather than the manifest directory. The pure decision behind the verdict is covered hermetically in `unit/relabel.sh`,
and the live agreement between declaration and installation in `integration/selinux.sh`; what this exercises is
the wiring between them and the renderer's exit status.

`AI_TOOLS_RELABEL_LOCK` and `AI_TOOLS_RELABEL_LOCK_WAIT` (`relabel.lib.sh`) are the first of the family a test drives
directly: they move the lock that serializes writes to the policy store, and shorten the wait for it,
so `unit/relabel.sh` exercises real cross-process contention against a lock file in its own testdir. They are the least
consequential of the family to set — what they redirect is an advisory lock, so a caller who sets one can leave a run
unserialized, which is the documented fail-soft and never changes what a label may be applied to.

`AI_TOOLS_SANDBOX_ROOT` (`ai-tools.sh`) sits with `AI_TOOLS_GITCONFIG` and `AI_TOOLS_ALLOWLIST` on the operator side
of the family: the CLI runs as the operator without `sudo`, so the operator's own environment reaches it, and it is read
on the rationale of those two. It moves the directory a clone is made in and read as the sandbox kind
from, and the operator owns every clone, so a caller who sets it does not gain any reach beyond claiming a clone made
elsewhere; the clone kind's destructive removal stays scoped to a direct child of that directory,
and the protected-paths backstop still refuses a system directory named there. `integration/cli-flags.sh` points it
at a clone area in its fixtures so the clone rows never touch the shared one, and `integration/cli.sh` aims the clone
removal's refusal rows at a fixture root the same way; both skip on an installed CLI that predates the override, since
a destructive verb is never aimed at the real clone area even to assert a refusal.

`AI_TOOLS_CACHE_CLEANUP_STATE` (`ai-tools.sh`, `ai-tools-admin.sh`) moves the cache cleanup state the two status reports
read, so `unit/cli-agent-set.sh` and `unit/admin-status.sh` drive the Caches section over fixtures. It sits
with `AI_TOOLS_LAUNCHER_DIR`: it moves a report and no access decision, and the state's writers -- the updater
and `ai-tools-run`, as the sandbox account -- take its path from a constant in `cache-cleanup.lib.sh` that no variable
moves.

`AI_TOOLS_JOURNAL_SOCKET` (`ai-tools-handback`) moves where the daemon sends its journal datagram, so `unit/handback.sh`
binds a throwaway socket in its testdir instead of writing the host's journal; what it moves is where an **attribution
field** lands, which does not feed any authorization decision (see [handback-bridge](handback-bridge.rule.md)).

`AI_TOOLS_LAYOUT_ROOT` (`layout.lib.sh`) prefixes every row path and every package sentinel of the installed layout,
so `unit/layout-reconcile-*.sh` build a tree from the table itself in the testdir and drive the real reconcile over it,
with `AI_TOOLS_AGENTS_DIR` and `AI_TOOLS_OPERATOR_CONF` pointed at the rows under that root. It is the widest
of the family in what it moves — the reconcile rewrites owners, modes and ACLs as root — and reaches the consumer
the same way `AI_TOOLS_POSTUPGRADE_ROOT` does, through `ai-tools-admin` run as root with the name set.
`AI_TOOLS_LAYOUT_LOCK` and `AI_TOOLS_LAYOUT_LOCK_WAIT` move the reconcile's lock and shorten its wait, as the relabel
pair does; here a lock that cannot be taken is a refusal with no write, so a caller who sets them can make a run refuse
and not run one unserialized. `AI_TOOLS_LAYOUT_RUN_BOUND` (`ai-tools-admin`) shortens the deadline the command holds
a run to, so `unit/layout-bound.sh` drives a stopped run in seconds; a caller who sets it can stop a run early,
which leaves rows short and reports it, and does not widen any access.

`AI_TOOLS_ASSETS_ROOTS`, `AI_TOOLS_ASSETS_LOCK`, `AI_TOOLS_ASSETS_LOCK_WAIT` and `AI_TOOLS_ASSETS_HOME`
(`assets.lib.sh`, the lock pair's in `managed-assets.lib.sh`) move the roots a set is read from, the lock the view
transaction takes and how long a run waits for it, and the directory holding the view and the agents' config
directories, and `AI_TOOLS_ASSETS_BINDINGS_DIR` and `AI_TOOLS_ASSETS_OPERATOR_BINDINGS_DIR` (`assets-verify.lib.sh`)
move the shipped and the operator's binding directories, so `unit/assets.sh` and `unit/admin-assets.sh` drive a real
reconcile over fixtures in their testdir and never touch `/opt/ai-tools`.

## Two-ended assertions

A security guarantee is covered by a **pair** of tests, not one, and the pair is what makes the coverage meaningful:

- a **runtime** assertion that the refusal fires — drive the deployed code into the bad state (an untrusted config,
  a mislabelled entrypoint, a path outside the allowlist) and assert it resolves to *less* access and says so;
- a **boundary** assertion, executed **as the agent**, that the bad state is unreachable — the agent cannot write
  the file, directory, or binary whose corruption the refusal exists to catch.

Neither is sufficient alone. The runtime half catches a host someone has already broken (an operator's `chmod`,
a botched install, a tamper); the boundary half catches the agent trying to break it. A guarantee with only the first is
untested against its actual adversary; one with only the second silently stops refusing the day the predicate regresses.

The provider seam is the worked example: `unit/providers.sh` drives each untrusted input through the resolver
and asserts the fail-closed verdict, while `boundary/providers.sh` probes the same deployed files as the sandbox account
and asserts none of them is agent-writable. A new guarantee lands with both halves, in the category each belongs to.

## Categories

**`unit`** — hermetic logic tests of the deployed helpers (`ai-tools-chown`, `-setgid`, `-setfacl`, `-unclaim`,
`-safedir`, `-reclaim`, `-lockdown`). Each runs the **installed** helper (so it exercises the real, token-substituted
artifact) against a `/tmp` testdir and a dummy allowlist, asserting the algorithm: allowlist gating, the owner guard
(acts only on projects-user- or sandbox-account-owned paths) where it applies, ACL/setgid/permission transforms,
the secret/exclusion/skip-list skips, and -- for `-lockdown` -- the proactive sweep that locks **pre-existing
user-owned** secrets (files `600`, dirs `700`, `<you>:<you>`) which the reactive `-chown` never reaches, plus its seal
pass over the paths sealed by *mode* rather than by name — held to leave the target directory itself alone, on a fixture
shaped like a fresh sandbox clone, whose owner-only root the seal would otherwise strip of the group and setgid bit
the clone area gave it — and its refusal to run as the sandbox account. `chown.sh` also hands back a file
and a directory typed `ai_tools_tmp_t`, as a move from `/tmp` leaves them, and asserts the helper keeps their type,
and it reads the pin's open line for the exit 4 a refused open takes, since no fixture a root run arranges reaches
that branch. The seal cases run across three files, because the same guarantee has three consumers: `owner-only.sh` pins
the primitives, while `setgid.sh` and `lockdown.sh` assert the deployed helpers apply them. What each asserts is
that a sealed path is never pulled into the agent's group and that the residue behind its mode is removed without
the mode widening -- a strip that raised the ACL mask would leave the residue "gone" and the path more open than before.
`unclaim.sh` closes with the CLI-side decision that feeds the helper — the hand-back group — because it publishes
**two** results (the group, and the hint that no hand-back can run) as globals in its caller's shell rather than
on stdout, which a `$(...)`-capturing test cannot observe: the assertion is made from a real caller, under `set -u`,
so a result the function fails to publish aborts the test the same way it would abort an unclaim. `setgid.sh`,
`setfacl.sh`, `lockdown.sh` and `unclaim.sh` each also drive the installed helper's pinned-descriptor function, read
out of the helper as text through `extract_function` (`lib/harness.sh`), over a path whose ancestor is a symlink
to a directory outside the project — a state the walk itself never emits — and assert that directory is left as it was,
with the same function on a real path as the control; the predicate they share is pinned in `safe-paths.sh`,
and why that guarantee carries a runtime half alone is [ref-section-u5h4](safe-paths.rule.md#ref-section-u5h4). No live
daemon, no SELinux dependency, no wrapper. Run as root (needed to set arbitrary ownership and create third-party-owned
fixtures). A fixture tree is `chown`ed to the projects user before the run, or the owner guard skips it.
`secret-patterns.sh` is the odd one out: it sources the shared classifier library (`secret-patterns.lib.sh`) and forces
the built-in default pattern set, pinning the matcher itself — credential names match case-insensitively, while plain
configs and build artifacts the toolchain must read do not. `control-plane.sh` pins the two unit-search-path readers
`ai-tools-admin status` reports from: the drift reader tells a clean chain from a failed reading by status,
and the unexpected-entry reader leaves the entry in place and clamps a name the account chose.

`layout.sh` loads the checkout's layout library by path, with the sandbox tokens substituted into a copy as `install.sh`
substitutes them, and drives each reader, the validator, the entry set, the `--check` stream and the reconcile's
decisions unprivileged, with the per-entry repair over owned fixtures, where a leaf or a parent swapped
after the identity read is refused with the file outside the fixture left as it was. It holds the table in lockstep
with `packaging/ai-tools.spec`: every `%attr` line resolves to a row with the same owner, mode, package
and `config`/`ghost` flag, and every `files` row is a `%files` line of each package it names. The reconcile as root is
`layout-reconcile-fields.sh` (the field repairs and the refusals of an exposed file), `layout-reconcile-entries.sh` (the
missing and replaced entries and the ancestor rule) and `layout-reconcile-inputs.sh` (the discovery inputs and the exit
order), which the pool runs at once, each building its own tree from the table itself over `AI_TOOLS_LAYOUT_ROOT`
(`tests/lib/layout-fixture.sh`): each planted drift converges in one run, each refused state is left as it was,
and the exit order holds. `layout-bound.sh` sources the checkout's `ai-tools-admin.sh` with the library stubbed
and holds the command's deadline: a reconcile sleeping past a two-second bound returns within a few seconds at exit 1
under its code, its collector gone, beside a control that finishes inside it. `integration/perms.sh` is the loop
over the installed library, and `boundary/access.sh` probes the library, every boundary row and the reconcile
through the installed `/usr/sbin/ai-tools-admin` link, established as root first, as the sandbox account, holding
the status to the two a refusal produces. What the table and the reconcile are is [layout](layout.rule.md)'s.

`source-modes.sh` and `source-text.sh` are the pair that reads the **repository's own record** rather than any deployed
artifact, each covering a property no review catches unaided: the exec bit git tracks for every script, which must agree
within a directory, and that every tracked text file ends with a newline. Both classify without a maintained list —
the first by the majority bit in a directory, the second by git's own binary heuristic (a NUL byte in the first 8000
bytes), so a file a later commit adds is judged the way `git diff` already judges it. `source-text.sh` reports one
result line per offender, since the harness reduces a message to safe-for-display characters and a newline inside one
would run the paths together. Each skips outside a git checkout. `check-version.sh` departs the installed-helper pattern
the other way: it runs a `TESTDIR` copy of `packaging/check-version.sh` (a repo release-gate script, not a deployed
artifact) against fixture `VERSION`/spec files, pinning the tag grammar — final `vX.Y.Z` requires the three-way match,
`vX.Y.Z-rc.N` compares its base and relaxes only the `%changelog` match, any other dashed tag is refused, a missing
`%changelog` entry is fatal for every form. The formatter tests drive the `formatters/` of the pinned
`ai-tools-assets-tools` release and the checker of the pinned `core` release, resolved through `tools/lib/assets.sh`,
and skip naming the fetch command where the pins are not in the cache; they stay in base until that release's suite
carries their cases. `fill-comments.sh` drives `formatters/fill-comments.sh`, the Emacs-driven formatter for the comment
wrap rule, over one fixture carrying every shape the tool must fill or leave alone. Filled: a long paragraph inside
the column with no line ending on a tie word (the checker's `--wrap` mode is the oracle), one indented inside a function
body, and a sentence pair the join gives one space. Left as written: an aligned table, a doc comment's contract line,
a config header's `Values:` and `Default:` field lines (with the description before them filled and ending there),
a column of three or more spaces, a table drawn with vertical rules, a heredoc body, the commands a header shows
in a fenced block, a CDATA section, a `<pre>` block, a linter directive, a commented default, a shebang and a code line.
Each of those is a way a formatter silently rewrites what a file emits or what a reader reads as a column, and none is
visible in review. It also holds the filler's own output to the rule no checker reads — a code span is never split —
and asserts a second run leaves the file as the first left it, that `--lines` fills the paragraph it names alone,
and that two ranges in one run are both filled, since the first fill moves every line the later range names. Refused
before Emacs sees it, through the reader every formatter shares (`formatters/text_file.py`): a file holding an escape
sequence, and a symlink, each reported with its reason and left as it was while the clean file beside it is filled. Two
more pin the Emacs side: a file named like one of its options (`-Q`) is filled rather than obeyed, since the files are
handed over after `--`, and a file-local `eval:` form is not run. It closes on the reflow gate over its own output,
which is where the gate's reading of a source file is pinned: a comment marker is a line prefix there, as a blockquote's
`>` is on a page, so a marker the fill moved onto another line is not a difference and a marker it dropped is one.
The gate's own fixture is a page, which reaches none of that, so the classes injected here are the ones only a source
file carries: a dropped marker, a merged pair of comment paragraphs, a changed code line. Skipped without Emacs.
`format.sh` pins this repository's front door (`tools/format.sh`) over the pinned formatter: every file in a fixture
repository goes to the filler for the kind the checker names, at the column it names — a page at 79, a router at 120,
a source comment at 120, a header under `src/etc/` at 72 — while a generated page (one carrying the ignore-file marker)
is reported as skipped with its kind and left as it was, since the failure it exists to prevent is the comment filler
pointed at a page. What may be formatted at all is the explicit scope `tools/lib/format-scope.sh` declares for the front
door: a unit file, a log and a Makefile in the fixture are outside it, so `--all` counts and leaves them, a man page
and a binary never reach the checker, and a file named on the command line is reported and skipped, as is a path outside
the repository, while a named path is read from the directory the command was run in. The scope rule is pinned from both
sides: with no file named, only the paragraph a diff touched is filled and an over-width paragraph the commit already
held is left, `--files` fills that one too, an untracked file is filled whole either way, and `--all` warns first. Its
exit status is pinned as the closing report's: 0 when no measured line is left over its column, 1 while a line no filler
can shorten remains or a filler refused a file, which is reported with its reason and left as it was. Its last case,
which the release's suite does not carry yet, runs a copy of the pinned formatter over its own two shell tools: each is
one function called on its last line, which bash parses whole, so the fill that rewrites the file under the running bash
does not end the run mid-line. `fill-markdown.sh` is its Markdown counterpart, and pins the filler
(`formatters/fill-markdown.py`, given the checker with `--checker`) together with the gate that proves a reflow pure
(`formatters/verify-reflow.py`), because a defect in either looks the same from outside: one fixture carries every shape
found by rehearsing the filler on real pages — frontmatter, a nested fence, a multi-line HTML comment, a list item
with an indented continuation, a wide marker, an indented code block, a table, a blockquote with an
alert line, a `prose-check: ignore` line, a dash after a token wider than the column, and inline code spans placed
where a greedy break lands inside them — and the filler must reflow it to a state the gate passes and the checker's
`--wrap` finds complete (a filler that copies a region through leaves a clean gate and an over-width line), while each
defect class, injected by hand, must be reported by the gate. The one class the gate cannot see — a break inside a code
span leaves the token stream unchanged — is asserted on the filler's output instead: each span whole on one line, a span
wider than the column run over on its own. It asserts a second run is a no-op and that `--lines` confines a reflow
to the blocks it names, then reflows every page of the tree into its testdir, agent-facing at 120 and human-facing
at 79, and holds them to the same three properties. It is also where the reader every formatter shares
(`formatters/text_file.py`) is pinned whole: each shape it refuses — a control or a bidi character, a NUL, a carriage
return, a byte that is not UTF-8, a byte-order mark, a symlink, a FIFO — is reported with its reason and left
byte-identical while the clean file beside it is filled, a column or a range that is not one is a usage error
that writes nothing, and the gate fails a base copy that is not text without printing a token of it and refuses a path
resolving outside the tree. `align-tables.sh` pins the third formatter, `formatters/align-tables.py`, over a fixture
whose widest cell overflows its column: each placement rule the tool states, and the two properties a caller depends
on — a paragraph whose lines happen to carry a pipe is left as written, since a table is two lines carrying a separator
at the same column, and a second fix is a no-op with `check` then silent, so `check` and `fix` run in either order.
A table inside a heredoc body is the data's and is left, while a here-string, an arithmetic shift, a `<<` in a string
and an operator no later line closes open no heredoc, so a table after one is still read; a file holding an escape
sequence is refused through the shared reader and reported, with the file beside it still checked. `references.sh` holds
what this repository adds around the reftags tool of the pinned `core` release, whose own findings are that skill's
suite: through the repository wrapper `tools/generators/ref-index.sh` it regenerates the index and diffs it
against `.claude/references.md` and runs `check` over every tracked file, both skipped outside a git checkout,
so a target that moved, was renamed, or was deleted is reported rather than pointed at its old place. An empty tree is
a valid index, so the lockstep half is green before the first reftag. Its second section drives the one finding
the **wrapper** holds rather than the tool — a runtime message carrying a URL, a Markdown link, or an HTML anchor
([messaging](messaging.rule.md)) — which is repository knowledge on both counts: the emit chokepoints are this tree's,
and a message string is not prose, so the checker that skips a quoted span never reads it. Each link shape is driven
with the resolvable form beside it, a non-ASCII URL among them, since matching is on the ASCII delimiter a link needs
and not on what a URI may contain; the pair that must stay silent is an ordinary message a looser pattern would report —
a page name in parentheses, and an option set carrying a pipe. Every case id in this file carries the `TEST-` prefix,
so a result line is told from a reftag or a message code at a glance. `prose-width.sh` is the width gate: it holds every
tracked file in the scope `tools/lib/format-scope.sh` declares to its column through the pinned checker, counting
the `comment-width`, `document-width` and `header-width` findings alone, since `--wrap` also runs the prose checks
that belong to the writing pass. It runs the checker and not the formatter, because a gate does not write. Its fixture
proves the gate before the tree is read: one over-width line of each kind is reported with its file, line and column;
a vendored file, a file outside the scope and an untracked page, each over its column, are not measured; the corrected
form passes; and a path the checker cannot read, or a tree git cannot list, fails the gate rather than reading
as a clean one. `diagrams.sh` holds the diagrams to their placement rule ([docs-pages](docs-pages.rule.md)): each SVG
under `docs/static/diagrams/` is what its layout in `tools/generators/diagrams.py` draws, through the generator's
`stale` verb, each is embedded by a page whose embedding resolves, each diagram follows its `ref-diagram-` caption,
and a Mermaid block or an SVG embedding sits in `README.md` or under `docs/` alone. A copy of the generator
and a fixture repository first show each finding reported, a changed, a missing and a leftover SVG among them.
`doc-links.sh` holds `packaging/rewrite-doc-links.py`, the `%build` step that points the installed documentation's links
at the release tag ([docs-pages](docs-pages.rule.md)): over a fixture, a link into a rule or the source takes the tag
with its anchor kept, a page link, an anchor, an absolute URL and a fenced block stay as written, a prerelease's Release
names its `-rc.N` tag, and a link that leaves the tree refuses the run with every file as it was; over a copy
of the checkout, every rewritten URL names a file and an anchor the checkout holds. That half skips outside a git
checkout, since the selftest image copies part of the tree and leaves out the files the pages link to, and CI's
`dev-tools` job runs it over the runner's checkout. `license-texts.sh` holds each licence text under `LICENSES/`
to the SHA-256 of the SPDX License List's copy, the variant the SPDX headers name, and the root `LICENSE`
to `LICENSES/AGPL-3.0-only.txt`, since REUSE lint does not read a licence text; a file without a pin and a pin without
a file each fail. `dev-assets.sh` holds `tools/lib/assets.sh` to reading a tool from its pin alone, and holds that its
callers do not read a fallback with the cache empty; its header lists the refusals it drives. It also holds the cache
at `0700` under the user's own home, and a checkout variable to resolving with a `BYPASS` line. Its control is
the release `fetch` placed in the invoking user's cache, served to a stubbed download, so the file runs without
a network. `cli-verbs.sh` is the same shape one layer in: a pure text check that the CLI's four **gating tables** —
`OPERATOR_VERBS`, `ROOT_ALLOWED_VERBS`, `BOOTSTRAP_EXEMPT_VERBS`, `FOR_ALLOWED_VERBS` — still describe the verbs it
dispatches. The failure it exists for is silent and one-directional: a verb added to the dispatcher and forgotten
in `OPERATOR_VERBS` runs for an unenrolled caller, with no message to say so until a root helper refuses it midway.
So every dispatched verb must be classified — operator-acting, or in the informational set the test names — no verb may
be both operator-acting and root-allowed, no table may name a verb the dispatcher no longer has, and the help must list
exactly what the dispatcher accepts. Its last check asserts required **content** rather than consistency: `--help`
and `--version` must be in `BOOTSTRAP_EXEMPT_VERBS`, because a CLI that cannot print its own usage on an unprovisioned
host leaves the gate's refusal as the only route to the provisioning command — a regression visible only on the host
nobody develops against. `cli-agent-set.sh` drives the gate those tables surround, `require_bootstrap`, and the `status`
section that reports the same read: the CLI is sourced as the projects user with the resolver's two hooks
and `AI_TOOLS_LAUNCHER_DIR` pointed at fixtures, and every read is asserted in its fail direction — any enabled agent's
link passes, an enabled set with no link refuses naming the bootstrap command, an empty allowlist, an allowlisted name
with no manifest, and a group-writable manifest directory each refuse with the resolver's reason (a link present
for the agent that directory names notwithstanding), and the report names each agent as the gate decided it. Its last
section drives the entrypoint half of that report through three further fixture hooks — the pin, stale-mark and label
record directories, so the label line under each pin reads from a fixture too — where what must not happen is
the opposite of a refusal: a pin a reconciliation declined to re-record is left standing and reads, on its own,
as a verification that succeeded. So the tier line is asserted as a control, then the mark replacing it and counting
toward the exit status, then a mark saying anything but `stale` leaving the line as it was — the record grammar
deciding, rather than the file's presence. Each reader the section's lines call — the pin, the stale mark, the pin's
kind, the label record — is removed after the CLI loaded it, through `cmd_status`, which must exit 5 under the section's
code with no tier line and the later sections still printed, beside the same run with every reader as the control;
the label reader is removed for an agent with no manifest URL and no pin as well, whose failed label record is reported
and counted and an applied one reported, the verification-policy reader for an unpinned agent on a host requiring
verification, which must not read as not blocked, and the label line's own guard keeps its code when it is called alone.
A further section drives the Version section's Node line against fixture links: the version a link points into is
the one named, two links naming different versions are reported as such, and a link outside the versioned shape claims
none. Its closing section drives `cmd_status` whole, the host-reading sections stubbed to a known answer, over the exit
fold `ai-tools-records(5)` states: a section that read a fault exits 4, the service registry's readers removed
after the CLI loaded them exits 5 under its code with the later sections still printed, a section returning its
unreadable status exits 5, a fault beside an unreadable reading exits 5, and the PATH ordering reader, the provider
lister it reads launchers from and the managed-files reader each removed exit 5 under their section's code. The PATH
ordering section run as root prints each launcher `n/a` and no remedy, beside the projects user's run naming the remedy
as the control. Its last section drives the Caches section over fixture state files: each verdict the library counts
returns 1 with the library's remedy under the line, an overdue cache returns 0 with the line its recorded reason
selects, and an empty file and a value forged with a control byte read as `?` and are not counted.

`launch-wrapper.sh` drives the gate library every agent's wrapper runs (`launch-wrapper.lib.sh`, see
[launch](launch.rule.md)), one gate at a time and each in its fail direction, as the account the case is
about through `runuser` and under `setsid`, so a menu or a confirm takes its no-terminal outcome: a copy of the library
with one load path broken refuses at init; the sandbox account and a non-operator are refused at the operator gate, each
with its own code; a missing launcher symlink, a target outside the versioned shape, one naming another launcher,
and one carrying a parent-directory component are each refused, while the versioned shape resolves one hop
with the target left unresolved; the provider-list gate refuses a name written without its kind prefix, naming it
and `system post-upgrade`, with a migrated file as the control; the CWD gate refuses a missing allowlist, an unapproved
directory, a sibling sharing a name prefix, an excluded subdirectory and a path under it, a disabled project,
and an allowlisted protected directory, and passes an approved directory reached directly or through a symlink
with the canonical path published; the CWD gate refuses a listed directory at an owner-only mode ahead
of the finish-setup screen, and an unlisted one reaches the setup menu offering the clone without the claim and stating
the mode and what the clone needs, beside a `750` control offering both and stating neither, each fixture's mode
and owner read back first; the claim guard refuses an approved directory the sandbox group does not own when no terminal
can answer its confirm; the session exec refuses without the gates' results; and the gate runner answers the sandbox
account before it reads the allowlist. Every launcher is one program, so the name is an input: init refuses one outside
a launcher's charset, a non-ASCII letter included under a UTF-8 locale where a bracket range matches it,
and the launcher gate refuses a name no enabled manifest claims, the launcher program's own among them, while an empty
enabled set is refused naming its cause, telling an input the resolver refused or could not read from a configuration
that asks for no agent ([launch](launch.rule.md) states the split). The hook loader is driven through a copy
of the library with its hook directory repointed: an undeclared hook is not read though present, and every other state
refuses. The launcher's startup hardening is measured against a control: the same run without `-p` takes a `BASH_ENV`
file and an exported function, so their absence with `-p` is evidence rather than an untaken branch. The installed
wrapper's own test is `integration/wrapper.sh`, which proves the deployed wrapper reaches those gates in that order
through its launcher symlinks.

`startup-path.sh` is the runtime half of the start every root helper shares
([ref-section-g7c8](cli.rule.md#ref-section-g7c8)), which the confinement shim and the updater take as well
([launch](launch.rule.md), [updater](updater.rule.md)). Its checker is driven first over fixtures it must report —
an `env` interpreter line, bash without `-p`, a missing, late or different `PATH` line, a missing `export`, a Python
line without `-I` under any name but the one the file exempts, `ai-tools-handback` — beside ones it must pass, and then
reads every file in the checkout's helper directory, contributed-command directory and `/opt/ai-tools/bin`, the listing
being the set, so a program added without the lines fails the file. A program's `PATH` line is the helpers' value unless
the file's own table names the program, as it names the updater with its unit's value, an entry the file holds
to the `PATH` the `[Service]` section of `nvm-update.service` sets, through a reader that compares one form
of assignment and reports every other, driven over fixture units first. The name is the file's without its extension,
so the checkout copy and the installed one read alike, and a fixture carrying either value under the other's name is
reported. The shim and the updater are held to the shell start by name, so a Python line under either name is reported,
and each is required as a regular file in both trees, the installed updater where its unit is installed, since
the directory's pass counts the files it read and passes over a link.

The mechanics run on a synthetic program built from each real head the file names, a root helper's, the shim's
and the updater's, with a `BASH_ENV` file, an exported function, and recorders first on the caller's `PATH` named `bash`
and for the command each program runs first by name: the run reaches none of them, and three controls each undo one part
of the head and show what it kept out, the `env` line running the planted `bash`, the head without its `PATH` lines
running the planted command, and the head without `-p` taking the file and the function. The installed updater is not
run: its argument is a version, and it installs the `EXIT` trap that rewrites the live stamp before its identity guard.
The walker's own interpreter line is driven the same way over a script importing a module the caller's `PYTHONPATH`
names, beside `python3` without `-I` as the control that imports it. As root it reads every installed program
through the same checker and runs `ai-tools-audit` and `ai-tools-relabel-tree` to their usage refusals under a `PATH`
led by recorders, each held to its usage status and an empty recorder log, behind a control that a shell keeping its
caller's `PATH` runs a recorder. The mechanics and the planted runs exec their fixtures from one directory
where a `0755` file is executable, the testdir where it qualifies and `agent-installs.sh`'s fallback under a `noexec`
`/tmp`, and a run that reached a recorder there would execute it as root, so the file writes that directory under [A
fixture root writes by path or executes](#a-fixture-root-writes-by-path-or-executes).

Its boundary half is `boundary/access.sh`, which holds every directory the installed stop helper's `PATH`
and the installed updater's name, every command in them and each interpreter out of the sandbox account's reach,
and holds the installed shim's `PATH` line to the stop helper's. Root lists those directories and the account tests
the entries root listed, since the account may search a directory it does not list.

`integration/ai-tools-run.sh` runs the installed shim as the sandbox account under a `PATH` led by root-owned recorders,
in a fixture directory inside `/opt/ai-tools`, which the account executes from on every host a session runs
on and which root writes under the same section. The recorders' log is read ahead of the refusal the shim prints, since
a shim holding its interpreter line and lacking its `PATH` lines runs a recorder at its first gate and still refuses,
beside a control that a command run under that `PATH` reaches one. The same file holds the audit line's override field
([launch](launch.rule.md)) without a launch, which would leave the line in the host's journal: it runs the shim's
capture of `AI_TOOLS_ENTRYPOINT_PIN_DIR`, the library's default and the audit line, read out of the installed files,
with the variable unset, empty and set, behind a control that the capture run after the default reads an unset variable
as an override, and reads as source that the capture precedes the library's first load and that no library the shim
sources ahead of it loads the verifier.

`atr.sh` drives the short command over a copy of the wrapper whose two program paths are rewritten to recorders, its
help library path to the checkout's and its domain and manifest directories to fixtures, with a recording `sudo` first
on `PATH`: each argument reaches the program it names as one field, the empty one included, the program's exit status is
the wrapper's, `atr admin` asks `sudo` for the fixed admin path after one notice line and runs the program directly
as root, an operator's help request, bare `atr admin` and `--version` print with no `sudo` call, `atr admin stop` runs
`ai-tools stop` for every caller, and a library that does not load or a caller named as the sandbox account takes
the `sudo` route; the fixed paths themselves are read from the wrapper as text, since a recorder does not see them.
The recorders are exec'd, so the file takes `agent-installs.sh`'s fallback for a directory where a `0755` file is
executable. `integration/cli.sh` holds the installed wrapper to the same argv through a recording shim of its own,
and `boundary/access.sh` holds the account's `atr admin` to a refusal with no admin output. The same file proves
`projects remove` does not run git over the tree ([ref-section-k3v7](cli.rule.md#ref-section-k3v7)) by driving it
over a partial clone whose missing `HEAD` object fetches through a `core.sshCommand` that writes a marker, with a direct
`git rev-list` as the control that the fixture sets up the state.

`help.sh` pins the help library (`help.lib.sh`) over the checkout: the rows' form, every rendered help and hint within
80 columns, the admin's domain block over a root-owned fixture directory and its refusal line beside a group-writable
fragment, the resolver as a table of command lines per program, the help command an unknown-command line names,
the reserved base names, and a copy whose `conf.lib.sh` is unreachable returning non-zero at source. `admin-help.sh` is
its admin-side counterpart over the checkout's programs, each run as a copy whose `PATH` line names recorders first
for the host tools the base commands and the dotnet fragment reach first, the file stopping unless a copy differs
from its source in that line alone: as the projects user, a help request on each base path prints and leaves
the recorder log empty; an unknown path's help request meets its arm's code; `operators add --version` is refused
under its code before `id`, beside the control that reaches the `id` recorder.

`man.sh` is a pure text-sync check over this project's man pages and what each documents. The two command pages are held
to the command rows `help.lib.sh` holds for their program, read through its list readers in a shell of their own,
and to the program's dispatch — `ai-tools(1)` against the CLI, `ai-tools-admin(8)` against the admin helper — validated
from the repo sources (or the installed files outside a checkout) and executing neither command. Its providers section
holds every shipped `admin_summary` to the form `ai-tools-providers(5)` states. The config pages are held to their
files: `ai-tools-secret-patterns(5)` to the header its file is seeded with (capped, naming the page, comment-only so it
does not register an entry), `ai-tools-project-registry(5)` to a seed that is the format marker alone, and each page
to the reader its file is read with, through which the page's own examples are loaded. A registry example is held
to what the page says it means as well as to the parser: each example block holding an entry validates as a current
registry, and each line whose comment opens with a state word classifies as that state, since a disabled project written
with a `!` parses and reads as an excluded path. `ai-tools-operator.conf(5)`
and `ai-tools-custom-claude-endpoint.conf(5)` to the keys their shipped templates mention, in both directions, read
with `ai_tools_conf__read_keys` so the test and `system post-upgrade` agree on what *mentioned* means. It closes
by running the checker's `--config-header` mode over every config header this project writes, so each holds to 72
columns ([providers](providers.rule.md) states the placement rule). In each pair the help is orientation and the page is
the reference (see [cli](cli.rule.md)), so it asserts relations rather than set equality. For `ai-tools(1)`:
the **verb** sets match in both directions, every option the help names is documented, and every option the page
documents is one a CLI **parser** accepts. The last is the direction with teeth: what goes stale is an option outliving
its parser, whereas requiring the help to name every documented option is what makes slimming the help impossible.

`ai-tools-admin(8)` gets the same relations over a surface spelled in bare words rather than long options
([cli-grammar](cli-grammar.rule.md)), so what is compared is the whole **command path** — `selinux groups enable`, three
tokens. The parser direction becomes a dispatch check: the helper splits its dispatch across nested `case` statements,
one per domain and collection, so a whole path never appears in a single arm and each token of a documented path must be
an arm somewhere in the helper. That is what catches a page still naming a command after the dispatch renamed it,
without pinning where in the nesting the arm sits. Both pages are then checked for a non-empty `.TH` version field.

`ai-tools-providers(5)` is the third page, and its pairing is with **data** rather than a command: the shipped manifests
under `agents.d` and `integrations.d` carry a pointer to it and no key documentation of their own, so the page is
the only statement of what a key means. The keys each manifest sets are read with `ai_tools_conf__read_keys`, the parser
the tooling uses, and compared with the `.TP` tags under KEYS in both directions — a key a manifest sets and the page
lacks is an operator reading a file the manual does not explain, and a documented key no manifest sets is a stale entry.

`ai-tools-messages(7)` pairs with neither a command nor a file, but with the **generator** that writes it:
`tools/generators/man-messages.sh` derives the page from `.claude/references.md`, so the check regenerates it and fails
on a difference ([messaging](messaging.rule.md)). It then compares the count of message codes the index defines
with the count of entries the page carries, which catches a code the generator drops rather than refuses. A stale
catalog renders as cleanly as a current one, so the diff is what makes the drift visible. The generator reads
a repository file, so a run outside a checkout skips.

Its last section covers the page's own editorial rule — the catalog documents what the tree emits and leaves development
material out — by driving the citation filter over a **fixture** catalog, which `man-messages.sh print` renders
from an index named on its command line. What the fixture supplies is the citation the tree does not hold: a Markdown
file under `tests/`, alongside a document, a shipped man page, and a source file. A document renders at the path
the package installs it and a man page as a `.BR` cross-reference, while a rule, a test and a source file are dropped
whatever their extension.

Every section so far pairs a page with what it documents. Two more hold each page to the way a page is **written**,
against the font and placeholder rules whose home is `references/man-pages.md` in the `ai-tools-technical-writing`
skill; the reference and the check are edited together, so the convention and what enforces it cannot disagree. They
read the **authored** pages (`man1`, `man5`, `man8`, leaving out a `.so` stub, which does not carry text of its own
and which a case holds to a page this project authors) and leave `ai-tools-messages(7)`
to the `tools/generators/man-messages.sh` lockstep: each emitter's own string decides that page's markup. The rules are
that no page carries a pointy-bracket placeholder, which roff renders literally and which marks prose never brought
to the page's grammar; that every italic token on a SYNOPSIS line or a `.TP`/`.TQ` tag line is an uppercase placeholder,
italic being what a reader substitutes, while running-text italic keeps the filenames and emphasis `man-pages(7)` puts
there; that `man --warnings` does not report a macro or formatting warning; and that the trailing positional argument's
**shape** — optional, repeating, or neither — agrees with the command's own help row. That last one compares
the brackets and the ellipsis and not the placeholder's name: the page names an argument in the man-page vocabulary
while the help keeps its own spelling, and the difference is deliberate. What it catches is a page promising repetition
its parser does not take, or dropping it where the parser does. A wrong font renders as cleanly as a right one, so none
of the four is visible without a check.

`completion.sh` holds the bash completion to the surface it completes ([cli-grammar](cli-grammar.rule.md)): it sources
the checkout's file into its own shell, walks the command words from the root and compares the paths with each program's
rows in `help.lib.sh` in both directions, a path ending in `list` read as its collection, and holds the options offered
after each command to the tag line of that command's man page entry, with every option offered one the page documents.
Each reader of host data is driven over a fixture holding names a looser reader would pass to `compgen -W` — a command
substitution, a glob, a space, an upper-case letter — and a marker file proves none was expanded; the SELinux reader is
compared with the registry `selinux-groups.lib.sh` holds. A table of typed lines, with the readers stubbed, closes it.

`sandbox.sh` also carries `is_project_tree_pristine`, which is not a sandbox helper but belongs to the same class:
a pure decision with a security consequence. `projects create` skips the secret scan, the git-history prompt
and the proceed confirm when it returns 0, so every way it could wrongly say yes is a way to grant an agent access
to a tree no scan has covered — the guarantee [ref-section-x8s5](cli.rule.md#ref-section-x8s5) states — so the cases
driven here are the states that must read as **not** pristine: any file beyond the README, any object the store holds
whether or not a reference names it, and each reading the projects user cannot make, beside a rebuilt fresh tree
as the control. `find_sealed_setgid_directories` and `read_project_state` follow on the same principle: a walk
that could not start or could not finish reads as a scan not made or incomplete, and a `.git` the projects user cannot
read as the project's own repository reads as `unknown`, each beside a control the same reading answers. It closes
with `label_drift_scan`, the re-claim's SELinux half, over a canned `restorecon` transcript: the scan must ask
for a forced, non-recursive dry run over a NUL list, since it runs unprivileged ahead of the question, must keep a type
difference while dropping a difference in the SELinux user alone, an owner-only file and a carved-out path, and must
read a stray line among the records as an incomplete scan that still reports the drift it read. Its last section drives
the two verifiers the claim runs after its Apply block over a stubbed `restorecon`, and pins that a batch which fails is
never read as `fixed`. `relabel_clone` is driven over the host readings with `restorecon` stubbed: the one state
the launch proceeds through creates the clone unlabelled, and every other keeps the stop. The clone's group is driven
as the projects user outside `SANDBOX_GROUP`, over a clone area of the real one's owner, group and mode:
through `clone_privately`, `normalize_clone`, the two root helpers `sandbox_finalize` runs, and a ref and a file written
afterwards, with each stage's mode and owner per path printed as `note` lines, so a run before a change and one after it
compare as a table. Its control is the operator's `setfacl -b` on a fresh root, which must clear the setgid bit
for the fixture to show the defect, and the last check reads the files, the ref and the locked secret as the sandbox
account.

`project-permissions.sh` pins the checks that scan and the claim's verification rest on, unprivileged
and against the checkout: every way `restorecon`'s output can be incomplete is asserted to read unknown, not `match`,
absence is ENOENT or ENOTDIR alone, and the ACL reader applies the mask to the named entries and `group::` alone,
with a real `setfacl` of the claim's specification as the live control.

`registry-class.sh` drives the project registry classifier (`ai_tools_conf__read_registry_path_class`), which every
`projects` verb decides from, as a table: one fixture registry per shape a host meets, one row per path asserting every
field of the record, under the launch wrapper's IFS. The states the rows reach are asserted equal to the set
the library's own state table names, so a state added there without rows fails the file, and a pair of fixtures holding
the same lines in both orders pins which line `blocked` names. It reads the checkout's library and runs without root.

`conf.sh` and `providers.sh` are the library pair behind the provider seam (see [providers](providers.rule.md)).
`conf.sh` pins the shared `KEY=value` grammar every `operator.conf` key and every manifest is read with — quotes
optional, commas and whitespace both separating, inline comments ending a value, a present-but-empty key distinguishable
from an absent one, and the bracketed list form beside the plain one, driven as a table of valid and invalid values
with an invalid value asserted to read as the empty list, and the kind-prefixed reader over a table of its own (a bare
name, another kind's prefix and the prefix alone each empty under their code, the writer's side and the detection
predicate beside it) — plus two properties whose breakage is silent in production: the splitter must be
**IFS-independent** (it is sourced into scripts that set `IFS=$'\n\t'`, where an inherited IFS collapses a multi-item
value into one bogus item), and `ai_tools_conf__is_trusted` must refuse every state a non-root writer can create
(non-root-owned, group- or other-writable, a symlink), for directories as well as files. The refusal's text is pinned
with it: the owner uid and mode the predicate read, the map parser over fixture `uid_map` contents (the kernel's padded
identity line, a translated map, a multi-range map, an empty one, and the identity line under the strict-mode IFS),
and — inside a real user namespace where `unshare -Ur` is permitted, skipped otherwise — the clause naming a translated
uid beside the `65534` it read, and — as the projects user, inside an unprivileged user namespace it creates —
the acceptance path: its own file reading as owner 0 and accepted
([ref-section-x4z9](providers.rule.md#ref-section-x4z9)). Whether the run's own reading carries the clause is held
to the uid map the case reads apart from the library, matched as a regex so the IFS in force does not decide it: absent
under the identity map, present under any other (a rootless container selftest, or a map not written yet), and a map
that does not read fails the case. Its new-option report carries a third: a commented **default** (`#KEY=`, `# KEY=`) is
a mention while an indented **example** in a header block is not, so a file seeded with `operator.conf`'s own grammar
comments is not mistaken for one that already knows every option. Its portable-name section drives
`ai_tools_conf__is_portable_name_valid` over a table of path components — a slash, whitespace, a backslash, a glob
character, a byte outside ASCII and a leading hyphen each refused — then a non-ASCII letter under a UTF-8 locale,
where a bracket range would otherwise match it, and the `NAME_MAX` edge. `providers.sh` drives the enablement truth
table and then, for each untrusted input in turn — `operator.conf`, a manifest, a manifest directory — asserts
the resolver moves to *less* access and says so, never more. It closes with the installed-manifest field reader
(`ai_tools_providers__list_integrations_declaring`), which `relabel.lib.sh` reads `build_output_dirs` through: a key is
read from an installed integration whether or not it is enabled, since a project's label is applied at claim time,
and an untrusted manifest or directory does not yield any value, under the same trust rules as the resolver. It then
drives the empty-set verdict the updater reads once the resolver printed an empty set: each refused input,
and an allowlist none of whose names resolved, reads `fault` with the path and the owner and mode named on one line,
while an empty allowlist, an empty manifest directory, and a set of `default_enable=no` manifests read `none` —
the split that decides whether the updater exits `1` or maintains `npm` and exits `0`. An `operator.conf` the trust
predicate accepts and the sandbox account cannot read is driven as that account through `as_sandbox`, since root reads
any file: the gate reads `unreadable` under its code, the enabled set is the baseline, and the verdict is `fault`,
beside the same file at `0644` as the control. Its last section pins the managed-file reading the two status reports
share: the pure verdict over a byte-identical, an edited, an absent, a symlinked and a directory-shaped file (each way
the comparison cannot be made reads `unknown`, never either answer), and the manifest reader that turns `managed_files`
into (live, reference) pairs, refusing an entry that is not a plain name under `/etc/<agent>/` and a name already
paired, since the reference is composed from that name. The write beside them is driven the same way, and every case
there is about which file is destroyed: only one proven byte-identical to its reference is removed, an edit
and an uncomparable file are moved aside under the dated `.retired` name, and a move that cannot be made leaves the file
where it is — that last case as the **projects user**, since root ignores the directory mode the refusal turns on. Its
last section drives the kind-prefix migration over a table of lines: a key is rewritten only when every item maps
onto an installed name, one `.bak` precedes the first write, every other line survives byte for byte, and an untrusted
file is not touched.

`claude-prompt.sh` and `claude-endpoint.sh` are the runtime half of the custom system prompt and custom API endpoint
(see [launch](launch.rule.md) and [providers](providers.rule.md)). Each drives its resolver over a root-only base-dir
override and asserts the surface-widening guard: a prompt or endpoint file the sandbox account could influence
(group/other-writable, a symlink, a writable base or `operator.conf`), one outside the trusted base, or otherwise
invalid, resolves to **no injection or a launch refusal**, never to passing an untrusted or wrong value to Claude Code.
`claude-endpoint.sh` additionally pins that only the four recognised keys are read (an arbitrary key never becomes
session environment) and that the auth token is imported by name (its value never appears in the resolved arguments).
The agent-side half of both — the files and libs are not agent-writable — is in `boundary/access.sh`.

`filters.sh` pins the token-saving command filters (`filters.lib.sh`, see [filters](filters.rule.md)). Filtering is not
a boundary, so what the file asserts is that every way a rule can fail to fit lands on **pass-through** — the command
as the agent wrote it: the shape allowlist (a pipeline, redirect, quote, substitution or glob is never rewritten),
the blocking words that let the agent's own flag win, rule precedence, the `AI_TOOLS_FILTERS` switch including its
empty-value kill form, and each untrusted rules file or directory. Its noise-strip section pins the other half
of the contract — control bytes go, every line survives.

`settings-merge.sh` pins `install.sh`'s hook-declaration reconciler, the step that lets a newly shipped hook reach
a host whose `settings.json` is kept across an upgrade (see [claude-settings](claude-settings.rule.md)). It edits
an operator-owned control-plane file and every way it can go wrong is quiet, so the assertions come in three groups —
what must **arrive** (each shipped declaration the kept file lacks, and each only once — a group partly declared gains
its absent command alone, and a repeat an earlier merge left is repaired), what must **survive** (the handback
declaration, the permission arrays, a relaxed deny entry, an operator's own hook, repeated or not), and what must be
**said** (the report names every addition and every removal, since the operator reviews the install log rather than
the JSON) — plus the two sidecars, which answer different questions and do not substitute for each other: `.bak` is
what the operator had, `.shipped` is what they were meant to get, written only when the merge could not run. The ask
check beside the merge is held to being read-only and to the shipped file carrying every entry it requires, so a fresh
install does not report a gap the package left. It drives the deployed `settings-merge.lib.sh` directly, like the other
library unit tests: the decision lives there rather than in `install.sh` precisely so it can be exercised without stubs
or text extraction, and the installer keeps only the rendering.

`install-guards.sh` is an `install.sh` unit test too, and it covers the decision that sits before the dispatch:
which account the install enrols. Every refusal is driven through `--operator`, the one route by which a name reaches
that decision without a terminal (the prompt reads `/dev/tty`, so its branch is not drivable here) — root, the sandbox
account, an account that does not exist, and the flag's own valueless form. Each case runs the installer
with an unrecognized action, so a run that reaches the dispatch at all prints usage and exits having written no state,
which is also how "accepted" is asserted. Beyond the refusals it pins what the flag does **not** decide:
a `SUDO_USER=root` invocation naming a usable operator is accepted, while the same invocation naming nobody is refused,
so the flag chooses who is enrolled and never how the script was invoked. Its second section drives the **source-tree
gate** through `install.sh check-tree`, which runs the gate alone, against a fixture checkout the test builds (a copy
of the installer with the libraries it sources, in a repository of its own): a clean tree passes and names its commit,
the gate leaves an operator-owned `.git/index` with its owner when the stat cache is stale (a plain root `git status`
rewrites it root-owned, which the case runs first as its control), an uncommitted tree is refused with its paths listed
and the flag named, a path the sandbox account owns is marked `[agent]`, `--allow-uncommitted` allows the same tree
with a warning, and a tree without a `.git` directory passes with no commit to name. The packaged-host warning is driven
both ways, with `rpm` a function exported into the run, so the host's own rpm database decides neither. Every case
but the version gate's own orders against an installed CLI that does not exist, so the host's installed release does not
decide a result. A fixture, and the action that leaves the host unchanged, because the real checkout reports whatever
state the developer left it in and an `install` run against a fixture would install from it if the gate ever failed
open.

`install-writes.sh` reads `install.sh`'s text for the writes the write-side invariant keeps away from root: the timer
stamp, written into the sandbox account's directory, is written by that account through `sudo -u`, and no root
`install`, `touch` or redirection names that directory; and `settings.json` is read through its layout row before it is
kept, with no by-path `chown` or `chmod` on it. The writes run inside `do_install`, which needs a whole host,
so the file reads the source, joining continued lines and dropping comments, and runs each reader over a control fixture
carrying the form it must find first. The keep decision, `read_settings_keep_refusal`, is also driven, extracted as text
and run over a fixture tree through the checkout's layout library under `AI_TOOLS_LAYOUT_ROOT`: a file at another owner,
a symlink, and a file the layout does not list are refused, unprivileged; a `root:SANDBOX_GROUP 0640` file is kept,
and the same file group-writable, with a named ACL entry, or hardlinked is refused, as root, the half that skips
otherwise. The same reading covers the rest of what a source install must get right ahead of its first write: every
`restorecon -R` in `do_selinux_restore` names a root-owned tree and the account's trees take `walk_account_tree`,
which is driven over the walker's statuses, a tree named through a symlinked ancestor and a path `realpath` cannot
resolve, `require_acl_tools` refuses a host without the ACL tools and is called first, `ensure_dir` refuses a name
that is not a directory where `install -d` would follow a link, the sandbox home and then `bin` reach their rows ahead
of the first file written under them, and `do_install` places the sysusers fragment at the path `layout.lib.sh`
declares. The names the short command `atr` takes are read the same way, over a fixture tree with `rpm` a shell
function: each is replaced and removed only in one of this project's forms, a marked file `rpm` attributes to another
package is refused, and an unmarked one is never removed. A page is the stub only while it holds the `.so` request
and roff comments alone, so one that adds lines after the request is another's. The stub in each compression `man` reads
(gzip, bzip2, xz, zstd) is this project's, and one read with its tool absent from `PATH` is refused as unreadable,
naming the tool, rather than as another's. A compressed stub that fails its tool's `-t` (a CRC that does not match,
a stream cut before its end), or whose text is past the stub's size, is refused as another's although its text opens
with the stub's `.so` line. Another executable named `atr` in a directory of the default login `PATH` or `sudo`'s
`secure_path` refuses the install under `MSG-E7B3`, naming its package, while the link to the wrapper and a merged
directory reaching it, a file without an execute bit and a directory do not; those cases take an executable fixture
root, `skip_required` where none is found. A run stopped after the first write is reported with its step and the re-run.
The install action refuses an operator sharing a group with the sandbox account, each case under its code with `id`
a shell function, ahead of its first write, while `operator_refusal`, which every action asks, does not make a group
check. Each case runs beside its control; the file's header lists them.

`install-selinux-walks.sh` runs `selinux/install-selinux.sh`'s account-writable walks, extracted as text, with the tree
walk and `restorecon` recorded and the live-session reader reading `live`: each walk runs through the library's walk
whatever the reading, and one that did not label every entry is reported without stopping the run. The script's own
lists of the trees under `/opt/ai-tools` it walks are held to the names the policy's `.fc` files type there, in both
directions, so a tree the policy types cannot be left off the walks. The script's text is read for the properties
a function cannot show: every `restorecon` names a root-owned tree or one file in the root-owned home, `remove` reads
the sessions ahead of its first policy-store write, each label arm walks the shared asset trees, and the remove arm
walks the control plane whole and the clone area. The root-owned trees `remove` reverts after the unload are driven
with `restorecon` recorded: one call each, and a failed one warned under its code and closing the action non-zero.
The project walk every label and restore takes is driven through the checkout's `conf.lib.sh` over a registry holding
each sign, and yields the `@` and `%` entries alone, since a path it yields takes the project type. Its remove section
drives the sweep over the rules the registry walks do not derive and the unload over a stubbed `semodule`, each in its
fail direction: a module the store still lists after the transaction is a refusal whatever the exit status said.
`_check_permissive_alignment` is driven over a `semodule` stub printing module names alone, where a loaded stale
`permissive_<domain>` module must be named with its removal and a longer name must not read as it, and the script's text
is held to capturing the listing in `_list_loaded_ai_tools_modules` alone. The `list-groups` arm, read
out of the script's dispatch, is run over the same kind of listing and must report the loaded core and a loaded group.

`spec-selinux-erase.sh` runs the `ai-tools-selinux` `%postun` the same way, its body read as RPM parses it (`rpmspec -P`
where the host has it) and run under `/bin/sh` with the session reader and the store tools stubbed as recorders:
a `live` and an `unreadable` reading make no store write, a reading that flips to `live` during the lock wait is the one
the run acts on, and `none` reverts each installed agent's declared paths once per manifest, then sweeps, unloads
and restores in the order [confinement](confinement.rule.md) states, the account's trees through the walker at their
canonical paths where it is executable and through `restorecon` where it is not, with the gate's test rewritten
as the control under which a live reading writes the store. The printed restore line is run through the stub, so a tree
name carrying a space is held to reach `restorecon` whole. `spec-scriptlets.sh` beside it reads the spec as text
for what source order shows: the `declare -F` guard on every library function a scriptlet calls, no agent `%preun`
nulling the relabel helper's stderr, the `%postun`'s session read and agent revert ahead of its first store write,
the `%post`'s walks at their canonical paths with no session reading and the agent relabel after the lock's release,
and the escaping rule the spec's preamble states, held against the parsed text where `rpmspec` is on the host.
`spec-atr-names.sh` runs the `ai-tools-base` `%pre` the same way over a fixture tree of the names `atr` takes: each
of this project's forms passes, the stub in each compression `man` reads among them, each foreign entry exits 1 ahead
of the account creation, a page that adds lines after the stub's request, the compressed stubs failing their tool's `-t`
and a page past the stub's size, compressed or decompressed, among them, and the refusal does not call `systemctl`
and names the check of the relabel watcher and the start of the watcher and the relabel run to run once the transaction
ends, since a start inside it would let a run fire while rpm places the packages ordered after base. On a host whose rpm
creates the account from the `sysusers.d` file itself (Fedora 42 and later), the sysusers macro expands to an empty
line, so the file notes that the body has no account step and does not read the order against one there. A stub is
a shell function, which a command named by its path bypasses, so the body is read first for a command run from a system
directory by its path, beside a control, and is not run where one is found. The command directories the shadowing loop
reads are held to `install.sh`'s `ATR_COMMAND_DIRS` where the tree carries it, which an image's installed source tree
does not, and are pointed at the fixture, where another executable named `atr` in each of them refuses under `MSG-E7B3`
and this project's own entries pass. A compressed stub read without its tool on `PATH` is refused under `MSG-V2H5`,
naming the tool, beside a plain stub that passes with none, and the file holds the package to the `Requires(pre)` lines
that place the gzip reader's tools ahead of it.

`claim-notice.sh` reads `require_open_project_root` out of the checkout's `ai-tools.sh` as text and drives
the owner-only refusal over a table of root modes: each mode without a group or other bit refused under the code
for a first claim or for a listed project, with exit 1, beside a `750` root that passes as the control, a mode
the owner-side read could not make passing, and the leftover-directory name of `projects create` cleared for that root
alone.

`postupgrade.sh` is that same reconciliation seen from the RPM side: `atr admin system post-upgrade` end to end,
from dispatch through the registry to each treatment (see [providers](providers.rule.md)
and [claude-settings](claude-settings.rule.md)). It asserts which treatment each file got — the settings JSON merged
with its permission rules intact and a dated `.bak` written first, `operator.conf` reported and byte-identical
afterwards, its merge opened against a root-only merge copy with the host's values carried in, present only while
a merge is pending, so `OPERATORS` is not among the differences, the sudoers grant shown and neither written nor dropped
(its fixture is a grant of everything to everyone, so a silent adoption fails loudly), a kept file the registry does not
name found by its directory with neither a value nor the copy's content printed, the removal command offered only
where the file mentions every option the copy documents and carries the same comment prose (a re-wrapped comment is
the same prose, a reworded one is not), a copy dated before the installation named as such, a copy byte-identical to its
file reported as such with its removal offered, earlier `.bak`/`.shipped` copies listed in the order they were made
and left in place, and an ask entry the kept `settings.json` lacks named with no `.rpmnew` waiting and the file left
as written, a key an agent's managed file lacks against its shipped copy named with the `sudoedit` merge and the file
left as written, the rules a kept `settings.json` lacks named while a reordered list, a moved key and regrouped hooks
are not, a provider list an earlier release wrote bare rewritten with no `.rpmnew` waiting while a name no installed
manifest or rule set matches stays as written, and `--check` held to the record stream `ai-tools-records(5)` states —
one row per finding under its code with the item its collector gives, read by column name off the header, exit 4
with a finding, no output and exit 0 on a clean host, the no-action findings under `--all` alone, and one `error` row
and exit 5 for a collector that exits non-zero, driven by sourcing the helper with `cut`, the copies collector's last
stage, a shell function that fails — and no write — plus the property every case shares: the `.rpmnew` survives the run
and is named as the operator's to delete, the case where the merge leaves the two files matching included. Every run is
under `setsid`, so each prompt takes its own default: that is the unattended behaviour and what makes an interactive
command reproducible. The agent-side half of the pair is already deployed: `boundary/access.sh` covers `settings.json`
and the helper directory, `boundary/providers.sh` and `boundary/filters.sh` cover `operator.conf`,
and `boundary/sudo.sh` covers the grant, so no input this command reads is agent-writable.

`admin-commands.sh` pins the seam that lets a provider package add a domain to `ai-tools-admin` (see
[providers](providers.rule.md)). What it drives is a dispatch that **execs a file as root**, so every assertion targets
a way discovery could widen the surface: a group-writable or non-root-owned fragment, a group-writable directory,
a fragment claiming a name base owns (driven with `system` and `status`), and a basename outside the domain charset are
each driven and asserted to leave the command surface smaller, with the refusal reported — and a path-shaped command
name must read as an unknown command rather than reaching an exec, since membership of the discovered set is the gate
and not the string. The positive half is the same contract from the other side: a trusted fragment is exec'd
with the remaining arguments intact, and `--help` lists exactly what dispatches, summary included, because a help
and a dispatch that disagree is the failure one discovery function exists to prevent. Fixtures are root-owned
by construction — anything else is untrusted, which is the point — and the deployed helper reads them
through `AI_TOOLS_ADMIN_COMMANDS_DIR`. Its boundary half is in `boundary/providers.sh`: the agent cannot write
the directory or any fragment in it.

`admin-operator-add.sh` pins the other reported decision that command makes: the line `operators add` closes
with, naming which of the two operator shapes the enrolment produced. The verdict is read out of `sudo -l -U`,
so what the file drives is the direction that misleads — a sudo which fails for its own reasons must read
as *undetermined* rather than as a verdict about the account, since an administrator acts on that line at the moment
of the decision and a false "no grant" sends them to a `--for` workflow they do not need. `sudo` is stubbed as a shell
function and the helper is **sourced** rather than run (its root check and its dispatch are guarded for exactly
that), so one function is driven with no host to administer and no state written anywhere; each case runs in its own
`bash`, because the helper and the harness both declare `SANDBOX_USER` readonly. Its second section covers
the enrolment's other edit — the guard line that sources the PATH ordering fragment, which is what ranks the wrapper
ahead of the nvm shims — by driving `wire_init_file` against fixture files in the testdir. Two of the three assertions
are about a file the command **creates**: `~/.bash_profile` is what bash reads at login, so the fixture home is run
through a real `bash -l` to assert the account's `.bashrc` is still read through it, and a file the operator already has
keeps its content and takes one guard line however often the accumulating `operators add` runs.

Its third section covers the enrolment's first step, `ensure_config_home`: the account's `~/.config` is
where the allowlist is seeded, and a first enrolment that cannot write one is refused with the host unchanged
([cli-grammar](cli-grammar.rule.md) spells the command; the helper's header carries the ordering), so what the directory
costs and who decides its mode are both asserted. The host's umask decides that mode, which is driven by running one
function under two umasks, while an existing `~/.config` keeps whatever mode the account gave it. The default-yes
confirm is answered **without drawing it** — `AI_TOOLS_ASSUME_YES` for the yes cases, a stubbed `ai_tools_msg__confirm`
for the declined one — since a prompt that reached `/dev/tty` would block the suite until the per-file timeout killed
it; the one case that must answer from the default runs under `setsid`, which is the unattended enrolment and the reason
the default is yes. The two refusals complete the set: a declined prompt and a `~/.config` that is a file each report
their code and return non-zero, which is what makes `op_add` refuse.

`admin-status.sh` pins the root report's Node line to the same verdict the CLI renders: the helper is sourced
with the resolver's hooks and `AI_TOOLS_LAUNCHER_DIR` at fixtures, and the line is asserted to name the version a link
points into, to report links that disagree with each agent named, and to claim no version for a link outside
the versioned shape — so the two reports cannot name different Node versions for one host. Its Provisioning section is
driven against the same fixtures: an enabled agent without its link reads as missing although the launcher directory
holds a base file, which is the state every installed host is in, and a present link reads as provisioned. Its closing
section drives `status` whole with the host-reading sections stubbed, over the same exit fold the CLI's test pins:
a counted fault exits 4, the service registry's readers removed after the library loaded (its include guard keeps
`status`'s own re-source from restoring them) exits 5 under `MSG-V6N9` with the later sections still printed,
and a fault beside that exits 5. The Entrypoints, Version and managed-files sections are driven directly over the loaded
libraries, since `relabel.lib.sh` has no include guard: each reader they call, removed, prints one unreadable line
and counts it, the Node line then does not claim a link read, and Entrypoints without a pin reader still names
a mislabelled entrypoint from the live label reader, stubbed to report one, while the real reader with a function it
calls removed reads as an unreadable label reading and never as inactive SELinux. Its Caches case pins the count this
report keeps and the size it reads with `du` over a fixture home.

`path-order.sh` pins where an operator's shell finds an agent launcher (`path-order.lib.sh`, see
[launch](launch.rule.md)) — the reading `operators add` asks with, `atr status` re-checks
with, and `ai-tools-admin system bootstrap` reports from. What gives it teeth is the direction each answer sends
an operator: a launcher resolving to a file other than the wrapper means typing its name starts an **unconfined** agent,
so a verdict reading that state as fine would turn the one question standing between an operator and an unsandboxed
session into a formality, while one reporting a shadow whenever a probe could not be read would teach them to ignore it.
The truth table is therefore driven whole, in both directions, and so are the two inputs that reach a shell
or a terminal — the launcher name interpolated into a command run as another account, and the path that command prints
back. The answer is compared with the wrapper by file identity, so the fixture holds the wrapper reached
through a merged `sbin -> bin` alias, which must read as the wrapper, beside a copy and another binary, which must not.
The repoint a rename owes a deployed host is the other half: it is the one edit this project makes to an operator's
shell init without asking, so what is asserted is the bound on it — one path token, inside a line this project wrote,
with the rest of the file byte-identical, a file naming neither path untouched, the mode preserved, no sidecar written,
and a second pass a no-op. The decision is pure and the probing separate (the split `confinement.sh` drives),
so the file drives the table with no account to probe and **without root**; the two impure readers are driven with their
dependencies stubbed as shell functions, which is also how the publishing contract is asserted from a real caller
under `set -u`. The per-operator report is pinned with them, in both directions: a shadowed account is named with its
launcher and the binary that wins the PATH search, and an account in any other state — one whose reading could not be
taken included — is named by no line, so the report names an account only where typing the launcher starts an agent
outside the wrapper.

`agent-installs.sh` pins which agents a host carries besides the sandbox's (`agent-installs.lib.sh`), the reading
`install.sh` and the `ai-tools-base` `%post` report from. What it holds is the shape of a host: on a usr-merged host
`/bin` and `/usr/bin` are one directory, so one file answers to two spellings and must report as one install
with the other spelling beside it, while two separate binaries are two things to decide about. Where `/usr/local/sbin`
is merged into `/usr/local/bin`, the file found there is the wrapper and reports nothing, while a copy of it is
a separate binary and does. The inputs that must yield no line are driven with them — a launcher name outside
the charset, a file without the executable bit, a directory that is absent, and a path no package owns, which is
what the owner lookup gives a host without rpm. The search takes its directories as arguments, so the fixtures are
a tree the file builds; it needs the executable bit to be **visible** there, which a noexec mount and a label
that withholds execute each hide, so it probes the directory the fixtures live in and falls back to one beside
the operator's home.

**A test that sources the CLI copies its arguments aside and clears the positionals first.** `ai-tools` carries
a sourced-guard, so `unit/sandbox.sh`, `unit/cli-agent-set.sh` and `unit/unclaim.sh` load it to reach its pure helpers
without running the gates or the dispatch — and the top level it does run reads the command off `"$@"` and then shifts
that command's own tokens away. A probe that leaves its arguments there has the CLI parse the first as a command
and consume the rest, so the helper's own argument is gone by the time the probe reads it; one that clears them
before resolving the path it sources loses the path the same way. Both abort the inner shell under `set -u`, and a probe
reading that as "not sourceable" **skips**, which `run.sh` reports as no coverage rather than as a failure. So the shape
is `cli="$1"; <args>="$2"…; set --`, then `source "${cli}"`, and the skip is reserved for the statuses the inner shell
raises for a partial install — every other non-zero fails, naming it.

`launcher-target.sh` pins the versioned launcher re-link (`ai_tools_providers__relink_launcher`, see
[providers](providers.rule.md)), the write that points `<version-dir>/bin/<launcher>` at the executable an agent's
`launcher_target` names. The file the chain ends on is the one `execve` transitions on, so every way a target could take
the chain somewhere else is driven and asserted to leave npm's own link as it was, with an empty stdout and the code
on stderr: a parent-directory component, a symlink resolving outside the version directory, a missing target, one
without the executable bit, a directory, a target the declared pattern does not cover, a manifest that does not declare
a pattern, a pattern `=~` refuses to parse, a pattern the relabel's containment refuses although it covers the target
as a raw regex (an alternation, a group, no literal head, a head that is a class), a regular file at the launcher path,
and an unwritable `bin` directory (skipped as root, which writes it anyway). The accepted case is read
through `realpath`, the chain a launch reads, and asserted idempotent on a second run and re-linked after npm's link is
put back, since the step runs after every install; a version directory that is itself a symlink and a symlink inside
the version directory resolving to a file inside it are pinned as accepted. The containment predicate the re-link shares
with the relabel (`ai_tools_providers__is_entrypoint_fcontext_valid`) is driven here over its truth table,
against the shipped Node versions root, and in both directions of its root argument. It is pure — the version directory,
launcher, target, pattern and root are arguments — and runs without root; its fixtures need the executable bit visible,
so it takes `agent-installs.sh`'s probe and fallback. One property there belongs to the two provisioning **scripts**
instead: the re-link must precede the stable symlink's repoint, since the repoint fires the relabel watcher and the pin
records what that link resolves to, so a repoint made first would pin the entry file npm wrote, and the next launch
would refuse the toolchain the updater had just installed correctly. Driving it would take a real `npm install`
of a shim-shaped package and a live handback socket, each half being covered already (`integration/symlink-helper.sh`,
`integration/entrypoint-pin.sh`), so it is read as source order in the updater and the bootstrap, ahead of the fixture
cases and their skip. An anchor the read no longer finds **fails**: a refactor that moved either call is
when the invariant most needs re-asserting.

`toolchain.sh` pins the residue readers and the package removal (`toolchain.lib.sh`, see [updater](updater.rule.md)),
in each one's fail direction: residue is asserted to be exactly the installed-not-enabled-present set over a synthetic
manifest pair and a fixture tree — an enabled agent's package does not appear in it, a manifest the trust predicate
refuses does not, a version directory outside the semver shape is not read, and an empty enabled set under a `fault`
verdict does not yield any residue, beside a declared-empty set as the control that yields every installed agent —
and the link reader the same from the operator's vantage. The writer is driven with `npm` stubbed in the fixture
version's own `bin`, where the library puts it first on `PATH`: it refuses an enabled agent's package with no npm call,
defers a package a live process executes from (the `/proc` collector stubbed to say so, the pure predicate driven
over its table and against this shell's own executable as the live control — which reads `/proc/$$/exe`, a link
`ai_tools_t` does not grant, so the control fails when the file is run as the agent and belongs to the root run), issues
exactly one uninstall with the version directory as the prefix for a removal and names the state directory it leaves,
and reports an uninstall that left the directory. Like `launcher-target.sh` it needs the executable bit visible
and takes the same fallback, and it reads the updater's order as source: the removal precedes `install_packages`,
and the classification of the agent set precedes the copy repair and the Node install. `bootstrap.sh` reads
the bootstrap's the same way — the removal after the agent choice and before the version resolve, the first network
step, with the refusal of an unresolved agent set between the choice and the removal. The two launch tiers are driven
where each gate lives: `launch-wrapper.sh` refuses on a fixture link for an agent the fixture manifests install
and the fixture `operator.conf` does not enable, before the executable resolves and fail-closed on a missing library,
and `integration/ai-tools-run.sh` refuses on a package planted in `v0.0.1` for a synthetic manifest read beside copies
of the deployed ones, with the package gone as the control. The same file drives the shim's provider-list refusal
through a fixture `operator.conf`, with this host's enabled agents written prefixed as the control. `cli-agent-set.sh`
reports and counts the same link. The link's third reading, the Node version its target names, is driven in the same
file in its fail direction — a disabled agent's link, a target outside the versioned shape, one naming another launcher,
and an absent link each yield no version — and the pure verdict both status reports render their Node line from is
driven over its table, the stamp's version carried only where it differs from the links'.

`cache-cleanup.sh` pins the cache remover and the launch step (`cache-cleanup.lib.sh`,
[ref-section-z4t8](updater.rule.md#ref-section-z4t8)). The remover runs outside the confined domain, so every case keeps
a canary directory outside the fixture home, owned by the sandbox account, and asserts it intact: a link as the target,
links inside the tree, and the swap race, where a loop running as the account flips a deep directory for a link
to the canary with direct renames while the remover walks, 20 times. The same loop against a removal that checks
for a link and then lists the directory by path is the control, recorded with `note`: it shows the race is reachable
on the runner, and a race that did not fire there does not fail the file. Each refusal is driven -- root
and the projects user as the caller, a group-writable and a symlinked home, a symlinked parent, an undeclared group,
a non-directory -- and asserted to leave the tree. The pure half runs unprivileged: the launch decision over its table,
the state round trip through the services reader with a forged value read as no value, the status verdict,
and the launch step over a fixture state file and a fixture admission lock with the removal stubbed: the cleaner holds
the lock shared once its records are written, a launch beside a held lock skips each due group, one arriving while
the cleaner removes is admitted after it and removes nothing it cleaned, a group a partial removal left due is not
retried under the cleaner's session, an absent lock file leaves the launch unadmitted, a session the manager lists
with the lock free is skipped as a session and an unreadable listing as unknown, and a writer holding the state lock
makes the due test wait and read the fresh cleanup it then holds. The removals need root, which builds the root-owned
fixture home the trust predicate accepts and runs each one through `as_sandbox`; against a source-tree library they
skip, as `sandbox-exec.sh` does.

`sandbox-exec.sh` pins the execution boundary (`sandbox-exec.lib.sh`, see [updater](updater.rule.md)), the one route
by which a root process runs a file the sandbox account can write, and every assertion is a way that route could hand
the account more than the command: each refusal is driven — a caller that is not root, `root` or an operator named
as the target, a name outside the account charset, a bound that is not a whole number of seconds — and the child's
properties are read from inside the child, against a control where one is needed: it runs as the account, `/dev/tty`
does not open although the suite's process holds one, a descriptor the suite opened is closed where a plain `runuser`
child inherits it, an exported variable does not arrive, each stream passes the allowlist with a tab kept, the command's
own status and stdin pass, and a command past the bound returns 124 under its code with no process of its session left,
a grandchild included. The identity check is driven from every vantage the suite has: root, the projects user
through `runuser`, and the account itself from inside the child. The library holds the account name the installer
substituted, so against a source-tree copy the child cases skip with the reason named.

`audit.sh` pins the kernel-record section of `ai-tools-audit` ([cli](cli.rule.md)). The trail it reports is one **only
the kernel writes**, so a test cannot produce a record: the helper is sourced (inert by construction), the audit
and SELinux tools are stubbed as shell functions, and fixture records drive the parser. Three properties carry
the weight. The rule the reader keeps is read out of the policy source and compared with the labels the helper holds
a record to, so the two cannot drift apart unnoticed. Every way a record can fail to be this section's — another
domain's, another permission, another object type, no AVC line — is asserted to be dropped, and every field an agent
composes (`argv0`, the path) is asserted to stay data: a counterfeit record line inside a field, a planted separator,
and an over-long value each end up neutralized or marked. And each host state reports as itself, by message code,
so an empty window reads as "no such exec" only where the rule is in force. The classification runs over a synthetic
agent pair, and the manifest map is built through the real resolver where root allows and stubbed elsewhere, asserted
rather than assumed. Its last section drives `main` whole, in a fresh shell per case with the trail at a fixture
directory and every host tool a function, over the outcome matrix: a finding exits 4, a reading that could not be made
exits 5 with the reading named and no clean headline — driven both before any observation (a missing log directory)
and after one (a finding beside an entry that is not a readable file) — and each observed absence leaves the exit at 0.
The live half is `integration/selinux.sh` (`sesearch` over the loaded policy) and the boundary half `boundary/access.sh`
(the audit log and the policy store are out of the sandbox account's reach).

`claude-hooks.sh` pins the reply claude-code's `PostToolUse` hook gives when the root helper prints a NOTICE
([ownership-and-hooks](ownership-and-hooks.rule.md)): the hook's functions are read out of the checkout as text
and driven with the client stubbed as a shell function, where a relayed message code yields one reply carrying
the helper's lines and a relay without a code yields none. It reads the hook's source for the client call and the reply
that follows the handback, and a hook without the functions fails the file rather than ending it on an undefined name.

`codex-package.sh` pins the files `ai-tools-agents-codex-restricted` ships to the seams they plug into, before any host
installs them ([agent-codex](agent-codex.rule.md)): the manifest through the readers that parse it, with its
`launcher_target` and `entrypoint_fcontext` asserted to agree by pattern and, where the executable bit is visible,
through the real re-link on a fixture version directory; the pins file's one pin, with no fragment beside it;
the `codex` launcher as the shared wrapper under its name, a symlink in both install routes with no launch hook
declared; the two managed TOML files as a TOML parser reads them, so a bare key that landed inside a table — the shape
two harness runs measured a pin as "accepted" with — fails here, with every declared hook naming a script the package
ships and the commented operator keys placed ahead of the first table; and the two hook adapters on the measured payload
key sets, the `apply_patch` parser included — over each of the three keys the patch text has arrived under, since
the parser reads them in turn and only the tool name keeps `command` off the `Bash` branch. It reads the checkout,
builds its fixtures, and runs without root; the session hook is driven only in the modes that reach no root helper,
since a `session-start` on a fresh process would call the live handback daemon. Its enablement section is the one part
that needs root: it drives the real resolver over a copy of the manifest — disabled with `AI_TOOLS_AGENTS` unset,
enabled when named, skipped with its refusal reported once the copy is group-writable — and the resolver trusts
root-owned inputs alone, so unprivileged it skips and says so.

`session-env.sh` holds every shipped pins file (`session-env.d/<name>.pins.env.sh`) to the pins contract
([providers](providers.rule.md)), which is a disclosure question: the shim sources a pins file into every agent's
session. Each names an installed agent manifest, sources clean into the array it is contracted to append to, and appends
`--setenv=NAME=value` lines alone, each value a path under `/opt/ai-tools` or a switch — the allowlist that keeps
a credential, a name-only import and a PATH tail out of the file. The checker is driven on fixtures it must refuse (a
name-only import, a token, a PATH tail), so a green run is evidence about the shipped files and not about a pattern
that accepts everything. It reads the checkout and runs without root.

`shared-root.sh` pins the shared-root link and its reverse (`ai_tools_managed_assets__link_shared_root`, see
[shipped-assets](shipped-assets.rule.md)), the step that points codex's admin-scope skills path at the live shared root.
The path is one a host may already hold, so each state it can be in is driven and every state but "absent" is asserted
to leave what the host placed exactly as it was — the entry, its target, the directory's own mode and entries —
with the shared assets linked in under free names alone, and the reverse asserted to remove the managed links and no
other entry. The relabel is held to that same bound from its argument list, `restorecon` stubbed as a shell function:
the links this run placed reach it, the directory holding them does not, since a recursive sweep there would relabel
every entry the host put in it. Pure and unprivileged: the function never re-owns or re-modes what it finds.

`bootstrap.sh` pins the report `atr admin system bootstrap` closes with: which enrolled operators a launcher would not
reach the wrapper for. It is the last thing said before a host is treated as ready, so both directions are driven —
a shadowed account named with its launcher and the binary that wins, every other state named by no line —
along with what the message tells the operator to do, that finding a fault does not become the command's exit status,
and that no init file is written. The DAC-only notice before it is driven the same way over a stubbed reader: each
state prints the notice under its code with that state's remedies, a reader naming no state prints nothing, and neither
changes the step's status. The helper is **sourced**, stopping at the guard before its provisioning, so one
function is driven with no toolchain to install; the libraries are sourced before the stubs, where the include guard
makes the helper's own `source` a no-op and the stubs stand. The reading beneath it is `path-order.sh`'s to pin,
and the paths a case drives are the ones a host presents: an operator's own `npm i -g` under their nvm, and the agent's
distribution package at `/usr/bin/claude` and `/bin/claude`.

`services.sh` pins the service-health registry (`services.lib.sh`) that `atr status` and the launch wrapper's pre-launch
warning share. Two properties carry weight beyond the accessors. The **last-run stamp** is the one input here a non-root
writer controls and it is rendered to the operator's terminal, so every way a hostile or corrupt value could reach
that terminal — a symlinked stamp, a control byte or escape sequence, an over-long or unanchored line — is driven
and must read as *no value*, degrading the unit to `unknown` rather than to a wrong verdict; the one state separated
from that is a zero-length stamp, the file as the package seeded it, which the reports render as a unit that has not run
yet, while a symlink to one, an absent file and any content stay unseparated. And the age reader takes the key it reads
(default `FINISHED`), because the entrypoint pin records a `VERIFIED` time in the same grammar and both must age
through one implementation — so the default is pinned too, a regression there silently turning every existing caller's
age unknown. And the **freshness** mapping exists for a failure a `RESULT` cannot express — every recorded run succeeds
while the schedule driving them has stopped — so the file asserts that a successful run goes `stale` past `max_age`,
that a failed one stays `failed` at any age, that an unknown or future-dated age never manufactures staleness
out of an absence, and that `fired` mode reads recency alone, letting one stamp yield two verdicts (a healthy trigger
beside the failed run it started). The same "the trigger is not the run" split appears for **system** units:
a `Type=oneshot` service is inactive whenever it is healthy, so the file drives its three states from unit properties —
never run reads `unknown` rather than an OK it has not earned, a successful last run reads OK though `is-active` would
say DOWN, and a failed one reads FAILED and needs attention — plus that a unit with no `Type` is still judged
by `is-active`, and that the launch wrapper's filter does not select `ai-tools-relabel.service` (the `.path` already
carries that warning). `systemctl` is stubbed as a shell function, so no real unit is touched.

Its last section covers the **live reading a root caller adds** — the machine transport `atr admin status` reaches
a sandbox-user unit through ([cli](cli.rule.md)). The verdict that reading feeds is the pure
`ai_tools_services__evaluate_stamp`, split out from the probing for exactly this reason (the same split
`ai_tools_confinement__evaluate` makes for the launch decision), so the whole truth table is driven with no manager
to query and no privilege to hold — a test cannot fake root, `EUID` being readonly. Every case is one of two claims,
and both are one-directional. A live reading may only **add** an answer where the stamp declined to give one,
so a caller whose live reading is `unknown` — every unprivileged one — reports exactly what it reported
before the transport existed; and a live `active` is **not** a clean bill, since for a timer it says the schedule is
loaded rather than that runs are happening, so the stamp still decides freshness and a `stale` or `skipped` verdict
survives it. The probe's own gate is asserted from the side that matters: with no sandbox account named, and (off a root
run) for a non-root caller, it is not offered at all — while the **system** scope stays readable by any caller, since
reading that one as privileged would silently stop the launch wrapper's pre-launch warning from checking anything.

`relabel.sh` pins the other manifest-supplied decision with a security consequence: what `relabel.lib.sh` holds
a declared entrypoint pattern to. A declared pattern becomes a `semanage` rule granting `ai_tools_exec_t`, the confined
domain's exec entrypoint, and the containment predicate it passes is the launcher re-link's, whose truth table
`launcher-target.sh` drives, so this file pins what the relabel supplies it: the Node versions root, by value
and as readonly, with the shipped shape accepted under it and a host binary refused — plus that the type is
the library's constant, never manifest-supplied. `ai_tools_relabel__is_operator_conf_valid` is driven the same way,
over the path that becomes an `ai_tools_conf_t` rule: its input is a home read from a passwd entry, so a wildcard,
an alternation, or a bracket expression there must be refused rather than widening the rule to homes nobody enrolled,
and the pattern it builds must escape every dot. It then pins the two pure decisions behind the declared-vs-installed
reconciliation: `ai_tools_relabel__evaluate_entrypoint_reconcile` over its whole truth table — where `stale` is
the verdict that must fail a relabel, being the one cause a rerun cannot clear, and an uninterpretable flag must err
toward it rather than toward blessing a divergence — and `_ai_tools_relabel__is_entrypoint_path_reportable`,
the allowlist that keeps an agent-influenced path from splitting a status line or carrying an escape sequence
to the operator's terminal. Both are pure, so they need no provisioned host; the resolution they consume is exercised
in `integration/selinux.sh`.

The build-output rule beside the project rule (see [dotnet](dotnet.rule.md)) is driven with the manifest reader,
`semanage` and `restorecon` stubbed: the pattern unions the names every installed integration declares in C-locale
order, refuses a name carrying a path or a regex metacharacter (a manifest could otherwise widen the rule past
the directories it names) and escapes a dot; a label registers the project rule first and the build rule second, since
among rules sharing a stem the later one is the match; a build rule the store refuses fails the label rather than being
skipped; a sandbox clone registers neither; and an unlabel drops the build rule it finds by **listing** the local rules
under the project rule — an older name set included, a sibling project's rule untouched, a pattern with a space parsed
whole — so no rule outlives the claim on a subtree the confined domain manages. The project path is a literal inside
both patterns: `ai_tools_relabel__get_fcontext_literal` escapes every regex metacharacter, a label writes the escaped
path, and an unlabel removes the escaped rule and the raw one an earlier label wrote, since a `.` or `+` left bare
widens or breaks the set of paths the rule covers. A label retires those raw rules on an upgraded host, over a fixture
tree, in each direction that would widen or misreport: only a rule whose raw pattern and type this library writes is
removed, a rule of another type is left and named for review, and the paths the removed rule matched beside the project
are relabelled — one reached through a `.` read as `/` included — while a host without a raw rule, or an unlabel
that removed none, leaves them alone. The listing a remove sweeps by is driven over a mixed store: every
`ai_tools`-typed rule is listed with its file-type letter, whatever wrote it, and no rule of another type is; the config
unlabel drops the raw rule beside the escaped one, as the project unlabel does.

Two further sections cover what happens when a rule does **not** register, with `semanage` stubbed as a shell function
so no policy store is touched. The first asserts the refusal carries `semanage`'s stderr, collapsed to one line,
and that it arrives on the **status line** rather than in a variable — the labelling runs inside a `$(...)`
in `ai-tools-relabel-agent`, so a variable set there is gone by the time the renderer reads it, and the assertion is
made through that same capture. It also pins the stream split in the other direction: `semanage`'s stdout must never
reach the caller, which parses that stream as verdict lines. The second drives `ai_tools_relabel__lock` across real
processes — a held lock is reported as held, the contended run proceeds anyway, the lock is released when its holder
exits, and an uncreatable lock file is reported rather than fatal. A third pins the per-agent verdict each agent's
report closes with, which is what `ai-tools-relabel-agent` files for `atr status`: both halves stubbed, over the whole
truth table. Two entries carry the weight — a path that is not installed yet must read as "nothing to label" rather than
as labels applied, and must not fail the run, or every host would report green before provisioning and non-zero
after it.

A fourth covers the **read-only** live-label report `ai-tools-admin status` renders, which answers a different question
from the relabel beside it: what type each agent path carries now, rather than what the last run achieved. Two
properties carry the weight. It must not write — a status command that relabelled the host it is reporting on would
change the state it describes, and would need a policy-store lock to do it — so `restorecon` and `semanage` are stubbed
to leave a marker on disk (both run inside a `$(...)` where a failed assertion would not survive) and the section is
judged on the markers still being absent. And the **field order** is a contract: the consumer reads each line
with a plain `read`, so an unreadable label must report `unknown` rather than an empty field that would shift every
later field left, rendering a type where a path belongs in a report whose whole job is to be believed. `CP_HOME` is
a readonly constant, so the config directory cannot be moved into the testdir; the fixture agent's name is one no
package ships, which makes that half report deterministically as not installed and leaves the entrypoint half to carry
the type comparisons. A function the report calls, removed, returns 3 with no report, apart from the inactive layer's 2,
so a partial load does not read as SELinux off or an entrypoint not installed.

A fifth covers the walks through the descriptor-held walker ([ref-section-e6c6](cli.rule.md#ref-section-e6c6)),
with `ai_tools_relabel__relabel_tree` stubbed to each status it returns: a walker that could not run reaches the caller
ahead of the post-condition, a walk that left hardlinked files passes it and is returned, an entry the walk could not
label fails the function, an unlabel of a name that is not a directory reaches the walker, and one of an absent
directory drops its rules without a walk; an agent config directory's walk over each status gives its `partial`, `skip`
or `bad` line, and its `partial` line precedes the directory's `ok`. The real wrapper is driven through a library copy
whose walker path names a fixture script, over each exit status and the summary line: 25 skipped paths with 20 named,
and a name carrying the summary's own text, which is not read as it. The helper's `report_revert_status` is driven
out of its text over the revert statuses, a 26-path partial revert among them, which must name the first 20, count
the rest and offer its `find` as a listing of the tree now. `relabel-tree.sh` drives the walker itself:
`relabel-tree-harness.py` imports it by path and runs `relabel_tree()` and `main()` with a fake lookup and a fake label
store over the lookup's inputs, the write and its read-back, `<<none>>`, hardlinks, symlinks, the root checks
and the command line; then the real `libselinux` lookup over a name carrying an invalid UTF-8 byte, and the real dry run
over a fixture tree. Its enforcing-host half is `integration/selinux.sh`'s walk rows: a tmpfs tree under per-run rules
where each entry takes its rule's type and a link's target keeps its own, the hardlink sysctl as a boundary row,
the policy's `rename` and `link` grants held to a reviewed table of `(type, class, permission)` behind a classifier
control over synthetic rules, a walk beside a live process of the sandbox account, a revert over a hardlinked file
at exit 4, an invalid UTF-8 name, and a `<<none>>` path. `sessions.sh` pins the reader the policy unload reads on two
properties: each walk function is held equal to `ai-tools-stop`'s through `declare -f`, beside a control
that a one-character change breaks the equality, and every reading that cannot be made reads `unreadable` rather than
`none`, over a fixture cgroup tree, with the strict-mode `IFS` its in-process callers set driven beside the default. Its
boundary half is a type rule, so it is `integration/selinux.sh`'s policy read and `selinux/avc/avc-denials.sh` section
Y, made from inside a session. `relabel-agent.sh` drives how `ai-tools-relabel-agent` closes a run over the library's
status lines: every path at its type exits 0, the control; a config directory left at another type is filed `failed`
and exits 1; a walk that left hardlinked files is said with its count and filed by the agent's verdict; a walk
that could not start is filed `walker-unavailable`, apart from a refused declaration's `rule-not-registered`; and a name
of an entrypoint the file-context database maps to another type exits 0 under its code and is filed `ok` with its
reason. `relabel.sh` owns four properties of the entrypoint's names, over real hard links with the policy tools
and the database's lookup stubbed: every name is counted as one record whatever bytes it carries, and the database's
answer decides a printable one; every declared rule is registered ahead of the first `restorecon` and dropped ahead
of the first revert; the discovery prints a path only where a status line prints it; and a read that could not be made,
of a root, a walk or the launcher's own mapping, returns non-zero and is not read as no file found. The boundary half is
a type rule, a session's link of an entrypoint, which `selinux/avc/avc-denials.sh` attempts as WLK-002.

`entrypoint-verify.sh` pins the pure half of the entrypoint verifier (`entrypoint-verify.lib.sh`, see
[updater](updater.rule.md)). Every assertion targets a way the gate could fail **open**: an absent pin must read
as `unpinned` and never as a mismatch (collapsing them would report a fresh install as tamper, or — inverted — bless
a tampered one); a checksum is accepted only in exact 64-hex shape, so malformed JSON, an absent platform, or a crafted
value yields an empty result rather than a value that could compare equal to a partial observation; a URL template
with no `{version}` slot is refused rather than fetched as-is, since one manifest for every version reads as "verified"
while checking a release it never looked at; and the template charset excludes every character that could carry a shell
metacharacter or a traversal into `curl`. It also pins the public pin path, which `ai-tools status` reads to report
verification state: an agent name becomes a path component, so a name that could escape the pin directory must yield
an empty result. Its pin-reuse section covers the shortcut the unattended callers take (see [updater](updater.rule.md)),
where the failure direction is the opposite of the rest of the file: a reused verdict is indistinguishable downstream
from a fresh one, so each assertion drives a way the predicate could answer a question it was not asked — a changed
checksum, version, or inputs digest, and a pin recording no digest at all. The whole section is guarded on the deployed
library carrying the predicate, because an absent function exits 127, which every negative case would otherwise read
as a correct refusal. The label record written beside it is covered the same way — the shared path guard, a `RESULT`
outside the vocabulary refused rather than filed (an unrecognised value reads as "never relabelled", which is
a different report from the one it meant to make), a reason that is not a token dropped rather than written
where the reader's charset clamp would silently lose it, and a round trip asserted through `services.lib.sh`'s **real**
accessors, since a record and its reader are worth little unless they agree on the grammar. It closes with the one
impure assertion that does not need a vendor: the library refuses a **non-root** pin write itself, rather than letting
it fail on `EACCES`, so the caller can tell "not permitted" from "the directory is missing". The signed-manifest probe
is not driven here — it needs the vendor's live endpoint, `gpgv`, and a 300 MB hash — and its boundary half (neither
the pin, the pin directory, the shipped key, nor the library is agent-writable) is in `boundary/access.sh`.

`assets-verify.sh` is the runtime half of "a set links only under a signature the binding for its name pins"
(`assets-verify.lib.sh`, see [shipped-assets](shipped-assets.rule.md)). It drives the installed library, as root,
over a set it signs in the run with a throwaway key — so no signed fixture and no secret is committed, and the "signed
by a key the binding does not name" case is a second key made the same way — through the root-only bindings hook,
and asserts each refusal of the status contract under its code: every way the inventory stops describing the tree reads
as a mismatch, every input that is absent, over its bound, untrusted or unmatched by the binding reads as unverified,
and the control set verifies and prints its signer's primary. The operator directory is driven in both directions:
a name that has no shipped binding reads its operator binding and verifies under it, a shipped name is decided
by the shipped binding whatever the operator directory holds beside it, and a group-writable or absent operator
directory refuses the operator-bound name alone. The pure predicates (the set-name and signer grammars) are driven
as tables first. Its boundary half is `boundary/assets.sh`. `assets.sh` drives the resolver the verifier feeds
(`assets.lib.sh`) the same way, over sets signed in the run through the shared recipe in `lib/asset-signing.sh`: each
refusal of its predicate table is asserted on the record stream as its reason token and on the links left behind,
with a sibling or a control linking beside it, and the view transaction's guarantees are driven where they can fail --
a repoint read by a loop that must not find the name missing, a seeded copy and a foreign link surviving, a link removed
once its set stops verifying, a second run waiting on the lock, and the plan leaving every file as it was.
`admin-assets.sh` drives the `assets` verbs and the Assets section of `atr admin status` through the sourced helper:
each refusal leaves `operator.conf` byte-identical, a write leaves a `.bak`, `enable --set` writes the valid assets
and reports the rest, and the exit fold is asserted for each of its outcomes. `managed-assets.sh` drives the seeder
and the withdrawal pass (`managed-assets.lib.sh`) over the properties its own header numbers, the integration binding
among them; each is one whose failure in a package scriptlet is silent.

`handback.sh` covers the handback daemon's own record, and what it asserts of the session unit is the fail direction:
an unreadable cgroup leaves the field **absent**, and a newline in an agent-named path is replaced by the sanitizer,
so it does not open a second session-unit field in the newline-delimited protocol. The value's own reader is driven
with it, because the cgroup component it reads is a directory name the kernel lets the sandbox account choose: each
character class systemd itself may put in a unit name must be **accepted** (or the allowlist rejects a real host)
and each shape systemd would never produce — an escape sequence, a control character, a space, a component shaped like
a field assignment, one over `UNIT_NAME_MAX` — must read as no unit **and** be recorded at `WARNING` with the peer pid,
while the routine absent case stays silent, or the record stops marking anything out on a host with peers outside a user
manager. The sanitizer is asserted over the **message** too, driven through the pure builder, so the property belongs
to the function assembling the protocol bytes and not to the discipline of its callers. The transport case skips
where an `AF_UNIX` **bind or** datagram send is refused — a confined session is such a host — and the skip covers
the bind rather than sitting beside it, since a raise there would cost every later case its result and read
to the harness as a driver that never ran.

`selinux-groups.sh` pins the optional-group registry (`selinux-groups.lib.sh`, shared by `ai-tools-admin selinux`
and `install-selinux.sh`), read from the checkout where there is one, since the library does not carry a token
substitution: the four-field accessors (including the `stability` field, guarding the regression where a fourth pipe
field bleeds into the reason), the validity predicate the `selinux groups enable` gate depends on (an unknown name is
rejected), and the `is_experimental` predicate agreeing with the field (it decides whether `selinux groups enable` loads
a shipped module or refuses and points to the source workflow). It then pins the compiled-module version readers
`install-selinux.sh` consults before `make` or `semodule` sees a `.pp`: the version is read from fixture headers this
file writes byte by byte (a module at the range's top, one newer than the range, one older, a corrupt header, the tag
inside a text file, a missing file), the range from a stubbed `checkmodule`, and the predicate over them holds to its
three answers — within the range, outside it, and unreadable, which is never either of the other two. The checkout's own
build and the real `checkmodule` are read as controls that the readers parse libsepol's output, and whether that build
loads on this host is a `note`, since it is a host state. And — because the shipped set is derived from the registry
(`selinux/policy/shipped-modules.sh`, the list the spec's `%build` and `install.sh` compile; see
[confinement](confinement.rule.md)) — registry↔shipped-set lockstep: the derivation yields a non-empty set holding
the core, every name on it has a `.te` source, a group is on it exactly when the registry marks it **stable** (an
experimental group on the list would ship unaudited; a stable one off it has no module for `selinux groups enable`
to load), every policy module on disk is either a registered group or a **layout module** some shipped integration
manifest declares (`selinux_layout_module`) and is then on the set, and no compiled `.pp` is tracked anywhere (a tracked
one was built on some other host's headers). The lockstep half reads git track-state, so it needs the checkout. Its
installed-host counterpart is in `integration/perms.sh`, which asserts the staged package directory holds that derived
set and no other file, at the modes the RPM ships; the container self-test asserts the same set against the built
`ai-tools-selinux` RPM with `rpm -qlp`. It also pins the former-module seam: each group split out of the old
`ai_tools_netcore` module names it as its former module, the reverse read yields both groups (the set a swap loads
in the old module's place, or a host loses the half it did not ask for), a group without a former module reports none,
and no former name collides with a current group's module — the swap would otherwise unload a live group.

It closes with the registry's one impure accessor, `ai_tools_selinux_groups__is_loaded`. `semodule -l` needs several
writes to deliver a few hundred module names, the listing the early-exit reader rule
[ref-section-d9x2](shellcheck.rule.md#ref-section-d9x2) describes, where a search reading the pipe can read a loaded
module as absent while `semodule` is still writing. `semodule` is stubbed as a shell function emitting one line
per `printf`, so a single-write listing cannot hide the regression, and the probe is driven 25 times because one green
run is not evidence about a race. The module probe behind it is held to a whole-line match of the name as written,
a regex metacharacter included, and an empty name to not loaded over a listing `semodule` refused.

`sweep-bound.sh` pins the bound every agent's Stop sweep puts on its walk
([ownership-and-hooks](ownership-and-hooks.rule.md)): over a fixture, `-cnewer` against the marker selects a file
renamed into the tree and one moved in from another filesystem, each dated before the marker, while `-newer`,
the control, selects neither and a file untouched since before the marker is selected by neither. A directory moved
in is selected without the older file inside it, the control; the session sweep library's walk, sourced
from a token-substituted copy of the checkout's libraries with the handback client stubbed, must then offer both, each
once, leave a skipped tree inside it unwalked, and print the count of what it offered. A stop run through the library
must set the marker to a time inside the run and must not leave another file in the state directory, and a run
the stubbed client kills mid-walk must leave the marker where it was and no file behind, as must a run whose socket is
down; a file written during a run must be offered by the next, which a marker stamped at the walk's end fails. A failed
call is left out of the count and logged, and does not hold the marker: the next stop run does not offer the refused
path, and a session-start run does. The interrupted-session notice's command, run through a `printf` recorder, must pass
a project path carrying shell syntax as one argument, and under a UTF-8 locale must hold printable ASCII alone
for a name carrying a multibyte character or a Unicode control, the logged copy included; a planted `.sweep.??????` file
must survive a stop run and not a session-start run. It then reads the library's source for the bound, and each agent's
session hook for the library it sources. The cross-filesystem case needs a writable directory on another filesystem than
the testdir's, and skips naming that otherwise.

`fcontext-twins.sh` reads the policy sources and requires every file-context rule under the sandbox-clone area to appear
under both `/opt` and `/var/opt`, with the same tail and context. A host reaches one of each pair, decided by whether
its `file_contexts.subs_dist` aliases `/var/opt` to `/opt` (the note in `ai_tools.fc`), so `integration/selinux.sh`
on EL10 passes with the `/var/opt` half missing. The check reads the sources to catch that on any host, and a control
asserts the reader matched a rule before the two sets are compared.

`pipefail-readers.sh` holds the shipped scripts and the test tree to the early-exit reader rule
[ref-section-d9x2](shellcheck.rule.md#ref-section-d9x2) and to the collector reader rule
[ref-section-u5t7](records.rule.md#ref-section-u5t7) through `tests/lib/pipefail-readers.py`, which reads shell source
for an early-exit reader after a pipe and for a `wait` that reads a process substitution's exit status. A fixture
for each proves the scanner on every shape it reports and every one it leaves alone: a `wait` whose status `|| true`
discards, one for a `&` job and one for a `coproc` are not reported. The scanner reads text and not control flow,
and its header lists what it does not follow, a PID handed to a function among them, so a clean report bounds the shapes
it names and is not a proof. Over the tree the scanner must report the `wait` in `ai_tools_records_base__read_collector`
and the one in `system layout reconcile`'s deadline loop, once each, which is the control that it read the tree
for the shape, and no other. A walk or a scan that did not complete fails the file.

**`integration`** — checks that need a completed install and the running system (`perms.sh`, `wrapper.sh`, `hooks.sh`,
`symlink-helper.sh`, `entrypoint-pin.sh`, `handback.sh`, `cli.sh`, `cli-flags.sh`, `ai-tools-run.sh`, `systemd.sh`,
`selinux.sh`, `typesafe.sh`): installed-artifact ownership/modes, sudoers syntax, the wrapper launched end-to-end (its
allowlist gate, `!`-exclusion refusal, fail-closed load of the gate library and, through it, of `safe-paths.lib.sh`,
and consultation of the protected-paths backstop on the launch CWD), the handback `socket → daemon → helper` chain
(including its negative paths — unknown verb, wrong/empty/non-absolute/control-character args, an out-of-allowlist
CHOWN, and a `SYMLINK_REMOVE` of an enabled agent's link all refused), the launcher symlink helper's repoint and removal
forms (`symlink-helper.sh`: the removal accepts only a launcher an installed, not enabled manifest claims, driven
on a fixture launcher's link in the live launcher directory), the CLI principal guard (refuses root and the sandbox
account), `ai-tools-run`'s `AI_TOOLS_AGENT_EXEC` / `AI_TOOLS_PROJECT_DIR` re-validation and its entrypoint gates (a bad
value — or an entrypoint that does not match its pin — is refused before any session launches — including a real sibling
binary in the same versioned `bin` directory, which is refused because no enabled agent manifest claims that launcher,
and a non-semver version directory) plus its pinned session-confinement properties
(`RestrictNamespaces`/`NoNewPrivileges`/`UMask`) and its refusal of a launch from inside a user namespace the sandbox
account creates, every enabled agent's session pins (read through the deployed resolver, so no agent is named,
and asserted by **sourcing** each pins file into the two arrays it is contracted to append to, so a file that stops
appending or appends to a renamed array fails rather than silently costing every session that agent's environment;
claude-code's three by name, with its fragment asserted to carry none of them), the shim's sourcing order read as source
(the integrations, then every enabled agent's pins, then the launching agent's fragment — no refusal the shim can be
driven to reveals it), the `settings.json` hook, deny-rule and ask-rule declarations, and SELinux labels (the
`claude.exe` entrypoint — the one the stable launcher resolves to first, then every copy a kept version directory holds
— and the handback daemon binary). Every assertion about the shim lives in `ai-tools-run.sh` beside it — its input
validation, the unit properties it pins, and the session env it sources — so a change to the shim has one file to answer
to; `handback.sh` keeps the bridge and the entrypoint label. `selinux.sh` asserts the confinement layer is enforcing:
when the `ai_tools` module is loaded the system is `Enforcing` and neither `ai_tools_t` nor `ai_tools_handback_t` is
marked permissive; it skips when the module is absent (the layer is optional). It also holds the entrypoint assertions
that need a labelled host — that each agent's declared file-context rule still covers what its package installed,
that the relabel's names read does not report a finding for an installed entrypoint inode and the file-context database,
read apart from the library, maps each of its names to `ai_tools_exec_t`, with a `setfiles -n` dry run over the package
reporting neither a conflicting specification nor a change to one of those names, that the entry type sits on the names
a manifest declares alone, that no link in the exec chain carries a type the confined domain may manage,
and that the loaded core module audits an in-session exec of the entrypoint, read with `sesearch` and skipped without
it, beside the handback domain's grant to open the agent's temp type and its holding no `relabelfrom` on any type —
and, where the `ai_tools_dotnet` layout module is loaded, the build-output labelling that only libselinux can answer:
a path under one of the module's directories resolves to `ai_tools_project_build_t` and every other clone path
to `ai_tools_project_t` (the rule precedence the narrowing rests on, read with `matchpathcon`), and a `bin/` directory
created in the sandbox area by `unconfined_t` is born on the build type with no `restorecon`. It closes by reading
the live type of **every** enrolled operator's `~/.config/ai-tools`: the rule is per account, and a subtree without it
denies the root helpers the read that resolves a path's owner, so that operator's projects stop being handed back while
every DAC assertion stays green. The `ai_tools_t` transition and the `buildexec` execute grant need a session,
and `selinux/avc/avc-testsuite.sh` probes them. `systemd.sh` is the single home for unit checks:
`systemd-analyze verify` on each shipped unit, plus enablement in the correct instance — the `nvm-update` timer
in the sandbox account's own `--user instance`, the relabel watcher and handback socket in the system instance.
The handback chain cannot use the `AI_TOOLS_ALLOWLIST` override — the live daemon execs helpers with its own
environment, so the helper reads the **real** allowlist — and the automated suite may not write that allowlist,
so `hooks.sh` asserts only what the deployed `settings.json` **declares** (the hook entries, the deny rules, and the ask
rule for the typesafe command where it is installed) and the hooks themselves run in the manual script, inside
the project it claims. The same file reads codex's `requirements.toml` as codex parses it (a TOML parser, so a bare key
that landed inside a table is not read as set) and pins the sandbox-mode pin, managed hooks only from the root-owned
directory, and the four hook declarations against the installed bodies. That file is `%config(noreplace)`, so the copy
this reads is the one that drifts: the approval policy, the login method and each hook's own timeout are therefore read
here as well as in unit, and the two states are told apart — a key the file does not declare at all is a file predating
it and fails with the pristine copy named, while a value that differs is the operator's tuning and is noted;
`wrapper.sh` asserts each installed launcher is a symlink to `ai-tools-launch`, and closes with the codex launcher
in whichever enablement state the host is in, holding the stable launcher symlink and the resolver's enabled set
to agreement ([agent-codex](agent-codex.rule.md)). The wrapper test stays hermetic by pointing `HOME` at a `/tmp`
testdir (the wrapper keys its allowlist off `${HOME}`) and runs the wrapper under `setsid`, so it never touches the real
allowlist or fires a claim prompt. Run as root.

`cli-flags.sh` holds every `ai-tools` command and every option `ai-tools(1)` documents to what it **achieves**, and its
rows do not read message text, so the command surface can be respelled with the file unchanged
([cli-grammar](cli-grammar.rule.md)). A row names a command by a key that `lib/cli-spelling.sh` turns into today's
tokens ([How a test names a command](#how-a-test-names-a-command)), drives the deployed CLI as the projects user
with `lib/cli-stubs.sh`'s `sudo` shim first on its `PATH`, and reads one of three channels: the helper call the CLI
made, with its arguments and the directory it was made from (the shim records every `sudo <helper>` and execs a stub
of the helper without elevating the CLI — the CLI resolves `sudo` by name and already runs unprivileged, so the shim is
not a hook and the CLI carries none for it); the registry or filesystem state left behind, read through the deployed
`conf.lib.sh` and fixture repositories; or the exit status, paired for a refusal with an empty call log, which asserts
the ordering rule that a refused command does not call `sudo` first. Every run is under `setsid`, so a default-NO prompt
declines and `--yes` is observable as the call that then happens. The file closes by extracting the options the page
documents, with `man.sh`'s extractor, and fails on any option without a row and on any row driving an option the page
dropped. A rename edits the spelling table alone, and the file green before and after is the retention proof.

The assertions name what a row expects, so a change no row names — a helper call gained, an exit code moved, a mode
a walk left different — passes them. `AI_TOOLS_CLI_FLAGS_TRACE=<file>` closes that: the file then also **records** every
row (its key-form label, exit status, the whole call log, and a digest of the registries and the fixture tree), headed
by a surface digest read from the CLI source — per command key, the option arms its parser accepts and the gating tables
that list it, plus any dispatch arm no key reaches — so a command that gained an option or a gate shows without a row
for it. Fixture paths, account names and the generated clone names are written as tokens, and commit ids and times are
left out, so two traces from the same host compare with `diff`: one recorded on `develop`, one on the branch
after `install.sh` deployed it, and an empty diff is the statement that every outcome a row or the digest observes is
unchanged. A difference the ticket lists in advance is expected; any other is a regression.

The claim's rows pin its contract end to end: under `--format tsv` stdout is exactly empty where the claim does not
write a row and is decoded whole, header and rows, where it does, with the page on stderr; the exit follows the fold
`ai-tools-records(5)` states, with a root step's failure driven through `cli_stub_fail`; and without a terminal
the relabel runs only with `--yes`, whatever `AI_TOOLS_ASSUME_YES` holds, a secret-named drift path is marked `[secret]`
under a fixture patterns file while a plain one is not, and a file on both drift lists takes the group question only
when the relabel ran, driven over a fixture root `chcon`'d to the project type and skipped where SELinux is
off or the fixture path has no default label.

The file pins its own umask. A umask is process state the CLI inherits through `runuser` (whose PAM stack carries no
`pam_umask`), so the rows and the trace run under 022 whatever the host's login default, which is what makes a trace
comparable across hosts and keeps a fixture readable by the account a row runs as. The verbs whose result a umask could
change — a create, which sets its modes outright, and a clone, born private and then opened — are then re-driven
under 077, 027 and 002 and held to the modes `ai-tools(1)` states, so the guarantee that the operator's shell umask does
not decide what the agent can read is asserted rather than assumed, and on one host. The pass does not read or write
the host's umask configuration: it sets the builtin in the test's shell, which dies with it.

`entrypoint-pin.sh` drives the observed tier's reconciliation through the deployed `ai-tools-relabel-agent`, which is
the I/O the pure decision in `unit/entrypoint-verify.sh` has none of: three runs over one fixture agent assert the pin
a fresh host records, the refusal a same-version rewrite earns (the pin left byte-identical, the stale mark filed,
the forced-reinstall commands named), and the re-pin a version change produces — the observed tier's stated limit,
asserted so that changing it is a decision rather than a drift. Every input is a fixture through the root-only hooks,
since a wrong checksum written into the real pin refuses every launch on the host until the next reconcile,
and the helper's second half is switched off at the probe the labelling library reads (a `getenforce` stub answering
`Disabled`) with a `semanage` stub beside it as the assertion that no policy-store write was attempted — the same line
the rest of the suite draws around the host's SELinux policy. The stubs are placed where a 0755 file is visible
as executable, since bash's `PATH` search asks `access(2)` and a `noexec` mount answers false, so a stub under such
a `/tmp` is passed over and the real command runs — a fixture rule left in the host's policy store. The helper sets its
own `PATH` ([ref-section-g7c8](cli.rule.md#ref-section-g7c8)), so the runs go through a copy of the deployed file
whose `PATH` line names the stub directory first. The file asserts before its first run that the copy differs
from the deployed helper in that line alone and that `command -v` under the line's value resolves to the stubs, stops
when either does not hold, and reads the switch back from the helper's own inactive line after the run.

`typesafe.sh` holds the installed decide command to the release it is vendored from and to its refusals. The installed
directory must hold exactly the files the pin lists, so a module a release adds cannot be left out and one it drops
cannot linger. Each refusal class is driven as the sandbox account against `localhost` on a closed port, so none
of those cases can send a listing off the host and the provider class does not wait on the host's resolver, and each
out-of-range value is paired with an in-range one that passes the configuration check. Live calls run only
when `AI_TOOLS_TEST_TYPESAFE_LIVE=1` is set, since each sends its listing with the host's key, and they assert
the integration's contract; which lines the classifier kept is reported as a note.

`perms.sh` asserts every installed file and directory's owner, group, mode, ACL and SELinux type by looping
over the installed layout table ([layout](layout.rule.md)): each row the library lists is read, a finding fails naming
the field and the two values, an absent ghost or optional row skips, and an input the enumeration could not read fails
naming it. `install.sh` does not carry a parallel checker — `sudo ./install.sh check-perms` execs `perms.sh`,
and the install's verification phase reaches it through `tests/run.sh all`. Adding or repermissioning an installed file
means editing its row in `layout.lib.sh`, nowhere else; the blocks that are not rows — the staged policy module set,
the codex skills link, each agent's links into the shared asset roots — stay in the file, and `check_file` stays
in the harness for them and for the other suites that assert a fixed path.

**`boundary`** — confinement assertions executed **as the agent** (`sudo -u SANDBOX_USER`) (`access.sh`, `providers.sh`,
`filters.sh`, `assets.sh`, `typesafe.sh`, `sudo.sh`): the agent cannot write the secret-pattern library or the control
plane, cannot reach the operator's credential stores (`~/.ssh`, `~/.gnupg`, …), and does not hold any sudo rights —
`sudo -l` reports it is not allowed to run sudo at all (both NOPASSWD rules belong to the projects user and drop
privilege), plus the account hygiene that invariant leans on (nologin shell, locked password, non-membership
in `ai-ops`). It also asserts the agent cannot write the **pin**, the pin directory, the shipped signing key,
or the verifier library — the inputs that decide what a verified checksum is — so it can neither record nor authorise
a checksum for a binary it modified. Those are root-owned files, so they are DAC facts and this vantage sees them.
The same holds for where a root helper starts ([ref-section-g7c8](cli.rule.md#ref-section-g7c8)): `access.sh` reads
the `PATH` line from the installed stop helper and asserts the agent writes none of the directories it names, neither
interpreter, and no ancestor of either, behind a control that the probe reports `/tmp` writable. It then tests every
entry in those directories in one shell run as the agent, a link as the file it resolves to, since a command can be
writable through its own mode or an ACL entry where its directory is not; that shell prints its own control
and the count of entries it tested, and the row fails without both. Its one assertion that is not a permission check is
the journald one: it *writes* a line as the agent under a root helper's syslog tag and asserts journald files it
under the sandbox uid and not under `_UID=0`. That is the boundary half of the documented query form (see
[logging](logging.rule.md)) — the forgery is reachable, and what makes it separable is the uid the sender cannot set,
not the tag. A host with no journald skips: an absent line is not evidence. Two readings there are **positive** and are
asserted as such, because each records a decision: the agent package's `package.json` under the toolchain **is**
account-writable, which is why the declared version is not a trust input and the observed pin tier states a limit rather
than a guarantee (the type layout is what closes it, asserted in `integration/selinux.sh`), and each agent's config
directory **is** agent-writable, since the hooks that write `.sweep-marker` and `.session-active` run as the agent
and those files carry cadence rather than a guarantee. A third records the reach this vantage has and a session does
not: the account's own `--user manager` answers it over its bus, which is why the route by which an environment variable
would reach `nvm-update.service` is closed by the domain rather than by any permission — the unit *files* being
root-owned is the half asserted here, and `selinux/avc/avc-testsuite.sh` asks the bus from inside a session, the one
vantage whose answer is about the domain. The probe is read-only in both places, since no automated file writes live
runtime state. `providers.sh` asserts the deployed half of "the sandbox cannot widen its own surface": none
of `operator.conf`, `conf.lib.sh`, `providers.lib.sh`, the four provider directories, the manifests, fragments
and contributed commands in them, codex's `/etc/codex` and the two managed files in it, or the `ai-tools-run` shim
and the `bin` directory holding it is agent-writable — nor the launch wrapper, the launcher links, the launch hooks
and `launch.d`, and the libraries the wrapper loads (`launch-wrapper`, `safe-paths`, `msg`), which is the one
cross-principal escalation in the chain, code running **as the operator** before any drop to the sandbox account — while
the NuGet restore cache the dotnet integration needs **is** — both directions matter, since a read-only cache breaks
the integration as surely as a writable tools dir breaks the boundary. `admin-commands.d` and the `dotnet` command in it
are the highest-privilege pair in that list: what a writable one would buy is not a wider session but a command
`ai-tools-admin` runs as root. It is the counterpart to `unit/providers.sh` and `unit/admin-commands.sh`, which assert
the runtime refusals; this one asserts the agent cannot reach the state those refusals exist to catch. `filters.sh` is
the same pair for the command filters: the engine, `filters.d` and the rule sets in it, `operator.conf`,
and the agent-side hook body are all asserted non-agent-writable — the engine because it is sourced as the agent
on every Bash call, the rule sets because they decide what every command in a session becomes. `assets.sh` is the pair
for the set verifier: the library, the shipped package-signing key and the keyring written from it, the bindings
directory and each binding in it are asserted non-agent-writable and at the modes they ship with, since a writable one
would let the agent name its own key as a set's signer; and the resolver's inputs and outputs -- `assets.lib.sh`,
`operator.conf`, the three roots and the sets under them, the view, the lock, and each enabled agent's kind directories
-- are asserted out of the agent's reach, with `atr admin assets reconcile` refused as that account. These probe **DAC
and account state** from the sandbox account's vantage — they run as the sandbox *user*, not inside the `ai_tools_t`
SELinux domain (a launched session), so they assert the filesystem/credential boundary; the SELinux enforcing posture is
asserted separately in `integration/selinux.sh`. A property the **type layout alone** enforces is therefore not
assertable here, and reads as its DAC answer: the agent's inability to write its own entrypoint is one (DAC permits it —
the account owns that tree), so it is asserted in `integration/selinux.sh` as the layout the policy rests on, one check
per swap vector.

## Quirks

- **The result word carries a colour escape.** `harness.sh` colours `PASS` green, `SKIP` yellow and `FAIL` red
  when stdout is a terminal or `AI_TOOLS_TEST_COLOR=1`. `run.sh` and `install.sh` both set that variable, because each
  pipes the suite through `tee` and the harness's own tty test then reads false while a terminal is still watching. Only
  the word is wrapped, so a grep on a result *message* is unaffected; a grep anchored on the *word* must allow
  the escape, as `run.sh`'s failure summary (`_FAIL_RE`) does. Anchored without it the summary comes back empty
  on a coloured run, while the suite still reports the failure and exits non-zero.
- **A unit test runs the host's release, not the branch's.** A `unit` file sources the **installed** helper where one is
  deployed, so a branch's root run reads the previous release's code until `install.sh install` has deployed the branch.
  Where that helper names a fixed system path (`/etc/ai-tools/operator.conf`), the stubs are the only thing
  between a root run and the real file: a test that stubs only the writer the branch's code calls leaves the writer
  the installed code calls live, and it rewrites the host's file. Such a test stubs **every** route to a write — each
  public writer, the rename beneath them, `install` — and asserts the expected one was called, so an older helper fails
  the case instead of writing (`unit/admin-operator-add.sh`).
- **A suite reads the tree while a session works in it.** `unit/pipefail-readers.sh` walks `tests/` with the other
  roots, so a file written there joins the next run's list. One removed between a run's walk and its scan is left
  out of that run and named in a note. A copy of a test that a session runs for itself goes outside the checkout,
  with the harness sourced by its absolute path.
- **Strict mode fails without a lint warning** in the shapes the shellcheck rule lists
  [ref-section-c3u9](shellcheck.rule.md#ref-section-c3u9), and a test runs under the same mode as the code it drives.
- **A reader that stops early fails the pipeline**, the shape the shellcheck rule states
  [ref-section-d9x2](shellcheck.rule.md#ref-section-d9x2), and every test file runs `set -euo pipefail`.
  `unit/pipefail-readers.sh` holds `tests/` to that rule.
- **A stub reads the caller's locals.** Bash scopes variables dynamically, so a stub function that reads a variable
  the case set (`getenforce() { printf '%s' "${selinux_mode}"; }`) sees the `local` of the same name in the function
  under test, unset there, and `set -u` ends the shell. The case reports a failure the code does not have. A stub reads
  a name the code under test does not declare, `stub_` prefixed.
- **Setgid bits survive numeric `chmod`.** GNU coreutils `chmod` with an octal mode does not clear a directory's
  setgid/setuid bit; a testdir under a setgid parent inherits it. Assertions on the rwx bits use `perm()` (low 3 octal
  digits), not raw `stat %a`.
- **The wrapper prompts on `/dev/tty`, not stdin.** `</dev/null` does not suppress it; `setsid` (no controlling tty)
  does, so the wrapper takes its non-interactive default.
- **The wrapper keys off `${HOME}`** for the allowlist, so its test mocks the allowlist by pointing `HOME` at a `/tmp`
  testdir — no helper override needed there. **The CLI does not**: it resolves the invoking user's home
  through `getent passwd`, so that no environment variable can redirect a registry write. A test that drives both
  against one fixture must therefore set `HOME` *and* `AI_TOOLS_ALLOWLIST`; setting only the first steers the wrapper
  while the CLI quietly edits the operator's real allowlist.
- **The wrapper detects a controlling terminal by opening `/dev/tty`,** not by the node's permission bits (which read
  `rw` even with no controlling tty). Under `setsid` the open fails, so every wrapper invocation in a test cleanly skips
  the claim prompt instead of acting on it — the integration wrapper test relies on this to never claim a project.
- **The handback path cannot cross `/tmp`.** `/tmp` and `/var/tmp` are polyinstantiated per session by `pam_namespace`
  (`/etc/security/namespace.conf`), so a fixture the test creates under `/tmp` is invisible both to the hook's own
  `sudo -u SANDBOX_USER` session (a fresh, empty `/tmp` instance) and to the host-namespace handback daemon —
  the hand-back silently no-ops. The one place that drives the live `hook → daemon → helper` chain, the manual script,
  puts its fixture under the operator's `${HOME}` (shared across namespaces), not in `/tmp`.
