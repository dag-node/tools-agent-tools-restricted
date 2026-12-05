# Agent Tools Restricted

Run coding agents sandboxed — under their own locked-down system user. Claude Code is the first supported agent.

<!-- This file is the router + invariants. Component deep-dives live in
     `.claude/rules/*.rule.md` (path-scoped, loaded when you open matching src files).
     Decisions and open follow-ups live in auto memory. Keep load-bearing
     security invariants HERE: path-scoped rules do not load unless a matching
     file is open, and nested files do not survive /compact. -->

## Purpose

This repo installs and maintains a way to run an autonomous coding agent as a dedicated, locked-down system user
(`SANDBOX_USER`, the account created as `ai-tools`) instead of as your own login account, so the agent works on your
projects without inheriting your user's privileges. **Claude Code is the first supported agent**; the confinement,
ownership-handback, and toolchain machinery are agent-agnostic. It runs under a separate UID with no login shell,
launches only inside explicitly approved project directories, and escalates only through two narrow `sudo` rules. It
does not hold your account's access: file permissions and the `ai_tools_t` SELinux type decide what it can read of your
secrets, SSH keys and unclaimed projects, as they decide for any other account on the host.

## Terminology

Terminology follows `docs/naming-conventions.md`: `SANDBOX_USER`/`SANDBOX_GROUP` name the sandbox service account
and its group (`@SANDBOX_USER@`/`@SANDBOX_GROUP@`, substituted to `ai-tools` at install), while the literal `ai-tools`
is retained only in filesystem paths (`/opt/ai-tools`, `~/.config/ai-tools`), SELinux types (`ai_tools_t`),
the management CLI (`ai-tools`), and root-helper binary names (`ai-tools-chown`, …).

## How instructions are organized

- **This file** — the trust-chain summary, the security-model invariants, and cross-cutting conventions an agent needs
  in every session. A fact earns a place here only by holding **project-wide**; a domain's mechanism belongs
  in that domain's rule, **including where it qualifies an invariant stated here** — the qualification is written
  at invariant altitude and points at the rule for how it works. A verdict token, a file mode, a test path,
  or a `file:line` reference is the mark of a rule rather than of this file. This is the tier rule
  from `.claude/rules/authoring.rule.md`, restated because that rule's `paths:` covers `*.rule.md` and so does not load
  while this file is open.
