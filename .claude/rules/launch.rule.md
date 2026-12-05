---
paths:
  - "src/opt/ai-tools/bin/ai-tools-run.sh"
  - "src/usr/local/bin/ai-tools-launch.sh"
  - "src/usr/local/lib/ai-tools/launch-wrapper.lib.sh"
  - "src/etc/sudoers.d/ai-tools"
  - "src/usr/local/lib/ai-tools/path-order.sh"
  - "src/usr/local/lib/ai-tools/path-order.lib.sh"
  - "src/usr/local/lib/ai-tools/session-env.d/**"
---

# Launch path and project gating

The agent wrapper → `ai-tools-run` → session handoff: the gating contract every wrapper owes, and placing the session
in a transient systemd unit. Kernel confinement of that unit (namespaces, SELinux transition, `/tmp`) lives
in [confinement](confinement.rule.md); ownership handback in [ownership-and-hooks](ownership-and-hooks.rule.md). One
agent's launch hook and its agent-specific inputs live in that agent's own rule —
[agent-claude-code](agent-claude-code.rule.md) for Claude Code.

## The wrapper contract (agent-side)

Every agent's command runs one wrapper, `/usr/local/bin/ai-tools-launch` (`ai-tools-base`, `root:root 0755`), running
as the invoking operator. An `ai-tools-agents-*` package ships its launcher as a symlink to it,
`/usr/local/bin/<launcher>`, and the name the wrapper was invoked as (`$0`) selects the agent. `path-order.sh`, wired
into the operator's dotfiles by `atr admin operators add`, ranks `/usr/local/bin` (Tier 1) ahead of the nvm shims,
so a launcher shadows the nvm-managed one of the same name on the operator's PATH. The wrapper starts as a root helper
does ([ref-section-g7c8](cli.rule.md#ref-section-g7c8)), with a `PATH` of its own that its header states.

The gates are one implementation, `/usr/local/lib/ai-tools/launch-wrapper.lib.sh` (`644 root:root`,
`ai-tools-base`-owned), and the wrapper is four calls into it: `ai_tools_launch_wrapper__init <name>`, which loads
`msg.lib.sh`, `safe-paths.lib.sh` and `conf.lib.sh` fail-closed, requiring of `conf.lib.sh` each function the gates call
(`MSG-C2M7`), and accepts the name only in a launcher's charset, matched in the C locale (`MSG-Z6F8`);
`ai_tools_launch_wrapper__run_gates "$@"`, which runs the gates in their order — the operator gate first, then the clock
gate (`ai_tools_launch_wrapper__gate_clock`, `MSG-U8K6`: a file this host wrote dated after the system clock, read
by `ai_tools_conf__find_paths_ahead_of_clock` over the library, the wrapper, the operator's allowlist, the updater's
stamp and the entrypoint pins, says the clock is behind, and every record a session leaves would carry the wrong time,
so the launch is refused naming the file and the command that sets the clock; `ai-tools-run` makes the same read
as the sandbox account under `MSG-Z9C8`, so the boundary does not rest on the wrapper's), then the list, launcher,
residue and CWD gates; `ai_tools_launch_wrapper__append_agent_args`, the agent's launch hook ([Operator-configured
launch inputs](#operator-configured-launch-inputs)); and `ai_tools_launch_wrapper__launch_session <arg>...`,
the pre-launch notices and the `exec`. A new agent therefore ships a manifest and a symlink, and a launch hook only
for launch-time arguments of its own; a change to a gate lands for every agent at once. The wrapper's own inline check
is the one guard the library cannot carry: it refuses (`MSG-R3Q4`) when the library will not load or lacks the functions
it calls, in the plain form, since the message library is loaded by the library it could not load.
`ai_tools_launch_wrapper__launch_session` refuses (`MSG-B6G2`) when it is reached without the gates' two results,
so the wrapper cannot skip to the `exec`. These gates are what the security model rests on, and every one of them
refuses toward *less* access:

1. **Operator gate first** — a caller not in the `ai-ops` operators group is refused before anything else happens,
   with a framed `msg.lib` message naming the fix for its case — `atr admin operators add` for a non-member, a fresh
   login or `newgrp` for a shell started before the grant, and the operator's own login for the sandbox account — rather
   than leaking the raw `sudo` denial the `%ai-ops` rule would otherwise produce.
2. **Provider-list gate** — a launch is refused (`MSG-V3Q5`) while `operator.conf` holds a provider list item written
   without its kind prefix, the spelling an earlier release wrote (`ai_tools_conf__find_unmigrated_items`,
   [providers](providers.rule.md)). The list reader reads such a list as empty, so without the gate an unmigrated
   `AI_TOOLS_AGENTS` would be refused with the wrong remedy and an unmigrated `AI_TOOLS_INTEGRATIONS`
   or `AI_TOOLS_FILTERS` would start a session without them; the refusal names each item and `system post-upgrade`,
   which rewrites them. `ai-tools-run` refuses under the same code, the shim the boundary and this gate
   the diagnostician.
3. **Launcher gate** — the invoked name must be the launcher of an enabled agent manifest, read
   through `ai_tools_providers__list_enabled_agents` ([providers](providers.rule.md)), and the gate records that agent;
   any other name, `ai-tools-launch` itself included, is refused (`MSG-F8N3`), and a provider library that will not load
   refuses too (`MSG-C2C9`). An empty enabled set is classified first (`ai_tools_providers__evaluate_empty_agents`):
   a configuration that asks for no agent keeps `MSG-F8N3` and its `AI_TOOLS_AGENTS` remedy, while an input the resolver
   refused or could not read — an `operator.conf` the operator cannot read included — refuses under `MSG-V4U4` naming
   that input, since `AI_TOOLS_AGENTS` is then the wrong file to edit. Every launcher is one program, so the name is
   what selects the agent before `sudo`; the gate runs after the operator gate, so its refusal, which lists the enabled
   launchers, does not reach a non-operator, and after the provider-list gate, so an unmigrated list is not reported
   as "not enabled". `ai-tools-run` re-derives the agent from the resolved path after the drop.
4. **Residue gate** — a launch is refused (`MSG-H4E2`) while any agent the host installed but did not enable still has
   its stable launcher link, the operator-side evidence that its package is in the sandbox toolchain
   (`ai_tools_toolchain__find_agent_residue_links`, [updater](updater.rule.md)); the refusal names the agent
   and the provisioning run that removes the package, and a toolchain library that will not load refuses too
   (`MSG-U9K8`). It refuses every agent's launch, the enabled one included, and does not remove a package:
   `ai-tools-run` reads the tree itself and refuses under the same code, which makes the shim the boundary and this gate
   the diagnostician that answers before `sudo`.
5. **Binary resolution to the versioned shape** — the stable symlink `/opt/ai-tools/bin/<launcher>` is resolved one
   `readlink` hop and the target validated as an absolute, `..`-free path of the shape
   `${AI_TOOLS_LAUNCH_WRAPPER__NVM_DIR}/versions/node/*/bin/<launcher>`, then exported as `AI_TOOLS_AGENT_EXEC`. This
   validation is an integrity check against a misconfigured or compromised `ai-tools-launcher-symlink` root helper, not
   a guard against external injection — only root writes `/opt/ai-tools/bin` (`0551 root:SANDBOX_GROUP`). `ai-tools-run`
   re-validates it regardless, so a wrapper is never the only thing checking. The directory the link is read from is
   `${AI_TOOLS_LAUNCHER_DIR:-/opt/ai-tools/bin}`, the hook [tests](tests.rule.md) lists: a value there moves which link
   is read and not what it may resolve to, since the shape check and the shim's re-validation both stand.
6. **Print-and-exit short-circuit** — `--version`/`-v`/`--help`/`-h` as the *sole* argument skips the CWD gates
   (backstop, allowlist, claim): such a run stays out of the working tree, so no project grant is implied. It still
   launches the same validated binary confined as `SANDBOX_USER`, with the sandbox home as `WorkingDirectory`.
7. **Protected-paths backstop, then the allowlist**, both on the `realpath -e`-canonicalized CWD. A session starts only
   inside an allowed project and never in a CWD a `!` excluded line or a `%` disabled line covers. A canonical CWD
   holding a control character is refused first (`MSG-P5X5`), the path printed in its C-locale `%q` form: the gate's
   refusals and screens print the CWD, a session can create such a name inside a project, and `projects claim` refuses
   the same paths, so no session could start there. Every allow entry is canonicalized before matching and the match is
   exact-or-`/`-prefixed, so a symlink or `..` component cannot smuggle a CWD past the gate and a sibling sharing a name
   prefix does not match; an exclusion is matched as written and as the real path the loader resolved for it,
   so an excluded path spelled through a symlink refuses the directory it names, a read the loader refuses refuses
   the launch outright (`MSG-Z3Q6`, `MSG-D9R4`), wherever the CWD is under that file, and a match the library does not
   make -- the matcher returning a status other than its 0 and 1 -- refuses it too (`MSG-T6U6`). The read and the match
   are [ref-section-d2n3](providers.rule.md#ref-section-d2n3), and `ai-tools-chown` makes the same ones, so the launch
   gate and the ownership handback agree on what is in-project. A CWD whose own mode has no group or other bit does not
   start a session, since a claim leaves an owner-only mode as it is and refuses such a root ([cli](cli.rule.md)): one
   inside a registry entry is refused next (`MSG-H2E2`), ahead of the claim guard and its finish-setup screen, and one
   no entry lists reaches the setup menu without the claim, offering the clone, which leaves the source as it is,
   and Cancel; that screen states the mode and what `projects clone` needs, since the clone is its one remedy. A mode
   the operator cannot read leaves the CWD to the screens as they are.
8. **Claim guard** — the project's ownership, label and `safe.directory` gaps, detected read-only.

The agent's launch hook then appends its arguments, and the launch ends
in **`exec sudo -u SANDBOX_USER -g SANDBOX_GROUP -- /opt/ai-tools/bin/ai-tools-run`**, carrying exactly
`AI_TOOLS_AGENT_EXEC` and `AI_TOOLS_PROJECT_DIR` through `env_keep`.

The wrapper **detects and delegates; it never repairs.** Ownership, label, and `safe.directory` gaps are reported
read-only by the library's claim guard, which follows the CWD gate, and fixed by `atr projects claim` (see
[cli](cli.rule.md)) — the library performs neither a `chgrp` nor a relabel. Each gate's refusal set is driven
in `tests/unit/launch-wrapper.sh`, and `tests/integration/wrapper.sh` drives the installed wrapper through its launcher
symlinks to show it reaches the gates in this order.

## The `ai-tools-run` service shim (launch mechanics)

`ai-tools-run` (`/opt/ai-tools/bin/ai-tools-run`, `0550 root:SANDBOX_GROUP`, not writable by the agent) is
**`ai-tools-base`-owned and agent-agnostic**. One shim confines every agent, so an `ai-tools-agents-*` package ships its
launcher symlink, its manifest and its session-env files, and inherits the single `%ai-ops` sudoers grant rather than
adding one — the grant surface does not grow with the number of agents.

The whole wrapper contract is two variables carried through sudo's `env_keep`: `AI_TOOLS_AGENT_EXEC` (the versioned
executable) and `AI_TOOLS_PROJECT_DIR` (the working directory). **No agent identity crosses sudo**: which agent this is
follows from the launcher name in the executable path, matched against the installed manifests, so the shim derives it
rather than trusting it.

The executable is re-validated on an **allowlist assembled from root-owned data**: it is accepted only
at `${AI_TOOLS_RUN__NVM_DIR}/versions/node/<semver>/bin/<launcher>` — an exact `MAJOR.MINOR.PATCH` version directory
and a single path component — **and** only when `<launcher>` is the `launcher` of an agent that `operator.conf` enables
(see [providers](providers.rule.md)). A binary the sandbox account drops beside the launcher therefore cannot start
a session, because no manifest claims it. A `..` component is refused before the match, and the resolution fails closed:
with no enabled agent, the launch is refused. The same manifests decide what the toolchain may **hold**:
before the executable is validated, the shim reads the tree for the package of any agent that is installed and not
enabled (`ai_tools_toolchain__find_agent_residue`, [updater](updater.rule.md)) and refuses every launch while one is
there (`MSG-H4E2`, the code the wrapper's residue gate defines), since that package's entrypoint stays executable at its
real path from inside a session; the remedy it names is the provisioning run, which removes residue before it installs.

**What is checked is what is exec'd.** That validated path is the versioned launcher *symlink*; the file `execve`
transitions on is what it resolves to. The shim resolves it once, requires the target to stay inside the **same semver
version directory** the launcher was accepted at (a property string-matching cannot carry across a symlink,
and what stops a link repointed at another version's tree or out of the toolchain), and then uses that single path
for both the SELinux label preflight and the unit's `ExecStart` — so the manager is never handed a link to re-resolve
after the checks have run. Immediately before the launch it re-resolves and re-compares a device/inode/size/ctime
identity, refusing if the entrypoint moved: a repoint changes the path, a rename-over keeps the path and changes
the inode, an in-place write keeps both and changes ctime (which no unprivileged caller can roll back — `utimes(2)` sets
atime and mtime, never ctime).

**The entrypoint pin is compared in the same breath**, because that is the one place where hashing the file and starting
it are adjacent. The pin is what root recorded after verifying this entrypoint against the checksum its vendor signed,
in a directory this account cannot write (see [updater](updater.rule.md)); a **mismatch** means the binary changed after
it was verified, and refuses the launch unconditionally. The refusal is worded from root's stale mark beside the pin: a
mark reading `release-unverified` whose checksum is the launched binary's names the release the reconcile could not
verify (`MSG-P9G4`), and every other mismatch names a changed binary (`MSG-H7S2`). An **unpinned** entrypoint is a
different fact and launches normally — it is equally the state of an air-gapped host, one whose vendor published no
manifest for the installed release, and one that has not reconciled yet — unless `AI_TOOLS_REQUIRE_ENTRYPOINT_VERIFY`
declares otherwise, the same operator-asserts-intent shape as `AI_TOOLS_REQUIRE_SELINUX`. The verdict rides the
per-launch audit line. That line also carries `pin_dir=override`, and not the path, for a launch whose caller set
`AI_TOOLS_ENTRYPOINT_PIN_DIR` to a non-empty value, the root-only test hook that moves the directory the pin is read
from ([ref-section-b4y9](tests.rule.md#ref-section-b4y9)); sudoers does not keep the name, so a launch through `sudo`
does not carry the field.

That re-check **narrows** the window a concurrent same-uid process would have to win, from the whole preflight
to the `systemd-run` round trip; it does not close it. Only an exec root the agent cannot write does —
which under SELinux already holds, so there is no swap to observe there (see
[ref-section-w4z6](confinement.rule.md#ref-section-w4z6)). The re-check is for the **DAC-only** deployment, where it is
the only observer of one.

It then wraps the session in a transient systemd *service* unit (`systemd-run --user --pty`) before exec'ing
the versioned binary. The service runs in `SANDBOX_USER`'s systemd user instance, kept alive by `loginctl enable-linger`
(see [updater](updater.rule.md)). The kernel security properties that unit carries are
in [confinement](confinement.rule.md); the launch-shaping properties:

**`UMask=0007`** keeps agent-created files group-writable so the collaborative ownership model holds. A service unit
does not inherit the caller's umask (a scope does), so the umask is set as a unit property, authoritative
over the per-command sudoers `umask`.

**A resource profile caps a session that runs away.** The unit carries `MemoryHigh=6G` (reclaim pressure),
`MemoryMax=8G` (the OOM killer ends the session's largest process), `MemorySwapMax=0` (the session does not swap,
so a runaway is killed at its limit rather than pushing the host's other workloads out) and `TasksMax=1024` (threads
count). The account's manager applies them to the cgroup it creates for the unit where the host delegates the `memory`
and `pids` controllers to it, which cgroup v2 does by default and cgroup v1 does not; on a host without the delegation
`systemd-run` accepts the properties and the manager does not apply them. The profile is a cap and **not a boundary**:
the cgroup a user manager creates belongs to the account, so on a DAC-only host a session may write a larger value
into its own `memory.max`, and the `ai_tools` module does not call an interface naming `cgroup_t`, so an enforcing host
refuses that write. A ceiling that holds against the account is a root-owned drop-in on the account slice,
`user-<uid>.slice`, whose cgroup files root owns and the account is refused by mode; this project does not install one,
since it is a new privileged artifact, and it is deferred with the status reading of the effective limits. An operator
tunes the profile with a drop-in the manager reads for every session unit through the dash-prefix rule
of `systemd.unit(5)` — the unit is `<account>-<agent>-<pid>.service`,
so `/etc/systemd/user/<account>-<agent>-.service.d/limits.conf` holding a `[Service]` section applies to that agent's
sessions and `/etc/systemd/user/<account>-.service.d/` to every agent's; a drop-in overrides a `--property`, since
drop-ins load after the transient unit's own definition. `nvm-update.service` carries a profile of its own
([updater](updater.rule.md)).

**Environment is an explicit allowlist.** The user manager spawns the service with its own environment, not
`ai-tools-run`'s, so a variable of the caller's crosses into the session only when it is named. The session starts
from the manager's environment — `HOME`, `PATH`, `LANG`, the `XDG_*` set and `DBUS_SESSION_BUS_ADDRESS` among it —
which the manager builds from root-owned inputs, not from the caller. `ai-tools-run` forwards only terminal-, locale-,
and connectivity-shaping variables **by name** (`FORWARDED_ENVIRONMENT_VARIABLES`: `TERM`/`COLORTERM`,
the `LANG`/`LANGUAGE` pair, `LC_ALL` and the `LC_*` categories the array names, `XDG_RUNTIME_DIR`, and the upper-
and lower-case proxy vars) via `--setenv=NAME`, so a value never reaches the command line. The operator's secrets
(`ANTHROPIC_API_KEY`, `AWS_*`, `SSH_AUTH_SOCK`, …) stay out of the session by construction, independent of sudo's
`env_reset`/`env_keep`. To share a variable deliberately, add its name to that array.

It **pins** three things itself: `HOME=/opt/ai-tools`, `SHELL=/usr/bin/bash`, and a controlled `PATH`, so the session's
identity and shell tooling are the sandbox's rather than whatever the operator's login carries. `HOME` stays
`/opt/ai-tools` because the agent's control plane (`settings.json`, the hooks) is root-owned and `ai_tools_home_t`,
and is not relocated into the agent-writable project tree.

**The shim itself starts as a root helper does** ([ref-section-g7c8](cli.rule.md#ref-section-g7c8) holds the lines
and their limits). It runs its commands by name as the sandbox account before the unit exists, outside `ai_tools_t`
and the unit's properties, and under those lines each one resolves in a root-owned system directory. The route the lines
decide is an operator's direct `sudo -u SANDBOX_USER /opt/ai-tools/bin/ai-tools-run`, which the `%ai-ops` rule permits,
on a host whose sudoers does not set `secure_path`: `sudo` then hands the shim the operator's own `PATH`,
where the wrapper's route hands it the wrapper's, root-owned directories alone. That `PATH` is the shim's alone:
the session's is assembled apart from it and handed to the unit. `tests/integration/ai-tools-run.sh` runs the installed
shim under a `PATH` led by recorders, and the static read and the boundary half are the helpers'
([tests](tests.rule.md)).

Everything **agent-specific** is set by that agent's own files rather than here — a config directory, a compile cache
and an autoupdater switch by its pins file, `<name>.pins.env.sh`, and the endpoint and the system prompt's content check
by its session-env fragment — so the shim stays agent-agnostic (see [providers](providers.rule.md),
and [agent-claude-code](agent-claude-code.rule.md) for the pins Claude Code makes and why each is load-bearing).

**Enabled providers extend that allowlist, and they are its only extension.** Every enabled provider — each integration
*and* the agent itself — may contribute session env and a PATH tail through a root-owned fragment
`/usr/local/lib/ai-tools/session-env.d/<name>.env.sh`, and every enabled agent contributes its pins (its config
directory, its cache, its updater switch) through `<name>.pins.env.sh` beside it. `ai-tools-run` sources them in three
tiers: the integrations first, then **every enabled agent's pins** in manifest order, then **the launching agent's
fragment last**, so an agent's pins are authoritative over an integration's and the launching agent's fragment
over everything. The pins reach every session of the account and the fragment reaches the launching agent's alone;
which variable belongs in which file, the manifests, the enablement rules, and the trust checks every input passes are
in [providers](providers.rule.md).

Two launch-side consequences: PATH is **assembled and emitted once**, after the fragments run, so the base tiers
(root-owned, least-writable first) always precede any addition; and the fragments and pins are sourced **as
`SANDBOX_USER`, before the unit is created**, which is why each file — and the directory holding it, and the libraries
doing the sourcing — must be root-owned and non-group-writable. A failing check skips that file and logs it;
an installed-but-disabled provider contributes neither a fragment nor pins. Fragments and pins are additive,
so a skipped one costs the session that provider's environment and leaves every property in this section intact.

**A session launch empties the caches a running session uses, when they are due.** Before the last-moment re-check,
`ai-tools-run` loads `cache-cleanup.lib.sh` and calls `ai_tools_cache_cleanup__remove_due_groups` in its own process,
which takes the admission lock for the launch: the shim holds it shared until its process ends with the unit
`systemd-run` waits for. The launch that does not find another session removes npx's packages and node's compile cache
where due, writes its records and shares the lock; how that launch is chosen, how often it runs and within what bound,
and why the session check is not what makes the removal safe are [ref-section-z4t8](updater.rule.md#ref-section-z4t8).
The glob the shim passes is the one its own unit name matches. A removal prints one line under the banner. It is
housekeeping, not a gate: every outcome is journalled under the `ai-tools-run` tag, a library that did not load skips
the step, a launch that does not take the lock within the bound starts without cleaning, and the launch goes on.
A print-and-exit run does not load the library.

**A session-end ownership sweep for agents that do not carry hooks.** The shim reads the resolved agent's `handback`
declaration (see [providers](providers.rule.md)): `handback=hooks` means the agent converges the tree itself
and the shim stays out of it, and any other declaration makes the shim sweep the project once the session exits,
offering each `SANDBOX_USER`-owned path to `ai-tools-chown` through the handback socket. The sweep is installed
as an `EXIT` trap before the launch, so it also runs on an interrupted shim.

**A handback-socket preflight, warn-not-block.** Every agent's ownership handback — the per-turn hooks and this
session-end sweep alike — runs over `/run/ai-tools/handback.sock`. If it is down, every `CHOWN` fails and the tree
silently rots into "dubious ownership". Before launch (when a project directory is set — a bare `--version`/`--help` run
writes to no project), the shim checks the socket and, if absent, emits a framed NOTICE naming the fix
(`systemctl enable --now ai-tools-handback.socket`, then `atr projects handback <project>`) and **proceeds**. This is
not a confinement boundary — DAC, `ai_tools_t`, and the project `user:<operator>` ACL keep the operator's access intact
regardless — so a down socket warns rather than refusing the launch (refusing would trade availability
for a non-security convenience). The session-end sweep re-checks the socket and, when it is down, skips the walk
and logs one journal line saying the project's files stay `SANDBOX_USER`-owned and naming the reclaim command, rather
than a tally of failed calls (see [handback-bridge](handback-bridge.rule.md),
[ownership-and-hooks](ownership-and-hooks.rule.md)).

**An operator-side pre-launch service warning (wrapper-side).** Before the final `exec`, the wrapper runs one more
warn-not-block check, from `services.lib.sh` — the same registry `ai-tools status` reads (see [cli](cli.rule.md)). It
warns about a down **system** service the wrapper owns, currently the `ai-tools-relabel.path` watcher: while it is
down a post-upgrade launch fail-closes on a mislabelled entrypoint, so surfacing it *before* the next Node bump is
the point. The registry marks each service with a `preflight` — `ai-tools-handback.socket` is `shim` (the socket NOTICE
owns it, so the wrapper does **not** repeat it), `ai-tools-relabel.path` is `wrapper` — so the two preflights partition
the units and never double-warn. This is best-effort and non-blocking like the socket check: a health warning is not
a security gate, so a missing `services.lib.sh` skips the warning rather than failing the launch closed (unlike
the `safe-paths` load, which does), and a healthy host stays silent. The print-and-exit path exec'd earlier, so a bare
`--version`/`--help` never triggers it.

**An unreadable-ancestor-configuration report (wrapper-side).** Beside that warning the wrapper prints each
configuration file in the project's ancestry that a build toolchain reads and the sandbox account is denied (`MSG-N5S2`,
`ancestor-config.lib.sh`), the launch-side half of the report `ai-tools projects claim` prints. It is warn-not-block
and best-effort like the other notices — a missing library skips it — and it reports rather than repairs, no launch path
reaching outside the project. It is **not** in the claim guard: each of that guard's findings is closed
by `atr projects claim`, which does not close this one. The print-and-exit path exec'd earlier, so a bare
`--version`/`--help` does not take the reading. What the report is about is
[ref-section-t8k3](dotnet.rule.md#ref-section-t8k3).

**A secret-pattern drift line (wrapper-side, journald only).** Beside those two, the wrapper logs once per launch
how the operator's own `secret-patterns` file differs from the shipped baseline, and names a file the loader cannot
read. The wrapper runs as the operator, so it is the one point per session where that file is readable and the record is
attributable to a launch; the line is a record and not a launch decision, so it goes to the journal and never
the terminal, and a missing library or `logger` skips it. What the comparison is for, and what an unreadable file does
to the operator's helpers, is [ref-section-h4j6](secret-handling.rule.md#ref-section-h4j6).

**`WorkingDirectory` is the validated project directory.** A transient unit defaults its cwd to `/`. The wrapper exports
the realpath'd, allowlist- and claim-validated project directory as `AI_TOOLS_PROJECT_DIR`, carried through sudo
via `env_keep`; `ai-tools-run` re-validates it (absolute, `..`-free, existing) and sets it as the unit's
`--working-directory`, so the session starts in the project. The `chdir` runs in the user manager's domain
before the transitioning `exec`, so that domain needs `search` on `ai_tools_project_t` (see
[confinement](confinement.rule.md)).

**`--pty` service, not `--scope`.** `RestrictNamespaces` and `UMask` are exec-context directives; systemd 252 rejects
them on a scope unit (`Unknown assignment`) because a scope has no exec context — the caller, not the manager, performs
the final `exec`. A service unit (the manager execs `ExecStart`) accepts them, and `--pty` keeps the session attached
to the terminal so the agent's TUI works. `--wait` is stated beside it: the client, and so the shim's process, stays
until the unit is deactivated, also after the terminal hangs up, which is the lifetime the admission lock the shim holds
rests on ([ref-section-z4t8](updater.rule.md#ref-section-z4t8)).

**The terminal is handed to the session untinted.** systemd 256 and later tint the terminal background for the life
of a `--pty` run, and choose the tint by querying the terminal for its background colour (OSC 11). `ai-tools-run` sets
`SYSTEMD_TINT_BACKGROUND=0` on the `systemd-run` invocation, so no tint is applied and that query is not sent;
a full-screen TUI paints over the tint anyway. The variable is set on the command rather than expected
from the operator, since `sudo` resets the shim's environment, and a systemd without the feature ignores it.

Terminal replies printed over the agent's own banner are a different thing, and this switch does not remove them:
`^[[?6c` or `^[[?1;…c` (a Primary Device Attributes reply, `ESC [ c` being the query), `^[P>|…^[\` (an XTVERSION reply),
and `^[[I` (a focus-in report). systemd 257 sends none of those queries. Claude Code sends them itself as its
terminal-capability probe, and a reply is echoed by the line discipline when it lands while the session tty is still
in cooked mode; the banner is static output, so the echo stays until a full repaint (a resize) redraws it. The shim does
not run a query of its own before the launch, and no hook or library of this project changes tty state. It is cosmetic
and the agent's own, and the launch path does not work around it.

## An agent entrypoint started from inside a session <a id="ref-section-f2p3"></a>

Every gate in this rule runs in the wrapper or in the shim. The kernel side is one grant: `ai_tools_t` holds
`execute_no_trans` on `ai_tools_exec_t` ([confinement](confinement.rule.md)), so a session that execs an agent
entrypoint at its real path under the toolchain — its own, or another enabled agent's — starts it without the operator
gate, the allowlist and CWD gates, the pin comparison, or a transient unit of its own. The toolchain holds the enabled
agents' entrypoints alone: an agent taken off `AI_TOOLS_AGENTS` keeps its package until the next provisioning run
removes it, and no session of any agent starts in between (the residue gate in [The wrapper
contract](#the-wrapper-contract-agent-side), and [updater](updater.rule.md)). By name the launcher does not get there:
the session `PATH` does not include `/opt/ai-tools/bin`, so `claude` and `codex` resolve to the wrappers
under `/usr/local/bin`, and the operator gate refuses the sandbox account (`MSG-N8Q4`). What such a child gets, read
on a claude child under a codex session and a codex child under a claude session:

- **It runs inside the parent's session.** Same cgroup, so the same unit, seccomp filter, `NoNewPrivs` and `UMask`;
  `ai_tools_t` with no transition. The journal holds one `launch:` line, the parent's; `atr status` and the stop helper
  see one session.
- **Its own configuration applies, and so does the handback.** `HOME` is the sandbox home and the shim sources every
  enabled agent's pins into every session, so the child's state directory is the one its pins set (`~/.claude`,
  `~/.codex`) — a claude child under codex reads the pinned `.claude/.claude.json` and does not self-update, a codex
  child under claude finds `CODEX_HOME` — its hooks and deny rules or its managed files apply as they do on a launch,
  and its per-turn hooks reach the handback socket, where the daemon stamps the parent's unit on the record. A file
  the child writes is handed back before the turn ends.
- **It lacks the other agent's fragment.** The shim sources the launching agent's fragment alone, so a claude child
  under codex runs at the default endpoint whatever `CLAUDE_BASE_URL_FILE` names, and a child inherits the parent's
  whole environment, as every Bash tool child does: a codex child under claude carries a custom endpoint's
  `ANTHROPIC_*`. Which variable is a pin and which stays in the fragment is the split [providers](providers.rule.md)
  states.
- **It is not an escalation.** Same uid, same domain, no access the session lacks. Every credential either agent stores
  under the sandbox home is readable by every session of any agent, which is the shared-account boundary
  of [ref-section-x6a9](../../CLAUDE.md#ref-section-x6a9), and the route does not add to it.

The grant stays because each installed agent uses it: a multi-call binary execs its own entrypoint to reach a tool it
bundles — codex under staged names ([agent-codex](agent-codex.rule.md)), claude-code as `rg`, `ugrep` and `bfs`
([agent-claude-code](agent-claude-code.rule.md)) — so a domain without `execute_no_trans` on the entry type breaks
ordinary work for codex and for claude-code alike.

What the route defeats is the sentence that a session is started by an operator in an approved project. **The kernel
records it.** The core policy module carries `auditallow ai_tools_t ai_tools_exec_t:file execute_no_trans;` beside
the grant, so the kernel writes an AVC `granted` record for each exec the grant permits — and only for those: a session
launch enters the domain through `entrypoint` and the domain transition, a different permission, so a launch is not
recorded and the record does not need telling apart from one. The rule is part of the policy, so a reload —
`semodule -i`, and every `semanage fcontext` a claim or a relabel writes — replaces it with itself; a syscall audit rule
keyed on the same two labels is not the detector, because the kernel treats an LSM field it can no longer evaluate
as a match and such a rule degrades at the first reload to recording every `execve` on the host. `ai-tools audit` reads
the records back ([cli](cli.rule.md)): it resolves each exec'd file to an agent through the entrypoint patterns
the installed manifests declare (`entrypoint_fcontext`, `entrypoint_link_fcontext`), then counts rather than itemizes
the one ordinary case — a record carrying a bare `argv0` into an agent's own entrypoint, which is that agent dispatching
a tool it bundles. Everything else is a finding. The trail is the kernel's, so the session can neither suppress a record
nor add one, and what the record does **not** establish is who called `execve`: a caller chooses its own `argv0`,
so the split is a noise filter over evidence that is written either way. The rest is unchanged — the child still runs
in the parent's unit, so the launch line and the handbacks carry the parent's identity. An agent that has met
the wrapper's refusal in its session declines the real path on the shipped orientation's conduct rule
([ref-section-g6c4](../../CLAUDE.md#ref-section-g6c4)); one that has not, runs it. That is conduct, not a control.

## Operator-configured launch inputs

An agent that needs launch-time arguments of its own declares `launch_hook=yes` in its manifest and ships
`/usr/local/lib/ai-tools/launch.d/<agent>.sh`, which defines `ai_tools_launch_hook__append_args <array> "$@"`;
the seam's contract is [providers](providers.rule.md)'s. `ai_tools_launch_wrapper__append_agent_args` runs it
after the gates and appends what it returns ahead of the operator's `"$@"`. The hook is sourced into the operator's own
process, so only a declared hook is read, and only while the file and `launch.d` pass `ai_tools_conf__is_trusted`;
a declaration other than `yes` or `no`, a hook that is missing, untrusted or does not define the function refuses
(`MSG-G9H2`), and a hook that returns non-zero refuses (`MSG-G5V4`). The directory is a constant with no environment
override, so no caller redirects which code the wrapper sources.

These inputs are **not confinement**, so they take a distinct fail-closed tier from the confinement libraries
(`safe-paths`/`conf`/`msg`, which fail *every* launch closed): an unconfigured host launches untouched, while
a configured-but-unhonourable input **refuses the launch** rather than silently reverting to the default the operator
did not ask for. Whatever the input, the enforced property is that its sources are root-owned and pass
`ai_tools_conf__is_trusted`, so the sandbox can neither set one nor plant a file a resolver would honour.

Claude Code's two — a custom system prompt (its launch hook) and a custom API endpoint (resolved sandbox-side in its
session-env fragment) — are in [agent-claude-code](agent-claude-code.rule.md).

## Why `/opt/ai-tools`, not `/home`

`/home` is mounted `nosuid`, so a `sudo` UID-switch that execs a binary there still runs as the invoking user.
`/opt/ai-tools` has no `nosuid`, so the switch to `SANDBOX_USER` takes effect and the binary is owned by `SANDBOX_USER`.

## Sudoers grants (the two `%ai-ops` rules)

The drop-in (`/etc/sudoers.d/ai-tools`) is a **static** `%ai-ops` group rule the package ships unchanged — membership
in the `ai-ops` operators group (managed by `ai-tools-admin`) is what grants access, so there is no per-operator line
to generate:

```
%ai-ops  ALL=(SANDBOX_USER:SANDBOX_GROUP) NOPASSWD: /opt/ai-tools/bin/ai-tools-run
%ai-ops  ALL=(root)                       NOPASSWD: /usr/local/libexec/ai-tools/ai-tools-stop ""
```

The two are the **session lifecycle**, which is what scopes the drop-in: one rule starts a session and one ends every
session, and a privileged operation that is neither belongs outside this file.

The first rule **drops** privilege to the lower-privileged `SANDBOX_USER`; the agent runs *as* `SANDBOX_USER`, which is
not in `ai-ops` and has no rule of its own, so it can invoke neither. `ai-tools-run` is a fixed-path target (no glob);
the versioned binary is exec'd by `ai-tools-run` after it re-validates `AI_TOOLS_AGENT_EXEC`.

The second rule runs **as root**: `ai-tools stop` terminates every running agent session, which means signalling
the sandbox account's cgroups. It is scoped by a **fixed, non-glob path** plus the trailing `""` that pins it
to the **zero-argument** form, since a command listed without arguments permits *any* (`sudoers(5)`) — so the `""`
grants the **bare** command only, and every option falls outside it and meets sudo's ordinary prompt. The helper is
`750 root:root`, owned and writable by root alone. NOPASSWD is this rule's *purpose* rather than a convenience,
and what that trades is a security question rather than a launch one: the purpose and the trade are
in [ref-section-r5r9](stop.rule.md#ref-section-r5r9), the rule that owns this component ([cli](cli.rule.md) holds its
CLI contract).

**The entrypoint relabel is reached three ways, and none of them is a rule here.** After a Node upgrade the agent binary
carries the wrong label, so a launch fail-closes until it is restored, which needs the `unconfined_t` that root holds
(see [updater](updater.rule.md)): the automatic reconcile runs through the root-side `ai-tools-relabel.path` watcher,
the agent package's `%post` runs it as root, and an administrator runs `atr admin system entrypoints relabel`
through the host's own general sudo grant. The toolchain update likewise runs as `SANDBOX_USER` in its own
`systemd --user instance`. The consequence for the account shape `--for` exists to serve is stated plainly: an `ai-ops`
operator holding no general sudo grant reaches the launch and the stop, and does not reach the on-demand relabel —
a reconcile the two root-side routes already perform without them.

`SANDBOX_USER` does not hold any sudo rights in this file. Two `ai-tools-run` preflights enforce the account boundary
the sudoers model assumes: it refuses to launch unless it runs **as** `SANDBOX_USER` (a direct or sudo invocation
landing as root or another user fails closed), and it refuses if `SANDBOX_USER` is ever a member of `ai-ops` (so
the sandbox account can never hold the operator grant). See the security-model invariants in `CLAUDE.md`.

A launch from inside an unprivileged user namespace is refused twice over, before any trust read: its map does not carry
host root, so the library-directory gate reads that directory as owned by the overflow uid `65534` and refuses,
and the namespace maps its creator to 0, which the principal guard refuses. Why the trust predicate is not read
under that map is [ref-section-x4z9](providers.rule.md#ref-section-x4z9); `tests/integration/ai-tools-run.sh` drives
the shim there.

`umask=0007,umask_override` and `env_keep += "AI_TOOLS_AGENT_EXEC AI_TOOLS_PROJECT_DIR"` (for `ai-tools-run`) are scoped
per-command with `Defaults!<command>`, applying only to those commands. The sudoers `umask` sets `ai-tools-run`'s own
process umask; the transient service unit does not inherit it, so the agent's umask comes authoritatively
from the `UMask=0007` unit property. `AI_TOOLS_AGENT_EXEC` carries the wrapper-validated versioned path
for re-validation; `AI_TOOLS_PROJECT_DIR` carries the validated project directory, becoming the unit's
`WorkingDirectory`.

## Registry exclusions are honored by both consumers

The registry is `~/.config/ai-tools/project-registry`, and `allowed-projects` in its place while a host upgraded
from a release that wrote it has not run `atr admin system post-upgrade`; `ai_tools_conf__resolve_registry` picks
the file for both consumers, and the wrapper reads the operator's own file under `${HOME}` alone, not
the `AI_TOOLS_ALLOWLIST` test hook. An excluded (`!`) and a disabled (`%`) line are exclusions and override the allow
of an enclosing project. A line naming the same directory as an entry of another sign is read by the file's grammar:
a format 1.0 file refuses the pair, and a legacy `allowed-projects` keeps the exclusion winning
([ref-section-d2n3](providers.rule.md#ref-section-d2n3)). The wrapper refuses to launch with an excluded CWD,
and `ai-tools-chown` skips ownership restoration on excluded paths. One loader and one matcher in `conf.lib.sh` keep
the two in sync: an excluded path covers the path it matches and its contents, a glob included
(`ai_tools_conf__find_covering_path`), a glob-free exclusion covers its real path as well where the loader follows the
link, and a read the loader refuses — a link the sandbox account can change (`MSG-Z3Q6`), or a line the grammar does not
recognise or two signs on one directory (`MSG-D9R4`, after the library's line) — leaves neither consumer allowing a path
under that file ([ref-section-d2n3](providers.rule.md#ref-section-d2n3)).

**The refusal is worded from the kind of the line that matched**, which the loader returns beside each exclusion, since
the way back differs: a `%` line naming the CWD is a disabled project, and the refusal names
`atr projects enable <path>`; a `!` line naming it is an excluded path wherever it sits, and the remedy is to edit
that line; a line covering the CWD from an ancestor names the line, with the re-enable of the disabled project
or the edit of the excluded line as its remedy. All of them refuse identically. On a legacy `allowed-projects` a `!`
line naming or covering the CWD is refused as an excluded path with the migration named beside it, since an earlier
release wrote a disabled project that way and the migration copies the line unchanged.

## PATH ordering

Every agent wrapper lives in `/usr/local/bin`. `nvm` prepends its versioned `bin` to the front of PATH
from the operator's own `~/.bashrc`, so an agent that operator installed with `npm i -g` resolves ahead of the wrapper
and starts unconfined, as them. `path-order.sh` (`/usr/local/lib/ai-tools/path-order.sh`, `644 root:root`) runs
after that init and ranks `/usr/local/bin` in Tier 1, ahead of the nvm `bin` it leaves in Tier 4. First match wins,
so typing a launcher name reaches the wrapper and the nvm-managed binary of the same name stays shadowed.

The fragment's header lists the tiers and states only its behaviour, because operators read it before adding it to their
dotfiles. This rule records the rationale for two ordering choices omitted there: `/usr/local/sbin` and `/usr/local/bin`
lead Tier 1, matching EL's order. On systems where `/usr/sbin` links to `/usr/bin`, another order could resolve
a distribution-provided binary before an identically named binary in `/usr/local/bin`. `~/.local/bin` ranks ahead
of `~/.dotnet/tools` because the user curates the former, while NuGet populates the latter.

The fragment is sourced per-account: `atr admin operators add` offers to add the guard line to the operator's
`~/.bashrc` and `~/.bash_profile` **after** their nvm init, the one position where the ordering holds (the fragment must
follow anything that prepends to PATH, and non-login interactive shells read `~/.bashrc` only). Those two files govern
**bash**, so an account whose login shell reads its own init instead is named in the enrolment output, with the ordering
left to the operator to place there. A `~/.bash_profile` the wiring creates opens with the `. ~/.bashrc` block EL's skel
carries, since bash reads that file alone at login: the account's own init — its nvm init among it — stays read
at login, and the guard line follows it.

Per-account wiring scopes the reorder to the operators who launch the agent: root and accounts unrelated to ai-tools
keep their stock PATH, and ai-tools does not install any file into `/etc/profile.d`, leaving the host's
every-login-shell code surface untouched. The sandbox account takes its PATH elsewhere — `ai-tools-run` pins the session
PATH as a unit property, on the same Tier-1-first ordering.

### The ordering is read, not assumed <a id="ref-section-p3k8"></a>

What an unwired account costs is specific: the operator's own agent install — an `npm i -g @anthropic-ai/claude-code`
under their nvm — answers to the same name, and typing it starts an **unconfined session as them**, with their
credentials and home and none of the allowlist, SELinux or handback machinery. Nothing in a shell says which one ran.
So the wiring is not offered as shell housekeeping: `path-order.lib.sh` resolves where an account's shell finds each
enabled agent's launcher, and every message about the line is written from that reading.

The verdict is pure (`ai_tools_path_order__evaluate`) and the probing is separate, the split
[confinement](confinement.rule.md) makes for the launch decision. Four states, from the account's wiring and one winner
per launcher:

| state | the account's shell finds | what it means |
|---|---|---|
| `wired` | the wrapper, with the guard line in its init | settled |
| `clear` | the wrapper, with no guard line | right today, and lost to the next thing that prepends to PATH |
| `shadowed` | a file other than the wrapper | typing that name starts an unconfined agent |
| `unknown` | no readable answer | the reading could not be taken — a non-bash login shell, no enabled agent, a probe that did not answer |

`shadowed` outranks `unknown`, since one launcher read as shadowed states what that account gets whatever another probe
did; a launcher this host does not install a wrapper for leaves the verdict alone, its PATH having no ordering to get
wrong there. This is **advice, not a gate** — it reports where a name resolves and does not decide any access question —
so an unreadable probe asks or reports rather than refusing, the opposite direction from the predicates
in [CLAUDE.md](../../CLAUDE.md)'s security model.

A reading of **another** account is taken from a login shell of that account (`runuser`, bounded by a timeout, as root):
only its own init files can say what its sessions get, and grepping them answers for the guard line rather than
for the ordering — which is exactly the distinction the `wired`-and-still-`shadowed` case turns on, where the line is
present and something after it prepends to PATH. A reading of **this** shell does not need any privilege, which is
why `atr status` makes it: the CLI runs in the operator's own login shell, so `command -v` there resolves what typing
the name would run. The launcher name is accepted only in a launcher's own charset before it reaches that command,
and the answer only as an absolute path with no whitespace or control byte. An accepted answer is compared
with the wrapper by file identity (`-ef`), not by path: on a host where `/usr/local/sbin` is a symlink
to `/usr/local/bin` and ranks first, `command -v` names `/usr/local/sbin/<launcher>`, which is the wrapper.

The consumers read it at the moments the state can change: `operators add` (asks with the stake named, and warns rather
than passing in silence when a shadowed account declines), `atr status` (re-checks, and counts a shadowed launcher
toward its non-zero exit), and `atr admin system bootstrap` (names each shadowed operator once the toolchain it just
provisioned is in place — a reading of another account needs the root that command already holds, and a host is told it
is ready there). The base package's `%post` reads the **init files** rather than this state, naming an operator
whose guard line still points at the fragment's former path.

`install.sh` closes with the same per-operator report and one reading none of the others makes: an agent of a launcher's
name installed in a system directory (`/bin` first, where the agent's other distribution channel — its own package
rather than npm — puts it). That binary is on the host whatever an account's PATH does with it, and the install is
where the wrapper arrives beside it.

**The two findings are two situations, at two severities.** A second agent installed on the host is a **warning**
whenever it is found, since what stands between it and an unconfined session is an ordering that any later change
to a PATH can undo; the finding names the package that owns it (`rpm -qf`, so the remedy is the `dnf remove` command
rather than a path to go looking for) and says which way the per-account reading came out — every enrolled operator
resolving the launcher to the wrapper, or no operator enrolled yet. An operator the binary **wins for** is the second
situation and an **error**, carrying the code `system bootstrap` defines for it. Neither fails the install: a host
carrying both agents is supported, and what decides which one runs is the ordering. See [cli](cli.rule.md)
for the report and [providers](providers.rule.md) for what a launcher name is.

### A renamed fragment repoints the lines that name it

The guard line sources the fragment only while the file is present, so a release that moves the fragment leaves every
wired account with a line that succeeds and an ordering that stops applying, with no message on screen to say so.
The library therefore records the fragment's **former name** and repoints it, the same shape the SELinux group registry
uses for a renamed module ([confinement](confinement.rule.md)): `install.sh` repoints each enrolled operator's two init
files in the step that moved the file, the base package's `%post` does the same on an upgrade, and `operators add`
repoints before it reads. The `%post` prints one line per file it rewrote, so a host with no such line stays silent,
and then names each operator whose home it could not read or write, with the `operators add` command that rewrites
the line behind its confirm. No answer is asked for on that path: the edit is the same bounded token replacement
wherever it runs, so an upgrade completes it without the operator present.

That is the one edit this project makes to an operator's shell init without asking, and what bounds it is that it is not
a merge: it replaces one path token, inside a line this project wrote, naming a file this project moved. It does not add
a line or remove one, it leaves a file naming neither path byte-identical, and it rewrites through the existing inode
so the file keeps the owner and mode its account gave it. It does not write a sidecar: the fragment ships root-owned
and the package replaces it, and the deduplication and ordering it performs are unchanged, so the repointed line behaves
as the old one did.