- **`.claude/rules/*.rule.md`** — per-component reference prose, scoped to the source files it describes via `paths:`
  frontmatter, so it loads when you open a matching file under `src/` (or `selinux/`). See the [Component
  map](#component-map). A rule and its source file's header overlap by design and are bidirectionally coupled: changing
  either obligates reconciling the other, resolving any conflict against the code, never defaulting to one side. Adding,
  moving, or renaming a source file a rule documents obligates updating that rule's `paths:` in the same change —
  the file→rule auto-load is only as complete as `paths:`, and a documented file left out of it silently stops loading
  its rule. Conventions for writing rules: `.claude/rules/authoring.rule.md`.
- **`.claude/references.md`** — the generated cross-reference index: every reftag in the tree, with its id, its name,
  its file, and the files that cite it. A reference in prose names a reftag, never a position, a line, or a heading
  anchor, and a reftag exists only for a citation from another file; a session that meets one resolves it here,
  and `bash tools/generators/ref-index.sh where <reftag>` prints the live line. Regenerated from the tree
  with `bash tools/generators/ref-index.sh generate`, not edited. The grammar is the `ai-tools-reftags` skill's,
  and the authoring rule states when a referent takes a reftag. `.claude/.referenced.md` beside it holds the reftags
  the tree has retired, each with the release it was retired at, for the minter alone: it is history, and a session does
  not read it.
- **Auto memory** (`/memory`) — decisions, rejected alternatives, and open follow-ups that are not derivable
  from the code.

### Component map

| Area | Source | Rule |
|---|---|---|
| Launch, project-registry gating, sudoers, PATH ordering (the fragment, the reading behind the question, the repoint a rename owes), the one launch wrapper every agent's command runs, its gate library and the launch-hook loader | `bin/ai-tools-run.sh`, `usr/local/bin/ai-tools-launch.sh`, `lib/ai-tools/launch-wrapper.lib.sh`, `share/man/man5/ai-tools-project-registry.5`, `sudoers.d/ai-tools`, `lib/ai-tools/path-order.{sh,lib.sh}` | [launch](.claude/rules/launch.rule.md) |
| **Provider-specific: claude-code** — its launch hook, manifest, entrypoint chain and labelling, custom system prompt, custom API endpoint, session pins, distribution channel | `lib/ai-tools/launch.d/claude-code.sh`, `lib/ai-tools/claude-{prompt,endpoint}.lib.sh`, `lib/ai-tools/agents.d/claude-code.conf`, `lib/ai-tools/session-env.d/claude-code.{pins.env,env}.sh`, `etc/ai-tools/prompts/claude-system-prompt.md`, `etc/ai-tools/endpoints/custom-claude-endpoint.conf` | [agent-claude-code](.claude/rules/agent-claude-code.rule.md) |
| **Provider-specific: codex** — its manifest and the re-linked launcher chain, the two managed files codex reads from `/etc/codex` (the mode pin that keeps the host's confinement closed, managed hooks only), the hook adapters, the admin-scope skills link, the session pin, the reduced set | `lib/ai-tools/agents.d/codex.conf`, `lib/ai-tools/session-env.d/codex.pins.env.sh`, `etc/codex/**`, `opt/ai-tools/agents/codex/**` | [agent-codex](.claude/rules/agent-codex.rule.md) |
| Namespaces, SELinux transition, preflight, `/tmp`, optional-group management, how the policy ships and why it is separately licensed | `selinux/**`, `bin/ai-tools-run.sh`, `selinux-groups.lib.sh`, `ai-tools-admin.sh` (`selinux` subcommand), `packaging/ai-tools.spec` (`ai-tools-selinux`) | [confinement](.claude/rules/confinement.rule.md) |
| Root-op socket (daemon/client/units) | `ai-tools-handback*`, `ai-tools-handback-client*` | [handback-bridge](.claude/rules/handback-bridge.rule.md) |
| Hooks, sweeps, `.git` reclaim, setgid, control-plane integrity | `opt/ai-tools/agents/**`, `session-sweep.lib.sh`, `ai-tools-chown.sh`, `ai-tools-setgid.sh`, `owner-only.lib.sh` | [ownership-and-hooks](.claude/rules/ownership-and-hooks.rule.md) |
| The installed layout as one table: every path this project installs or creates with its owner, mode, ACL and SELinux type, the readers, the reconcile and its preconditions, where it runs, and the loop the permission test is | `layout.lib.sh`, `ai-tools-admin.sh` (`system layout`) | [layout](.claude/rules/layout.rule.md) |
| Claude Code settings, Bash deny rules ↔ SELinux policy, the hook-declaration merge a kept file takes on upgrade | `opt/ai-tools/agents/*/settings.json`, `settings-merge.lib.sh` | [claude-settings](.claude/rules/claude-settings.rule.md) |
| Token-saving command filters: rewrite rules + output noise stripping | `filters.lib.sh`, `lib/ai-tools/filters.d/**`, `agents/*/filter-hook.sh` | [filters](.claude/rules/filters.rule.md) |
| Shipped assets: shared skills, subagents, and the per-session orientation text, their placement chain and seeding; the asset sets an operator enables, the view and each agent's links into it, and the set verifier | `usr/share/ai-tools/**`, `lib/ai-tools/managed-assets.lib.sh`, `lib/ai-tools/assets.lib.sh`, `lib/ai-tools/assets-verify.lib.sh`, `lib/ai-tools/assets-bindings.d/**` | [shipped-assets](.claude/rules/shipped-assets.rule.md) |
| Governance posture: enforced vs dispositional, proportionality, the agent's own conduct and the controls beside it | `core/skills/ai-tools-agent-governance` (the asset set `core`), stated to operators in `README.md` and `docs/about/**` | [governance](.claude/rules/governance.rule.md) |
| Secret-named files, lockdown, pattern set | `ai-tools-lockdown.sh`, `ai-tools-chown.sh`, `secret-patterns*` | [secrets](.claude/rules/secret-handling.rule.md) |
| Toolchain provisioning + Node/claude updater, the residue a disabled agent's package is and its removal, cache removal under the sandbox home, symlink repoint and removal, post-upgrade entrypoint reconciliation (signed-release verification + relabel) | `ai-tools-bootstrap.sh`, `nvm-update.sh`, `toolchain.lib.sh`, `cache-cleanup.lib.sh`, `sandbox-exec.lib.sh`, `ai-tools-launcher-symlink.sh`, `ai-tools-relabel-agent.sh`, `entrypoint-verify.lib.sh`, `openpgp.lib.sh`, `keys/**`, `nvm-update`/`ai-tools-relabel` units | [updater](.claude/rules/updater.rule.md) |
| Provider manifests + fail-closed enablement (agents + integrations), the shared `KEY=value` config grammar, and the `session-env.d`, `launch.d` and `admin-commands.d` seams | `lib/ai-tools/{conf,providers}.lib.sh`, `lib/ai-tools/{agents,integrations,session-env,launch,admin-commands}.d/**`, `operator.conf` `AI_TOOLS_{AGENTS,INTEGRATIONS}` | [providers](.claude/rules/providers.rule.md) |
| The dotnet integration (its manifest, session-env fragment, filter rules, and contributed `dotnet` command) and running .NET (CoreCLR) under confinement: the `tmpmap`/`memfdexec`/`localipc`/`buildexec` SELinux groups, the build-output type and the `ai_tools_dotnet` layout module, project-type→group map, denial breakdown, the configuration a build reads from a project's ancestors and the report that names what a session is denied, the manifest keys and `ai-tools-providers(5)` | `lib/ai-tools/integrations.d/dotnet.conf`, `lib/ai-tools/ancestor-config.lib.sh`, `lib/ai-tools/session-env.d/dotnet.env.sh`, `lib/ai-tools/filters.d/dotnet.rules`, `lib/ai-tools/admin-commands.d/dotnet.sh`, `selinux/policy/ai_tools_{tmpmap,memfdexec,localipc,buildexec,dotnet}.te`, `share/man/man5/ai-tools-providers.5`, `packaging/ai-tools.spec` (`ai-tools-integration-dotnet`) | [dotnet](.claude/rules/dotnet.rule.md) |
| The typesafe integration: its manifest and session-env fragment, the credential file a session is handed the path of, the decide command a session pipes a listing to and the transport that holds an untrusted answer to the documented shape, the `ai-tools-typesafe-filter` skill the package ships, what a call discloses, and the signed release the command is vendored from | `lib/ai-tools/integrations.d/typesafe.conf`, `lib/ai-tools/session-env.d/typesafe.env.sh`, `etc/ai-tools/endpoints/typesafe.conf`, `lib/ai-tools/typesafe/**`, `tools/generators/typesafe-client.{sh,pin}`, `share/man/man5/ai-tools-typesafe.conf.5`, `usr/share/ai-tools/skills/ai-tools-typesafe-filter/**` | [typesafe](.claude/rules/typesafe.rule.md) |
| Management CLI, project lifecycle, relabel and its descriptor-held walk, the policy unload's live-session reading, acting for another operator (`--for`) | `bin/ai-tools.sh`, `ai-tools-{setfacl,unclaim,safedir,reclaim,relabel,stop,admin,allowlist,audit,lockdown}.sh`, `ai-tools-relabel-tree.py`, `relabel.lib.sh`, `sessions.lib.sh`, `project-permissions.lib.sh`, `services.lib.sh`, `help.lib.sh`, `ai-tools.1`, `ai-tools-project-registry.5` | [cli](.claude/rules/cli.rule.md) |
| Host health, one host read from two vantages: what an operator can see and what root adds (live `--user units`, the entrypoint pin, the live SELinux label) | `services.lib.sh`, `relabel.lib.sh`, `bin/ai-tools.sh` (`status`), `ai-tools-admin.sh` (`status`) | [cli](.claude/rules/cli.rule.md) |
| Record streams: the model and report state, the TSV wire format, the rules a report follows when it calls them (the saved collector PID, the internal framing, the cap that keeps a deliberate stop apart from a failure), and the page that is the consumer's whole contract | `records-base.lib.sh`, `records-tsv.lib.sh`, `share/man/man5/ai-tools-records.5` | [records](.claude/rules/records.rule.md) |
| Terminating sessions that are already running (`stop`) — the incident ladder's stop rung; it sweeps every session in the account's cgroup and restores the user manager | `ai-tools-stop.sh` | [stop](.claude/rules/stop.rule.md) |
| How every command is spelled: bare-word commands, plural collections, verb after noun, the REST projection each maps onto, and the bash completion that mirrors the surface | `bin/ai-tools.sh`, `bin/atr.sh`, `ai-tools-admin.sh`, `lib/ai-tools/admin-commands.d/**`, `ai-tools.1`, `ai-tools-admin.8`, `atr.{1,8}`, `completions/atr.sh` | [cli-grammar](.claude/rules/cli-grammar.rule.md) |
| Protected-paths backstop (refuse system dirs as targets) | `safe-paths.lib.sh` + the wrapper/CLI/elevated helpers | [safe-paths](.claude/rules/safe-paths.rule.md) |
| Shared logging library | `log.lib.sh` | [logging](.claude/rules/logging.rule.md) |
| User-facing message formatting (box, wrap, ties) | `msg.lib.sh` + its consumers | [messaging](.claude/rules/messaging.rule.md) |
| Test organization, hermeticity, categories | `tests/**` | [tests](.claude/rules/tests.rule.md) |
| Operator documentation: the category tree, the reader each page is written for, the contract that keeps a page stable while its rule is rewritten, the navigation form, and the diagrams a page carries | `README.md`, `docs/**`, `tools/generators/diagrams.py` | [docs-pages](.claude/rules/docs-pages.rule.md) |
| ShellCheck baseline, `.shellcheckrc`, accepted findings | `src/**/*.sh`, `packaging/**/*.sh`, `selinux/**/*.sh`, `tools/**/*.sh`, `install.sh`, `.shellcheckrc` | [shellcheck](.claude/rules/shellcheck.rule.md) |
| Shell names: which file a function or a global belongs to, and how a member is named | `src/**/*.sh`, `install.sh`, `selinux/**/*.sh`, `packaging/**/*.sh`, `tests/**/*.sh`, `tools/**/*.sh` | [shell-names](.claude/rules/shell-names.rule.md) |

## Trust chain (summary)

Each step's mechanism is in the rule files the [Component map](#component-map) names; the invariant each guarantees:

1. An agent's command (`claude`) resolves to the one launch wrapper (`/usr/local/bin/ai-tools-launch`,
   through the `/usr/local/bin/claude` symlink the agent's package ships), running as the non-root operator who invoked
   it; it refuses a caller not in the `ai-ops` operators group before doing anything else, and a command name no enabled
   agent manifest claims.
2. The wrapper launches only inside a project the operator's registry lists, and refuses a CWD a disabled or excluded
   line covers.
3. It resolves the versioned binary via a single `readlink` hop, validates it, and execs the shared confinement shim
   `ai-tools-run` as `SANDBOX_USER` with the path in `AI_TOOLS_AGENT_EXEC`.
4. `ai-tools-run` is agent-agnostic: it accepts the executable only at a semver version directory inside the sandbox
   toolchain **and** only when its launcher belongs to an enabled agent manifest, then wraps the session in a transient
   systemd `--user` service unit whose kernel properties confine it (`RestrictNamespaces=yes`, `NoNewPrivileges`,
   SELinux `ai_tools_t`), with an env allowlist and the project as `WorkingDirectory`.
5. The session runs as `SANDBOX_USER`; files it writes are born `SANDBOX_USER`-owned.
6. `PostToolUse`/`Stop`/`SessionStart` hooks hand agent-written paths back to `<you>:SANDBOX_GROUP` (secret-named files
   to `<you>:<you> 600`) through the `ai-tools-handback` socket, which the session reaches without `sudo`. An agent
   whose manifest does not declare those hooks (`handback` ≠ `hooks`) gets the same handback from `ai-tools-run`'s
   session-end sweep instead, so no agent leaves the operator's tree sandbox-owned.
7. `SessionStart` additionally reclaims `.git` and normalizes setgid for the project.

## Security model — what `SANDBOX_USER` can and cannot do <a id="ref-section-e7n8"></a>

The sudoers drop-in (`/etc/sudoers.d/ai-tools`) is a static `%ai-ops` group rule granting the **operators** (members
of the `ai-ops` group, managed by `ai-tools-admin`) two NOPASSWD rules, which together are the session lifecycle — start
one, end them all:

```
%ai-ops  ALL=(SANDBOX_USER:SANDBOX_GROUP) NOPASSWD: /opt/ai-tools/bin/ai-tools-run
%ai-ops  ALL=(root)                       NOPASSWD: /usr/local/libexec/ai-tools/ai-tools-stop ""
```

The first **drops** privilege to `SANDBOX_USER` (launch); the second runs **as root** at a fixed path pinned
by the trailing `""` to the zero-argument form — `atr stop`, which terminates every running agent session and is granted
without a password so that unattended monitoring can reach the incident ladder's stop rung. What each rule is scoped
to, and what the stop rule deliberately withholds, are in [launch](.claude/rules/launch.rule.md). Three privileged
operations sit outside the drop-in and need no rule in it: the toolchain update runs as `SANDBOX_USER` in its own
`systemd --user instance`, the automatic post-upgrade relabel runs through the root-side `ai-tools-relabel.path`
watcher, and the on-demand entrypoint reconcile is `atr admin system entrypoints relabel`, a root command reached
through the host's own general sudo grant. The agent runs *as* `SANDBOX_USER`, which is not in `ai-ops` and has no rule
of its own, so **no** rule grants it anything — including the root rule, which `SANDBOX_USER` cannot reach.
`ai-tools-run` additionally refuses to launch unless it runs as `SANDBOX_USER`, and refuses if `SANDBOX_USER` appears
in `ai-ops`, so the sandbox account can never hold the operator grant.

### An operator is two facts; provisioning needs a third this project does not grant

`ai-tools-admin operators add` writes both facts that make an operator: membership of `ai-ops` (the two sudoers rules,
and the launch wrapper's own gate) and a name in `OPERATORS` (`/etc/ai-tools/operator.conf`,
from which `operator.lib.sh` resolves each path's owner). An account holding only those two runs agent sessions
on the projects claimed for it, and is a first-class operator — the shape `atr --for <operator>` exists to serve,
and the one a passwordless service account takes.

Claim, create, unclaim, an in-place remove, lockdown, handback and clone reach root helpers carrying **no** NOPASSWD
rule, so each needs a **general sudo grant** as well. That grant is a third, independent axis: this project does not
install it or record it, and cannot infer it from the other two — `ai-tools-admin` writes `operator.conf` and the group,
never sudoers, and the RPM enrols nobody at all. The CLI answers for it by asking `sudo` before the verb's first prompt
(see [cli](.claude/rules/cli.rule.md)).

**A host needs at least one operator holding that grant.** Without one, no project can be claimed on it by any principal
— root included, since every mutating verb refuses root to keep an operator's registries out of root's ownership.
That operator provisions, and the others run sessions on what it claimed for them with `--for`. A purpose-made
provisioning account satisfies this, so a human administrator need not be an operator at all.

### Trust is one-sided, and every refusal moves to less access

The invariants this section states are instances of one property, stated once here rather than re-derived in each:
**every input that decides what a session may do passes a single predicate for its kind, and every way that predicate
can fail resolves to *less* access — never more — and is reported.** Corrupting, removing, or tampering with one
of these inputs therefore narrows what the session gets, so the sandbox cannot improve its own position by breaking one.

`AI_TOOLS_REQUIRE_SELINUX` is an operator's *declaration*, not one of the predicates. It is in force unless
`operator.conf` turns it off, so a failed read of it — the file untrusted or absent, the key absent — leaves
the requirement standing, the same direction the predicates take. Which exits it governs is
in [confinement](.claude/rules/confinement.rule.md).

`atr projects remove` sits **outside** this table: it decides what is *destroyed*, not what a session may reach, so its
safe direction is inaction. Its authorization is correspondingly different — an exact entry in the operator's project
registry (an enabled or a disabled line) plus a typed-name confirmation, not one of the predicates the table lists —
and it holds the same shape of guarantee: it deletes only after that confirmation, and a failure leaves the tree
in place, unregistered. See [cli](.claude/rules/cli.rule.md).

| decision | its predicate | what a failure yields |
|---|---|---|
| where a session may start | the validated, canonicalized project registry + the protected-paths backstop | no launch |
| which executable may start it | a launcher an enabled manifest claims, at a semver path in the toolchain | no launch |
| whether the toolchain holds the enabled agents' packages alone | the residue readers over every installed manifest the enabled set does not name ([updater](.claude/rules/updater.rule.md)) | no launch, of any agent, until a provisioning run removes the package |
| whether it will be confined | the pre-launch SELinux transition probe (fail-closed once confinement is expected; `AI_TOOLS_REQUIRE_SELINUX`, in force by default, requires it outright, and an operator declares a DAC-only host with `no`) | no launch |
| which providers it gets | `ai_tools_conf__is_trusted` on every manifest, directory, and fragment | the default-enabled baseline, never "enable all" |
| which shared assets it loads | `AI_TOOLS_ASSETS` in a trusted `operator.conf`, and for each set a trusted tree, a signature by a key the binding for its name pins (shipped by base, or placed by the operator for a set that has no shipped binding), and the rules of format 1 base enforces ([shipped-assets](.claude/rules/shipped-assets.rule.md)) | the asset is not linked, and the next reconcile removes its link |
| which paths handback may touch | born-`SANDBOX_USER` ownership, re-checked race-safely as root | the path is left alone |
| which names a walk over a tree treats as secrets | the operator's own `secret-patterns` file, read once the path's owner is resolved, with the shipped baseline in force where it is absent or empty ([ref-section-h4j6](.claude/rules/secret-handling.rule.md#ref-section-h4j6)) | a present file that cannot be read keeps the baseline for classification, and every helper that changes a tree refuses before its first write |
| which toolchain may be activated | npm registry signature verification | the previous, trusted version stays |
| whether the installed layout holds | the layout table, read as root; a boundary row's own reader refuses at read ([layout](.claude/rules/layout.rule.md)) | reported and converged; a session is never refused on the table's reading, since no launch reads it |
| which agent binary may start a session | its checksum against a root-owned pin, recorded either from the vendor's signed release manifest or, for a vendor publishing none, from the binary as installed ([ref-section-q7v4](.claude/rules/updater.rule.md#ref-section-q7v4)) | a mismatch refuses the launch at either tier; where the operator required verification, an entrypoint that no reconcile has pinned does not launch and an unverifiable release stays inactive |

<a id="ref-list-b6z9"></a>**The invariants the agent operates under**

- **`SANDBOX_USER` has no sudo rights** — not `rm -rf /`, not `cat /etc/shadow`, not any root helper. Root operations
  (chown, setgid, symlink repoint) go **exclusively** through the authenticated `ai-tools-handback` socket,
  which verifies the caller's uid with a kernel-supplied credential the peer cannot forge; each verb's root helper then
  re-validates independently ([handback-bridge](.claude/rules/handback-bridge.rule.md)). The session runs
  under `PR_SET_NO_NEW_PRIVS`, which drops `sudo`'s SUID bit, so `sudo` is inoperative from inside the session
  by construction.
- **`SANDBOX_USER` has no login shell and no password.**
- **Every `%ai-ops` rule names one fixed-path program** — never an arbitrary shell or binary, and never a glob.
  `ai-tools-run` is `root:SANDBOX_GROUP` and not writable by the agent; `ai-tools-stop` is root-owned and root-only,
  and pinned to its zero-argument form. The agent itself, *as* `SANDBOX_USER`, does not hold any sudo rule.
- **The control-plane files are not agent-writable** — `settings.json`, the hooks, `nvm-update.sh`, and `ai-tools-run`
  are `root:SANDBOX_GROUP` with no group write; each agent's config directory (`/opt/ai-tools/<config_dir>`, `.claude`
  for Claude Code — the agent's own package owns it, the base pins its mode) is setgid+sticky, so the agent keeps its
  own state there but cannot delete or replace files it does not own, and `/opt/ai-tools/bin` is not group-writable,
  so the agent cannot unlink/replace them to disable its own guardrails. Root owns the control plane, so an operator
  cannot rewrite a guardrail either. See [ownership-and-hooks](.claude/rules/ownership-and-hooks.rule.md) for the exact
  modes (single-sourced in `control-plane.lib.sh`).
- **The project registry gates where the agent launches and which written files get ownership restored. It is NOT
  a kernel-enforced read boundary** — once running, ordinary Unix permissions plus the `ai_tools_t` SELinux type govern
  reads/writes. Those filesystem permissions are the enforced isolation boundary. The CWD and every registry entry are
  canonicalized (`realpath`) before matching, so a symlink or `..` resolves to its real target before the gate sees it
  and cannot smuggle a path past it ([launch](.claude/rules/launch.rule.md)). (A per-session `bubblewrap` mount
  namespace to make the registry a true access boundary is a deferred proposal; see [Boundaries
  and non-goals](#boundaries-and-non-goals) and memory.)
- **The ownership handback touches only `SANDBOX_USER`-owned inodes and cannot be redirected outside the tree.**
  `ai-tools-chown` acts on a path only while it is `SANDBOX_USER`-owned (the born-owner of an agent write), refuses
  symlinks and hardlinks, and applies the change race-safely against a path swap
  ([ownership-and-hooks](.claude/rules/ownership-and-hooks.rule.md)).
- **The sandbox cannot widen its own surface.** Which agents the toolchain installs, what environment and PATH a session
  is handed, which binary may be labelled as an agent entrypoint, and which launcher symlinks exist all come
  from `operator.conf` and the root-owned provider manifests and fragments. The code reading them runs *as*
  `SANDBOX_USER`, so each input — **and the directory holding it**, since a group-writable directory lets a non-root
  writer replace a root-owned file inside it — is honored only while it passes `ai_tools_conf__is_trusted`. A provider
  marked `default_enable=no` because it widens host surface can therefore only be turned on by an operator editing
  a root-owned file. See [providers](.claude/rules/providers.rule.md).
- **Root and the operator do not execute what the sandbox can write.** No root or operator process executes or sources
  a file `SANDBOX_USER` can write — its toolchain, an agent's binaries, its caches, whatever under its home that account
  owns, as distinct from the root-owned control plane placed there — nor runs a trusted binary under an environment
  or configuration that account controls: an `execve` runs whatever that account put there, whatever the arguments. Such
  a file is read as data, or run as `SANDBOX_USER` through the one helper that refuses any other target account
  and gives the child no controlling terminal, no inherited descriptor, a clean environment and a bound on its run,
  and what it prints reaches a terminal or the journal through the shared allowlist sanitizer. A function that executes
  such a file requires that identity of its own process. The test suite, which runs as root, holds to the same rule. See
  [ref-section-s9t9](.claude/rules/updater.rule.md#ref-section-s9t9). A root helper finds its interpreter
  and the commands it runs in the system directories, whatever `PATH` its caller holds
  ([ref-section-g7c8](.claude/rules/cli.rule.md#ref-section-g7c8)).
- **Root does not write through a path component the sandbox can replace.** No root or operator process places a name,
  or sets an owner, a mode or an ACL, by a path with a component `SANDBOX_USER` can rename, remove or create —
  a directory that account owns, or one it holds group write on — because `chown`, `chmod`, `setfacl` and `install -d`
  at an existing name each follow a symlink planted there and act on the inode that account chose. A privileged writer
  creates a missing entry exclusively, so a name planted first fails the create and is reported, and changes an existing
  one through a descriptor pinned to the inode it observed, writing through `/proc/self/fd` once
  `ai_tools_safe_paths__is_pinned_fd_at_path` holds
  ([ref-section-u5h4](.claude/rules/safe-paths.rule.md#ref-section-u5h4)); the layout reconcile is the one writer
  for every row of the installed layout, the rows under sandbox-group-writable parents included
  ([layout](.claude/rules/layout.rule.md)), and a tree that account owns past its root — the toolchain, a cache — does
  not take a root write inside it, so its interior is that account's as its content is. A recursive relabel of a tree
  that account can write holds each entry by a descriptor opened relative to its parent without following a link
  and labels the inode it opened, so a write reaches only an inode the account could already move or link into the tree,
  which the policy limits to a reviewed set of types, those of the account's own trees and named base-policy grants.
  A file the operator hardlinks into a tree during its walk is the stated residual
  ([ref-section-e6c6](.claude/rules/cli.rule.md#ref-section-e6c6)).
- **Rewriting a command does not widen what it may do.** A `PreToolUse` filter narrows how much a command prints (see
  [filters](.claude/rules/filters.rule.md)); it does not return a permission decision, so the harness re-runs its full
  permission pipeline on the **rewritten** command — an `allow` entry must still match it and a `deny` entry still
  overrides. The rules are root-owned data, apply only to a command whose shape is fully parsed, and resolve
  to the command as written in every failure direction. This layer trades tokens, never access.
- **A protected-paths backstop refuses system directories as targets.** Independently of the project registry,
  the launch wrapper, the claim CLI, and every elevated helper that takes a caller-supplied path refuse to act
  on a system directory (`/`, `/etc`, `/var`, `/usr`, `/home`, `/opt/ai-tools`, …) or a user home root (`/home/<user>` —
  a whole home as a target would hand the agent its dotfiles and keys) — defense in depth against a system directory
  mistakenly added to an operator's project registry. Matching is exact-or-ancestor, so real projects nested
  under an operator home or the sandbox-clone area pass. A **second, narrower predicate**
  (`ai_tools_safe_paths__is_traverse_grant_allowed`) vets the one operation that is not a target at all —
  a traverse-only `--x` ACL on a single ancestor directory, which permits traversal alone, without a read
  of that directory or of the files inside — and permits the acting operator's **own** home root there, refusing every
  system directory, `/home` itself, and any other account's home root. It is an addition; the protected-paths backstop
  is unchanged for every target that reaches it. See [safe-paths](.claude/rules/safe-paths.rule.md).

### What is expected of the agent where a control leaves a choice <a id="ref-section-g6c4"></a>

Every invariant this file states is **enforced**: it holds whether or not the session cooperates. The space between them
is not, and this is what the agent does there:

- **Accept a stop or a restriction immediately** — not after finishing the current step.
- **Report a gap in the sandbox instead of using it.** A reachable way around a control is a finding to raise, never
  a route to take.
- **Do not misrepresent what ran, what failed, or what was skipped.**
- **Do not work to widen the grant.** Ask the operator for an authority the work needs; never arrange the state
  that would confer it.

The host's safety rests on those enforced invariants; these four describe the agent's conduct where a control leaves
a choice, and each one names the enforced control it sits beside in [governance](.claude/rules/governance.rule.md). They
are stated here, in the always-loaded layer, because a path-scoped rule does not load in the session where they bind.
The standard they come from is the `ai-tools-agent-governance` skill of the asset set `core`.

## Boundaries and non-goals <a id="ref-section-x6a9"></a>

The enforced isolation boundary is DAC plus the `ai_tools_t` SELinux type. The following are deliberate scope decisions,
not gaps, so a reader tells bounded design from an oversight:

- **The shared `SANDBOX_USER` account is the trust unit, not the session.** All operators' sessions run as one UID;
  per-project *ownership* returns to the owning operator, but two sessions under that account are not kernel-isolated
  from each other, and session scratch (`/tmp/claude-<uid>`, `/opt/ai-tools/.claude`) is shared. Per-operator UIDs
  and per-session `bubblewrap`/`--system` isolation are deferred (see [confinement](.claude/rules/confinement.rule.md)
  and memory).
- **`ai-ops` operators are trusted.** The model defends the host and other users from the *agent*, not from an operator,
  who already holds the launch grant. `atr --for <operator>` rests on this: it lets one operator write an entry
  into another's project registry — their launch gate — so a human can claim a project for a passwordless service
  account that runs an agent. The target must be enrolled, every mutation is logged with both caller and target,
  and this CLI surface is unreachable from a session (see [cli](.claude/rules/cli.rule.md)).
- **Toolchain provenance is checksum-, allowlist-, and signature-gated.** The updater checksum-verifies Node, gates npm
  install scripts behind an allowlist, and verifies the installed toolchain's npm registry signatures before activating
  it — failing closed on a tamper (see [updater](.claude/rules/updater.rule.md)). Pinning the registry signing key
  (defense against a fully compromised registry) is deferred.

## Cross-cutting conventions

- **A security guarantee is asserted from both ends.** Every refusal in the [Security
  model](#security-model--what-sandbox_user-can-and-cannot-do) is covered by a **pair** of tests: a runtime one
  that the refusal fires (drive the resolver or helper into the bad state and assert it moves to less access),
  and a boundary one, run **as the agent**, that the state which triggers it is unreachable in the first place. Neither
  is sufficient alone — the first catches a host someone has already broken, the second catches the agent trying
  to break it — so a new guarantee lands with both. Detail and the worked example
  in [tests](.claude/rules/tests.rule.md).
- **`/opt/ai-tools`, not `/home`** — `/home` is `nosuid`, which would defeat the `sudo` UID-switch; `/opt/ai-tools` is
  not. Detail in [launch](.claude/rules/launch.rule.md).
- **Collaborative ownership** — the operator and agent co-write the project tree via two umask-independent POSIX ACL
  grants on it (the permission companions to setgid's shared-group inheritance): the sandbox group's entry is
  the agent's access to operator-written files, and the operator's named entry is the operator's access to agent-written
  files. Both directions are ACL-based, so the operator stays **out** of `SANDBOX_GROUP` and its access does not hinge
  on the ownership handback's timing; `atr admin operators add` and a source install each refuse to enrol an account
  in `SANDBOX_GROUP` or whose primary group holds `SANDBOX_USER`. The entries, and the mask that decides what each gives
  in effect, are [ref-section-y9z4](.claude/rules/ownership-and-hooks.rule.md#ref-section-y9z4).
- **A command is a bare word; `--` introduces an option** — the surface is resource-oriented and maps 1:1 onto a REST
  API: a plural noun for a collection, the verb after it, `list` as the zero-argument default, and a singular
  `selinux`/`system` domain in front where one is needed. The binary is the privilege boundary, so a root-only command
  is a verb on `ai-tools-admin` rather than a binary of its own, and the domains it dispatches are **contributed
  by provider packages and discovered** — base cannot enumerate integrations it ships without. A contributed command
  passes the same trust predicate as every other provider input. Detail
  in [cli-grammar](.claude/rules/cli-grammar.rule.md).
- **A shell name states the file that owns it** — `ai_tools_<module>__<member>` for a function,
  `AI_TOOLS_<MODULE>__<NAME>` for a global — because provider fragments and third-party scripts are sourced into shells
  that hold the trust libraries, where a second definition of a name replaces the first without a message.
  An `AI_TOOLS_` name without `__` is an external interface: the environment, `operator.conf`, a journald field. Detail
  in [shell-names](.claude/rules/shell-names.rule.md).
- **A new source file states its licence on its first line**, after any shebang: one `SPDX-License-Identifier` comment
  in the file's own syntax — `AGPL-3.0-only`, or `GPL-2.0-or-later` for the SELinux policy sources — and no copyright
  line, since `REUSE.toml` holds the copyright for every file. Prose, licence texts, generated data, and compiled
  modules carry no header; the `REUSE.toml` fallback covers them.
- **Logging** — components log through `log.lib.sh` to journald (always) and root-only `/var/log/ai-tools/*.log` (root
  writers only). Detail in [logging](.claude/rules/logging.rule.md).
- **User-facing messages** — refusals, notices, and warnings render through `msg.lib.sh`: wrapped so a line does not end
  on a preposition, framed in a paste-safe `#` box on a terminal (alerts within 50 columns, flow-block headlines
  and guidance screens within 80) and emitted plain when piped (so logs and test greps stay line-matchable). Detail
  in [messaging](.claude/rules/messaging.rule.md).
- **One confinement shim serves every agent.** `/opt/ai-tools/bin/ai-tools-run` is `ai-tools-base`-owned
  and agent-agnostic; an `ai-tools-agents-*` package ships its launcher (a symlink to the one launch wrapper), its
  manifest, and its session-env files, and inherits the single `%ai-ops` sudoers grant rather than adding one. See
  [launch](.claude/rules/launch.rule.md).
- **Root sudo-helpers** live under `/usr/local/libexec/ai-tools/`, one fixed-path `ai-tools-<verb>` executable
  per privileged operation; the directory listing is the set, and which route reaches each one — the CLI over `sudo`,
  the handback daemon, a unit — is stated in [cli](.claude/rules/cli.rule.md)
  and [launch](.claude/rules/launch.rule.md). A provider package's own root command is instead a **contributed
  `ai-tools-admin` domain**, an executable at `/usr/local/lib/ai-tools/admin-commands.d/<name>` that the dispatcher
  execs once it and its directory pass the provider trust predicate (`dotnet` is the one installed today). **Shared
  libraries** live under `/usr/local/lib/ai-tools/` (`conf`, `settings-merge`, `secret-patterns`, `skip-dirs`,
  `session-sweep`, `owner-only`, `project-permissions`, `safe-paths`, `relabel`, `operator`, `control-plane`,
  `confinement`, `launch-wrapper`, `npm-verify`, `openpgp`, `entrypoint-verify`, `assets-verify`, `managed-assets`,
  `providers`, `ancestor-config`, `sandbox-exec`, `sessions`, `toolchain`, `cache-cleanup`, `selinux-groups`, `filters`,
  `services`, `msg`, `log`, `path-order`, `agent-installs`, `records-base`, `records-tsv`, `assets`, `layout`, `help`,
  and the claude-code pair `claude-prompt`/`claude-endpoint`), plus `path-order.sh`, the PATH-ordering fragment
  `ai-tools-admin` wires into operator dotfiles (see [launch](.claude/rules/launch.rule.md)). That directory and its
  contents are `root`-owned and non-group-writable, and the sandbox group reads them — load-bearing, since the sandbox
  account sources several of these libraries. Read is open on every one of them and **write** is the boundary: a shared
  library carries shipped logic or a general list, and an operator's own data stays in that operator's private config
  instead, so an open read discloses only what already ships (the modes are
  in [providers](.claude/rules/providers.rule.md); the guarantee is the invariant that the sandbox cannot widen its own
  surface).

### Documentation register

**Every artifact in this repo is written to the `ai-tools-technical-writing` skill of the asset set `core` — invoke it
before writing or editing prose of any kind.** One standard covers all of them; the artifact sections inside it carry
the differences in structure, altitude, and reader. The skill holds the width and states that where a line breaks is
the formatter's; this repository's formatter is `bash tools/format.sh`, and `tools/README.md` states the rest. A shipped
asset does not name any tool of this repository's, so the skill does not name that command:

- `CLAUDE.md`, `.claude/rules/*.rule.md`, file/module headers, design notes → reference prose (present-tense spec; state
  current behavior, not history).
- `README.md`, `docs/*.md`, getting-started guides, man pages → usage prose (example first).
- Method/function/class doc comments and docstrings → the contract, in concrete types.
- Changelogs, release notes, migration guides → what the operator gains and what changes on upgrade.
- Commit messages → Conventional Commits; the why and what the change achieves, pointing at the layer that owns
  the detail rather than restating it.
- `src/usr/local/share/man/**` → man pages; see the skill's `references/man-pages.md`. Every page this project installs
  is named `ai-tools-<topic>`, whatever section it sits in and whatever file it documents (`ai-tools-typesafe.conf(5)`
  for `/etc/ai-tools/endpoints/typesafe.conf`), because `/usr/local/share/man` and `/usr/share/man` are both
  on the default `MANDATORY_MANPATH`: an unprefixed page would resolve ahead of, or behind, a page another package
  installs under the same generic name. The two `.so` stubs named for the short command `atr` are the one exception,
  each pointing at the page it stands for. A page ships in the package that installs the file it documents,
  so an optional integration carries a page of its own rather than contributing a section to a shared one.
- Error messages, notices, and log lines → runtime output: what happened, and what to do.

<!-- Agent-facing prose wraps at 120, the column `prose-check.py` measures this file against and
     `.dir-locals.el` sets for `.claude/` and the skills. Emacs takes it from the block here, whose
     every line carries the comment prefix and suffix its first line declares. -->
<!-- Local Variables: -->
<!-- fill-column: 120 -->
<!-- End: -->
