---
paths:
  - "src/usr/local/lib/ai-tools/conf.lib.sh"
  - "src/usr/local/lib/ai-tools/providers.lib.sh"
  - "src/usr/local/lib/ai-tools/agents.d/**"
  - "src/usr/local/lib/ai-tools/integrations.d/**"
  - "src/usr/local/lib/ai-tools/session-env.d/**"
  - "src/usr/local/lib/ai-tools/launch.d/**"
  - "src/usr/local/lib/ai-tools/admin-commands.d/**"
  - "src/usr/local/share/man/man5/ai-tools-project-registry.5"
  - "src/usr/local/share/man/man5/ai-tools-providers.5"
  - "src/usr/local/share/man/man5/ai-tools-operator.conf.5"
  - "src/etc/ai-tools/operator.conf"
---

# Provider manifests, enablement, and integrations

The toolchain and launch layers provision providers without naming any: which providers exist, and how each is
provisioned, comes from per-package manifests gated by `operator.conf`, resolved by `providers.lib.sh`. Two provider
kinds share the mechanism:

- **Agents** (`ai-tools-agents-*`) — the AI coding agents. `ai-tools-bootstrap`/`nvm-update` install each enabled
  agent's npm package and symlink its launcher (see [updater](updater.rule.md)).
- **Integrations** (`ai-tools-integration-*`) — host-toolchain layers. `ai-tools-run` sources each enabled integration's
  session-env fragment (see [launch](launch.rule.md)).

## Manifests

Each installed member package ships one manifest, `/usr/local/lib/ai-tools/{agents,integrations}.d/ <name>.conf`,
`644 root:root`. `<name>` (the basename) is the name an operator writes, after its kind prefix, in `AI_TOOLS_AGENTS`
(`agent-<name>`) / `AI_TOOLS_INTEGRATIONS` (`integration-<name>`). It is `KEY=value` data — **parsed, never sourced**,
the same posture as `operator.conf`/`skip-dirs.lib.sh`, so a malformed or tampered manifest cannot execute code
in the privileged scripts that read it:

- agents: `npm_package` (the registry package), `launcher` (the bin symlinked at `/opt/ai-tools/bin/<launcher>`,
  and the name `ai-tools-run` matches an executable against to decide whether it may launch), optionally
  `launcher_target` (the executable that launcher is re-linked at, for a package whose own launcher is a shim — see
  [`launcher_target`](#launcher_target--where-the-versioned-launcher-points)), `display_name` (what the launch banner
  and the unit description call it), optionally `login_command` (the re-login command `ai-tools-run` names
  in the warning it prints after a session ends within seconds of starting, for an agent whose login is a subcommand
  rather than a prompt inside the session), `handback` (which side converges ownership), `entrypoint_fcontext`
  and `config_dir` (the two paths it declares to SELinux), optionally `entrypoint_link_fcontext` (a second name its
  package gives the entrypoint's file), `skills_dir` / `subagents_dir` (where inside its config directory it reads each
  shared asset kind, so the shared copies can be symlinked in — see [shipped-assets](shipped-assets.rule.md)),
  `asset_profiles` (the asset formats it implements, which decide whether an asset requiring a profile links for every
  agent; `ai-tools-providers(5)` states how an absent key and an unknown token read,
  and [shipped-assets](shipped-assets.rule.md) what the resolver does with them), optionally `skills_root` (the absolute
  path an agent that reads the whole skills view from outside its config directory reads it at, which the assets
  reconcile reports and does not write — see [shipped-assets](shipped-assets.rule.md)), `memory_file` (the filename
  that agent's product reads as user-scope instructions, where the shared orientation text is linked), `managed_files`
  (the kept-across-upgrade files its product reads from a fixed path outside the control plane — each one a plain name
  directly under `/etc/<name>/`, shipped with a pristine copy of the same name under `/usr/share/ai-tools/<name>/`
  that the two status reports compare the live file against — reported, never enforced, since no such file holds
  a guarantee; codex's `/etc/codex` pair is the instance, [agent-codex](agent-codex.rule.md)), `default_enable`, and —
  optionally — the three release-verification fields.
- integrations: `default_enable`, and optionally the three keys the SELinux layer reads — `build_output_dirs` (the
  directory names that hold the toolchain's build output, which `relabel.lib.sh` reads from every installed manifest
  through `ai_tools_providers__list_integrations_declaring` and maps to the build-output type), `selinux_layout_module`
  (the policy module that types them at creation, loaded with the integration), and `selinux_groups` (the optional
  groups the toolchain needs, which the status reports name when not loaded) — plus the pair `ancestor-config.lib.sh`
  reads through that same reader: `project_markers` (the filename globs that mark a directory as this toolchain's
  project) and `ancestor_config_files` (the configuration filenames its build reads from a project's ancestor
  directories). What each is for is in [dotnet](dotnet.rule.md).

`ai-tools-providers(5)` is the operator's statement of every key, and a manifest's own header is a pointer to it:
a manifest is package data replaced on upgrade, so a description that lives in the file is one an upgrade rewrites
for no settings change, and one that lives in the page reaches every host with the package. The same placement rule
holds for the config files an operator holds (see [A config file's header is
a pointer](#a-config-files-header-is-a-pointer)).
- either kind: `admin_summary`, the one-line description `ai-tools-admin --help` prints for the command domain this
  package contributes (see [The interface a contributed command
  declares](#the-interface-a-contributed-command-declares)). Optional; a package that does not contribute a domain has
  no use for it, and a domain whose manifest omits it is still listed.

Either kind may also ship `session-env.d/<name>.env.sh`, keyed by the same `<name>` — one flat namespace across both
kinds, so a provider name is unique host-wide — and an agent ships `session-env.d/<name>.pins.env.sh` beside it.
A package with root-only administration of its own additionally ships `admin-commands.d/<name>`, keyed the same way,
which is the `<name>` domain of `ai-tools-admin`. A package with commands of its own may additionally ship
`filters.d/<name>.rules`, keyed the same way, carrying the token-saving rules for those commands (see
[filters](filters.rule.md)). That set is read by an agent's filter hook rather than by `ai-tools-run`, and it is not
gated on provider enablement — a rule is inert unless the agent runs the command it matches — so it is a rule-set name
rather than a provider capability.

`ai-tools-base` owns the provider directories (`agents.d`, `integrations.d`, `session-env.d`, `launch.d`,
`admin-commands.d`), ships `providers.lib.sh`, and owns their readers: the `ai-tools-run` shim, the launch wrapper
and the `ai-tools-admin` dispatcher; each member package ships only its own files into them.

## Agent identity is manifest data

A function that behaves differently per agent reads the difference from that agent's manifest — a field read
through `providers.lib.sh`, or an argument its caller read from one — and does not branch on an agent's name.
Agent-specific data, such as the names an entrypoint is invoked under or a state file it keeps, becomes a manifest key,
so a further agent is a new manifest rather than an edit to every function. The unit suites drive the seam
through a synthetic manifest named for no shipped agent (`acme`), so a literal agent name in code fails the fixture;
a test that asserts a shipped manifest's content names that agent as data.

A control an agent's own configuration expresses — a permission rule, a hook behaviour — is built for every agent
that can express it at a reasonable cost. Where one cannot, the control ships for the others and that agent's rule
states the gap, so its absence is not read as coverage: every typesafe `decide` call asks the operator first
under claude-code, and codex, pinned to the `never` approval policy, does not ask ([typesafe](typesafe.rule.md)).

## The `handback` capability — which side converges ownership

Files the agent writes are born `SANDBOX_USER`-owned, and the ownership handback returns them to the operator (see
[ownership-and-hooks](ownership-and-hooks.rule.md)). That handback needs a **driver**, and only the agent knows whether
it has one, so the manifest declares it:

- **`handback=hooks`** — the agent runs the hooks itself, per tool call and per turn (Claude Code's
  `PostToolUse`/`Stop`/`SessionStart`/`SessionEnd` entries in `settings.json`). `ai-tools-run` leaves the handback
  to the agent.
- **anything else** (`handback=none`, an unrecognized value, an absent key) — no driver, so `ai-tools-run` sweeps
  the project itself once the session exits: every `SANDBOX_USER`-owned path under the project directory (heavy trees
  skipped, `.git` walked — the `reclaim` selector in `skip-dirs.lib.sh`) is offered to `ai-tools-chown`
  through the handback socket. Convergence is per session rather than per turn; the end state is the same.

`ai_tools_providers__is_exit_sweep_required <declaration>` is the pure verdict, and it is an **allowlist**: only
the exact literal `hooks` switches the sweep off, so an agent that declares any other value gets the sweep — a redundant
walk is the recoverable error, an operator tree left sandbox-owned is not. An agent that has hooks and declares `none`
anyway gets both, the hooks as cadence and the sweep as the guarantee behind them; that is the declaration codex ships
([agent-codex](agent-codex.rule.md)).

The sweep only chooses which paths to **offer**; each one still passes `ai-tools-chown`'s registry, exclusion, secret,
and born-owner re-validation as root, so it cannot reach a path the hooks could not. It runs from an `EXIT` trap,
so an interrupted shim (Ctrl-C, `SIGTERM`) still converges; a `SIGKILL` leaves the tree to the next session's sweep
or `atr projects handback`.

## `entrypoint_fcontext` and `config_dir` — the agent declares its own paths

Two paths per agent must carry a type this policy defines, and both belong to the agent rather than to the base,
so the base SELinux module declares **neither** and the manifest carries both:

| manifest field | path | type | without it |
|---|---|---|---|
| `entrypoint_fcontext` | the launcher binary (a file-context regex; `[^/]+` spans the Node version directory) | `ai_tools_exec_t` | no domain transition — the session would run unconfined, so `ai-tools-run` refuses to launch |
| `entrypoint_link_fcontext` (optional) | a second name the package gives that binary's inode, a hard link | `ai_tools_exec_t` | a relabel of the whole host that walks by path can leave the inode on the second name's default type, and `ai-tools-run` then refuses to launch |
| `config_dir` | the agent's control-plane directory, one component under `/opt/ai-tools` | `ai_tools_home_t` | the confined session cannot write its own state (the home root is `usr_t`) |

`ai-tools-relabel-agent` registers each as a local `semanage fcontext` rule and relabels what it matches (see
[updater](updater.rule.md)). `entrypoint_link_fcontext` is read through `relabel.lib.sh` — by that helper,
`install-selinux.sh`'s apply and verify pass, `atr admin status` and the policy erase — and by the audit reader;
the launcher target is matched against `entrypoint_fcontext` alone, so no writer of the launcher chain links a launcher
at a name the second pattern alone covers. Why a second name takes a rule of its own, and the read that reports a name
the file-context database maps to another type, are [updater](updater.rule.md)'s. A second agent package therefore
brings both its binary and its state directory into this policy without touching the base.

`config_dir` is more than a label: the agent's package **owns that directory** and the files in it (`settings.json`,
the hooks), while the base pins its mode (`CP_AGENT_CONFIG_MODE`, setgid+sticky) and resolves the set of them
(`ai_tools_control_plane__list_agent_config_dirs` in `control-plane.lib.sh`) for the installer, the labelling,
the managed-asset seeding, and the permission test. The agent's pins file (`<name>.pins.env.sh`) pins the same directory
as its config variable (`CLAUDE_CONFIG_DIR`), so the manifest and the pins file must agree.

Two constraints keep that from being a label-anything primitive, and neither lives in the manifest:

- **The types are pinned in `relabel.lib.sh`** as `readonly` constants, and no manifest key names one: an agent declares
  *which path* is which, and the label a path gets is not an input it holds.
- **Each declaration must be containable**: an entrypoint pattern, either key's, to an anchored literal head
  under the Node versions root `relabel.lib.sh` pins (`AI_TOOLS_RELABEL__NODE_VERSIONS_ROOT`,
  `/opt/ai-tools/.nvm/versions/node`), with no `..` and none of the regex constructs (`|`, groups) that could make it
  match elsewhere; the config directory to one plain component under the sandbox home. The entrypoint predicate is
  `ai_tools_providers__is_entrypoint_fcontext_valid` in `providers.lib.sh`, taking the root it checks
  against as an argument, so the two writers of the launcher chain hold a pattern to the same containment before they
  write a link to what it covers (see [`launcher_target`](#launcher_target--where-the-versioned-launcher-points));
  `tests/unit/launcher-target.sh` drives its truth table, and `tests/unit/relabel.sh` pins the root the relabel passes
  it. The config-directory predicate is `ai_tools_control_plane__is_agent_config_dir_valid` in `control-plane.lib.sh`.

The rule's lifecycle follows the package: applied by the agent package's `%post` (and by `install.sh`,
`ai-tools-bootstrap`, the relabel watcher, and `atr admin system entrypoints relabel`), dropped by its `%preun` on final
erase via `ai-tools-relabel-agent --remove <agent>`.

## `launcher_target` — where the versioned launcher points

`npm install -g` links `<version-dir>/bin/<launcher>` at the package's own entry file. For a package whose entry file is
a shim — a JavaScript file that spawns the vendor's binary — that file is not the executable the session runs, and it is
not the file `entrypoint_fcontext` names, so a launch through it fails closed at the label preflight. The manifest
therefore declares `launcher_target`, the path of the executable relative to the version directory,
and `ai-tools-bootstrap` and `nvm-update` re-link the versioned launcher at it after every install (npm rewrites its
link on each one) and before the stable symlink is repointed, so the chain a launch resolves ends at the labelled file
and the entrypoint verifier hashes that same file (see [updater](updater.rule.md)). The write is
`ai_tools_providers__relink_launcher`: a relative symlink (`../<target>`, npm's own form) created under a temporary name
and renamed over the link, so the launcher path is never absent. What reserves that temporary name is the `ln -s`, not
the `mktemp -u` that composed it: `-u` prints a name without creating a file, while `ln -s` fails on a name that already
exists rather than following or truncating what is there, so a collision — with an earlier run's leftover,
or with a file placed in that directory — is the refusal `MSG-A3S3` reports and never a write to something else.
`tests/unit/launcher-target.sh` drives it.

`ai_tools_providers__relink_launcher` refuses each input the table lists, reports each under a code, and leaves npm's
link in place — a launch then fails closed at the preflight, the state a host with no such key is in:

| refused | why |
|---|---|
| a value that is absolute, carries `..`, or leaves the path charset `[A-Za-z0-9_./@+-]` (`ai_tools_providers__is_launcher_target_valid`, pure) | the join could name a file outside the version directory |
| a join that does not resolve, symlinks followed, to a regular executable file inside the version directory | the chain would leave the toolchain, or end on a file without the executable bit |
| an `entrypoint_fcontext` the relabel's containment refuses — an alternation, a group, a traversal, a literal head that is not the directory the resolved version directory sits in (`ai_tools_providers__is_entrypoint_fcontext_valid`, pure) | the relabel does not register a rule from such a pattern, so no file it covers takes `ai_tools_exec_t`; refusing here reports it at the write instead of at the label preflight |
| a resolved path the manifest's `entrypoint_fcontext` does not match, or a manifest declaring none | the file would carry no `ai_tools_exec_t`, and the relabel reconciliation would report the manifest `stale` |
| a launcher path that exists and is not a symlink | a hand-edited tree; a `mv -T` would replace a file npm did not write |
| a write that fails | the temporary link is removed and the launcher left as it was |

The key is data the sandbox account cannot write (the manifest is root-owned, [The sandbox cannot widen its own
surface](#the-sandbox-cannot-widen-its-own-surface)), and the write it asks for stays inside the one directory
that account already owns: the re-link chooses which file under the version directory the launcher names, never
what label a file gets or which paths may start a session — `ai-tools-run` still accepts the launcher only
at `<version-dir>/bin/<launcher>` and requires the resolved target to stay inside that version directory (see
[launch](launch.rule.md)).

## `entrypoint_fcontext` and `entrypoint_link_fcontext` are what the audit reader resolves a record to

The kernel records an exec of an agent entrypoint made from inside a session — the SELinux core module audits that one
access — and `ai-tools audit` resolves each record's exec'd file to an agent by matching it against each entrypoint
pattern every installed manifest declares (`entrypoint_fcontext`, `entrypoint_link_fcontext`), anchored, as the relabel
matches it ([launch](launch.rule.md), [cli](cli.rule.md)). The manifest decides how a record is **labelled**, never
whether one is reported: an `exe` no installed manifest claims is a finding naming the file, so a manifest the reader
cannot read yields more findings rather than fewer. Which records that reader folds into a count is its own business,
read from the record rather than declared per agent — a multi-call binary's dispatch of a tool it bundles is one
of them, and no manifest key enumerates those names.

## `release_manifest_url` / `release_key` / `release_fingerprint` — the agent declares its own provenance

An agent whose vendor publishes signed per-release checksums declares three optional fields,
and `entrypoint-verify.lib.sh` then proves the installed entrypoint is the binary that vendor published — independently
of how it was delivered (see [updater](updater.rule.md) for where the check runs and what gates on it):

| field | value |
|---|---|
| `release_manifest_url` | the vendor's per-release checksum manifest, with a single `{version}` slot |
| `release_key` | the OpenPGP key that signs it, a file the agent's own package ships |
| `release_fingerprint` | the fingerprint(s) that key must have — a **list**, in the [shared config grammar](#the-shared-config-grammar-conflibsh) |

Three properties keep this a declaration rather than a lever:

- **The key is shipped, never fetched.** A key pulled from the host that served the manifest proves only that whoever
  served one served the other — npm's own weakness, and the reason [updater](updater.rule.md) defers pinning
  the registry signing key. Both the manifest and the key are plain rpm-owned files (`0644 root:root`, **not**
  `%config`), so they change only when a signed package installs new ones; no host process rewrites them, and the pin
  ultimately rests on the package signature.
- **The fingerprint is declared apart from the keyring** and asserted against `gpgv`'s output, so a keyring swapped
  for another *valid* key is still refused. It is a list because a vendor key rotation would otherwise be an outage:
  the package ships old and new keys in one keyring and both fingerprints, then drops the old pair once upstream has.
- **A template with no `{version}` slot is refused**, not fetched as-is. One manifest for every version would read
  as "verified" while checking a release it never looked at.

An agent declaring none of them is unverified — the state every agent is in until its vendor publishes something
to check against.

**These fields identify the signer, not the release, so they do not track versions.** One key signs every Claude Code
release, and the entrypoint's own per-version checksum lives elsewhere — in the root-written pin
(`/var/opt/ai-tools/state/entrypoint-pin.d/<agent>`), refreshed automatically by the relabel watcher on every legitimate
update. The two halves have deliberately different lifecycles, which is what keeps a static trust anchor from needing
per-release maintenance:

| | changes when | written by | on a mismatch |
|---|---|---|---|
| the manifest fields | the vendor rotates its signing key | a signed rpm, never the host | *cannot verify*, with the `dnf update` as its remedy |
| the pin | every agent update | root, from the relabel watcher | *tamper* — the launch fails closed |

So an operator edits neither in the normal path. A key rotation is absorbed by shipping both keys and both fingerprints
for the overlap, and until that package lands the host reports unverified rather than compromised — the direction
that keeps a vendor's key ceremony from becoming an outage.

## The shared config grammar (`conf.lib.sh`)

Every `KEY=value` file in the project — `/etc/ai-tools/operator.conf` and every manifest — is read by one parser,
`conf.lib.sh`, which `operator.lib.sh`, `skip-dirs.lib.sh`, and `providers.lib.sh` all source. One grammar means a key
reads the same whichever component reads it:

```
KEY=value            quotes optional; whitespace around the key and `=` trimmed
KEY="a b"            one layer of matched quotes stripped
KEY=a, b  c          list items separate on commas AND whitespace, freely mixed
KEY=[a, b]           the bracketed form of the same list; [] is the empty list
KEY=[a=on, b=off]    a pair list, where a key takes one: each item a name and one of the key's values
KEY=value   # why    `#` at the start of a value or after whitespace ends it; inside
                     quotes it is literal, so a value containing one is written "a#b"
KEY=                 PRESENT with an empty value — distinct from an ABSENT key
```

A repeated key takes its last assignment; a line with no `=` is ignored. Files are **parsed, never sourced**,
so a malformed or tampered one yields a bad value, never executed code.

A list read **from a file** goes through `ai_tools_conf__split_list_value` (`ai_tools_conf__read_list` for a key it
reads itself), which accepts both forms. A bracketed list is invalid when it has one bracket without the other,
when quotes enclose it (the parser's `_ai_tools_conf__value_quoted` flag, since a stripped quote layer is otherwise
invisible), or when a quote or a further bracket sits inside it; an invalid list reads as the **empty** list and is
reported under `MSG-D5N5`. Empty is the less-access reading for every list that grants something — an empty `OPERATORS`
does not enrol any account, and an empty `AI_TOOLS_AGENTS` or `AI_TOOLS_INTEGRATIONS` does not enable any provider —
where reading it as absent would fall back to a baseline that enables more; for `AI_TOOLS_FILTERS` and the `SKIP_*`
lists it costs tokens or walk time and not access. A manifest value reaches its caller as a string, so a quoted bracket
list there is not detected, which is acceptable for package data. A **command-line argument** keeps the plain form alone
and is split by `ai_tools_conf__split`, which does not read brackets: the shell splits `[a, b]` into words
and an unquoted `[a,` is a glob, so `ai-tools-bootstrap --agents` refuses a bracket by name (`MSG-Y7B6`) rather than
reading it as part of an agent name.

**A pair list is opt-in per key.** `ai_tools_conf__read_pair_list` reads a key whose items each carry a value,
against the values the caller names; an item outside that grammar, or a name given again, is reported and left
out, and an invalid list reads as empty like every other. How a declaration combines with the caller's defaults is
the caller's to state — `AI_TOOLS_SELINUX_BOOLEANS` replaces its default, as every list in `operator.conf` does.
A pair's name is an identifier with a length cap (`ai_tools_conf__is_pair_name_valid`), so a caller may use it as a path
component. A name read from outside the project that becomes a path component is held
to `ai_tools_conf__is_portable_name_valid`, the POSIX portable filename set: every tool that lists, hashes, splits
or displays a name reads that set back unchanged, so one predicate replaces an escaping rule per tool. The asset
verifier reads every path of a set through it ([shipped-assets](shipped-assets.rule.md)). A key takes pairs
where an item has more than one meaningful value and an absent key means something other than an empty list:
`AI_TOOLS_SELINUX_BOOLEANS` absent means the default requirement. A membership list stays bare, since listing a provider
already enables it and `agent-codex=no` would be a second spelling of "not listed". A key's values have one spelling
each, the one the underlying tool takes.

**A provider list item carries its kind.** Each item of `AI_TOOLS_AGENTS`, `AI_TOOLS_INTEGRATIONS`
and `AI_TOOLS_FILTERS` is written `agent-<name>`, `integration-<name>` or `filter-<name>`, so one word names one thing
wherever an operator writes it — the dotnet integration and its filter set share a basename. The prefix lives
in `operator.conf` values alone: a manifest, a fragment, a rules file and a contributed command keep the bare name,
since the directory already states the kind. `ai_tools_conf__read_kind_list` is the reader: it takes a key from the one
table that ties a key to its prefix, requires every item to carry that prefix, and hands its caller the bare names,
so every resolver and every consumer past it is unchanged. An item without its key's prefix makes the list invalid,
the `MSG-D5N5` direction — empty, under its own code `MSG-X6F2`, which names the command that rewrites a bare name.
`ai_tools_conf__get_kind_item` is the writer's side (`--agents` accepts either spelling and writes the prefixed one),
and `ai_tools_conf__find_unmigrated_items` is the one detection predicate every report of an unmigrated list reads.

The **path-list** files share that grammar rather than defining their own. `ai_tools_conf__parse_path_entry` reads one
line of the project registry, `~/.config/ai-tools/project-registry` — the sign that opens it, an end-of-line comment,
and one quote layer for a path carrying a space or a literal `#` — and returns the kind apart from the path,
so an excluded path and a disabled project stay distinguishable after the quotes come off.
`ai_tools_conf__resolve_registry` decides which file an operator's config directory holds —
`~/.config/ai-tools/allowed-projects`, the file an earlier release wrote, under the grammar it was written in until it
is migrated, and `~/.config/ai-tools/project-registry` after — and `ai_tools_conf__validate_registry` reads the whole
file under that grammar before any reader exposes an entry, refusing the file at a line it does not recognise,
so a reader that skipped the line does not read the rest as the operator's intent. Every reader of that file —
the launch wrapper, the CLI, the owner resolver in `operator.lib.sh`, and each root helper that walks or labels
a project (`ai-tools-chown`, `-setgid`, `-setfacl`, `-unclaim`, `-lockdown`, `-relabel`) — takes it from here, which is
exactly why the rule lives in one place: a parser copied into each is a parser that drifts, and a line the wrapper
resolves but a helper does not is a project the agent can launch in whose files stay sandbox-owned, or an excluded path
the wrapper refuses that a walk grants. Each reader requires the library rather than falling back to a private parser;
the resolver's load is fail-closed by consequence, since without the parser no line denotes an entry and no path is
covered. The CLI, the relabel helper, and the launch wrapper's post-claim confirm additionally decide **membership**
through `ai_tools_conf__has_allowlist_entry` and `ai_tools_conf__has_allowlist_exclusion` (and
`ai_tools_conf__read_allowlist_matching_lines` for the raw lines), which parse each line with the same grammar
and compare realpath-normalized values, so a commented or quoted entry is never mistaken for unlisted. The gate-side
readers — the launch wrapper and each walking helper — take their two arrays from one loader and one matcher ([The
gate-side read of the project registry](#the-gate-side-read-of-the-project-registry)).

The same library owns the **editing** of that file — `ai_tools_conf__read_allowlist_state`
and `ai_tools_conf__allowlist_{add,remove,enable,disable}` — because all three of its writers (the CLI,
the `ai-tools-allowlist` root helper, and `install.sh`) must agree with its readers about what a line matches. A writer
with its own matcher is a project that stays reachable after a "removal". The state model those functions implement,
and the rules they enforce on every caller, are in [cli](cli.rule.md).

It owns the one **write of a `KEY=value` file** for the same reason. `ai_tools_conf__set_key <file> <KEY> <value>`
writes a scalar as `KEY="value"` and `ai_tools_conf__set_list <file> <KEY> <item>...` writes a list as `KEY=[a, b]`,
and both go through one line replacement: the key's last live `KEY=` line — the assignment a reader takes —
or, where there is none, the template's commented `#KEY=` default, the same match `ai_tools_conf__read_keys` counts, is
replaced in place under its comment block, and the line is appended when no mention exists — the writer names
which of the three it did in `AI_TOOLS_CONF__WRITE_PLACEMENT`, which is how `assets enable` tells a file written
before the key and names the merge that carries the line under its header — and the file is written beside itself
and renamed so a reader sees the old file or the new one. A missing file is created at `0644`. Each writer refuses a key
outside the identifier charset, and each refuses what would read back as a different setting: `set_key` a value carrying
a newline or a double quote, `set_list` an empty item or one carrying whitespace, a comma, a bracket, a quote or a `#`.
Each verifies by reading the key back. `atr admin operators add|remove` write `OPERATORS` and `ai-tools-bootstrap`
writes `AI_TOOLS_AGENTS` through the list writer, and the bootstrap's launch switches go through the scalar one;
`tests/unit/conf.sh` drives both over a template-shaped fixture and asserts every other line byte-identical.

A **switch** — a key whose value is yes or no — is read through `ai_tools_conf__is_yes`, so every switch accepts
the same spellings: `yes`, `true`, `1` and `on` read as yes, and `no`, `false`, `0`, `off` and an empty value as no,
in any case and quoted or not. Any other value reads as no and is reported under `MSG-D2F9`, so a mistyped switch does
not change what a launch does without a line saying so.

`ai_tools_conf__read` returns present/absent separately from the value, which is what makes `KEY=` (an explicit "none")
distinguishable from an omitted key — the distinction [Enablement is fail-closed](#enablement-is-fail-closed) turns on.
`ai_tools_conf__read_list` overwrites its target array **only** when the key is present, so an override key overrides
and an absent one leaves the caller's default standing (how the `SKIP_*` categories
in [ownership-and-hooks](ownership-and-hooks.rule.md) keep their built-in defaults).

**Splitting pins `IFS` locally.** The parser is sourced into scripts that set the strict-mode `IFS=$'\n\t'`
(`nvm-update.sh`, `ai-tools-launch`), where an inherited `IFS` would read `"a b"` as one item — for a provider allowlist
that reads as "no such provider", a wrong verdict that disables a configured agent with only a warning.
`tests/unit/conf.sh` drives the splitter under that IFS.

### The gate-side read of the project registry <a id="ref-section-d2n3"></a>

The launch wrapper and each root helper that walks a project take their allow array and their exclusion array
from `ai_tools_conf__load_allowlist`, which validates the whole file first and returns both arrays empty over a line
the grammar refuses (status 3, `MSG-B8U2` from the validator; the wrapper refuses the launch under `MSG-D9R4`),
and match a path through `ai_tools_conf__is_path_excluded`, whose status 1 alone reads as "not excluded" -- a match the
library cannot make returns the finder's status with `MSG-V9S2`, and every consumer refuses the path or the run on it --
so the gate that refuses a launch and the walk that hands
a path back cover one set of paths. In a format 1.0 file two signs on one directory refuse the read the same way:
the validator refuses two lines naming one written path (`sign-conflict`, under `MSG-B8U2`), and the loader, comparing
the resolved arrays, refuses two lines naming one directory through different spellings (status 3, `MSG-E3W3`). A legacy
`allowed-projects` keeps the reading it had before format 1.0: an exclusion wins over an allow line naming its path
and the other entries stand, and the migration refuses such a pair. The loader opens the file once and validates
and loads through that one descriptor, as the membership readers and the classifier do, so a file renamed over the name
between the validation and the entries is not read. A write into the same inode is what the pin does not close. The file
is the operator's, at `0600` in the operator's `0700` `~/.config/ai-tools`, the layout's boundary rows
([layout](layout.rule.md)), so that write is the operator's or root's, `tests/boundary/access.sh` probes the registry
unwritable by the sandbox account, and no writer of this project makes one. An allow entry is kept resolved.
An exclusion is kept as written and, for a glob-free absolute one, as its real path beside it, so the match is the union
of the two forms: the resolved form alone stops covering the written path once a component of it becomes a symlink,
and the written form alone misses an exclusion the operator spelled through one.

The resolution follows a symlink only where the sandbox account can neither remove, replace nor move it
(`_ai_tools_conf__resolve_exclusion_path`). A link in a tree that account co-writes therefore does not decide
what an exclusion covers, whoever made it: the loader refuses the whole read (`MSG-Y5N6`, naming the entry, the link,
the reason and the real path to write), both arrays come back empty, the wrapper refuses the launch (`MSG-Z3Q6`) and no
helper resolves an owner or acts on a path under that file, until the entry is rewritten as the real path. A directory
on the way the reading process has no search permission on refuses the read the same way. Root searches every directory,
so for an exclusion crossing a directory its operator cannot enter, root's report reads the file as standing
where that operator's gate refuses it: the report under-reports a refusal. Every outcome of the read keeps or adds
an exclusion, or withdraws every allow. What no spelling closes is a rename of the real directory itself inside a tree
the account co-writes; the owner-only seal is what keeps its contents from the account
([ref-definition-e3h3](secret-handling.rule.md#ref-definition-e3h3)). Why neither reading of such a link is safe is
the library's section comment ([NOTE-F9X8](../../src/usr/local/lib/ai-tools/conf.lib.sh)), `tests/unit/conf.sh` drives
each outcome of the read, and `tests/unit/launch-wrapper.sh` drives the gate through it. A report that says whether
a file would stand at the gate reads it through `ai_tools_conf__check_registry`, the same loader with the arrays
discarded. `status` and the CLI's registry gate run as the operator, as the launch does, so neither passes a file
the launch refuses; `atr admin status` and `system post-upgrade` run as root, and pass a file whose exclusion crosses
a directory its operator cannot search, since root searches the directory that refuses the operator's read.

### `operator.conf` across an upgrade

Two rpm directives govern a config file that a package ships and the host later edits, and the choice between them
decides what `dnf update` does on a running host:

| directive | file in place afterwards | parked copy | consequence |
|---|---|---|---|
| `%config` | the package's | the host's, as `.rpmsave` | the host's settings stop applying |
| `%config(noreplace)` | the host's | the package's, as `.rpmnew` | the new version's options stay dormant |

`operator.conf` takes `%config(noreplace)`, so an upgrade enables only what the host asked for. A host that set
`AI_TOOLS_FILTERS=` to turn filtering off still has it off afterwards; under `%config` that line would move to a file no
resolver reads and filtering would come back on. A dormant option is recoverable at any time, and a silently reverted
setting is not. The same holds for a key the shipped file writes set, `AI_TOOLS_SELINUX_BOOLEANS` among them: a release
that adds a gating pair to that list's default leaves an upgraded host requiring exactly what its own line states,
and the new pair reaches it as a line in the `.rpmnew`, which `system post-upgrade` shows and does not apply
([confinement](confinement.rule.md)). `settings.json` takes the directive for the same reason, which is why a newly
shipped hook is installed but stays uninvoked until its declaration is merged
([claude-settings](claude-settings.rule.md)).

The cost is that reconciling the `.rpmnew` is manual, so it is signposted: each package's `%post` prints the pointer
whenever one is present, and `atr admin system post-upgrade` — which reads the newest copy beside a file, the package's
`.rpmnew` or the `.shipped` a from-source install leaves ([claude-settings](claude-settings.rule.md) holds the rule) —
names the options the new version documents that the file does not mention, the keys the host sets for itself,
and whether the comment prose differs, and gives the `sudoedit` merge that opens the two side by side, the package copy
on the right with every value the file sets carried in: `<copy>-merge`, written `0600` root beside the `.rpmnew`
or `.shipped` copy and removed by a run that does not find a merge pending for it, so the comparison shows
what the version changed rather than every value the host sets, `OPERATORS` among them. A copy that differs only
in those values is offered for removal without a merge. It prints neither file: a kept `KEY=value` file may hold
a credential. It leaves this file's prose and options as written and the copy in place as the baseline the operator
edits from, and prints the command that removes the copy only when every option is mentioned and the prose is the same,
since otherwise the copy still holds something the file lacks. A copy dated before the installation is named
as an earlier version's template. The same treatment reaches a kept `*.conf` another package ships
under `/etc/ai-tools`, which the command finds by its directory rather than by name. An additive merge could append
an option block the file lacks, but it could never correct the prose of one already there,
so `ai-tools-operator.conf(5)` is the single current statement of what an option means and the file points at the man
page rather than restating it.

**It makes two rewrites, and both are spelling.** The first is the kind prefix. A provider list an earlier release wrote
with bare names is invalid under [the kind prefix](#the-shared-config-grammar-conflibsh), so every session start refuses
until it changes; and the change is spelling, not a setting. `ai_tools_providers__migrate_kinds` (`providers.lib.sh`)
makes it on every run, with or without an `.rpmnew` and unattended too, through `ai_tools_conf__set_list` after one
dated `.bak`: a key is rewritten only when every item maps onto a name this host installs (`core` in `AI_TOOLS_FILTERS`
onto `filter-base`), so a rewritten line always reads back whole, and a key holding any other name stays as written
and is named, since only the operator knows what it meant. A rewritten `AI_TOOLS_AGENTS` is followed by the entrypoint
reconciliation `system entrypoints relabel` runs (answering from an unchanged pin, as the unattended callers do): no
relabel covered those agents while the line enabled none, so an install in that window leaves an entrypoint hardlinked
to its platform package on that package's type. `system bootstrap` runs the same function ahead of its agent choice.
`%post` and `install.sh` do not edit the file: each reads `ai_tools_conf__find_unmigrated_items` and names this command,
`%post` among the steps a host still needs and `install.sh` first in its closing steps.

The second is each enrolled operator's registry. A `~/.config/ai-tools/allowed-projects` an earlier release wrote stays
every reader's registry, under the grammar it was written in, and every `projects` verb but the listing refuses over it
([cli](cli.rule.md)). `_pu_registry_migrate` writes `~/.config/ai-tools/project-registry` from it on every run,
unattended too, through `ai_tools_conf__migrate_registry`: every entry in the canonical form the CLI writes,
at the source's owner and mode, verified as a valid current file reading the same entries, and then the source renamed
to its dated `.bak`, so a run that stops part-way leaves the source as the registry. Each entry keeps its kind and its
written path, so the migration does not change what a session reaches; what it drops and names is the library's section
comment ([NOTE-Q2D8](../../src/usr/local/lib/ai-tools/conf.lib.sh)). A source the operator does not own at mode `0600`,
one the legacy grammar refuses, and one format 1.0 cannot carry — a path on an allow line and a `!` line, an entry
carrying both quote characters — is named (`registry-invalid`) and left as written; a source whose exclusion crosses
a link the gate refuses migrates and is named too. `--check` writes `registry-unmigrated` per legacy file. Enrolment
does not seed the new file beside a legacy one (`MSG-A2P2`), and the base `%post` and `install.sh` name this command
while one remains.

The same command answers unattended. It exits 4 while anything it reports needs the operator, 1 when a merge it was
asked to make did not happen, and 0 otherwise, and `--check` writes the findings as the record stream
`ai-tools-records(5)` states ([records](records.rule.md)): a header row, then one row per finding carrying its message
code, its severity, the file or directory it is about, the item inside it the collector's own granularity gives (a
hook's event and command, a permission list and rule, a key), and its detail, with no output on a host with no finding,
since `cron` mails whatever a job prints. It reads every predicate the report reads and writes nothing, so a merge
the interactive run would offer is reported as pending. Its exit is the stream's: 4 with a finding that needs attention,
5 when a check could not run or a collector exited non-zero — each an `error` row naming the check — and 0 with neither.
The findings that need no action — an identical copy, a kept `.bak`, `.shipped` or `.retired`, an outdated or overridden
skill — are written under `--all` alone, at severity `info`, and do not change the exit status. Each finding is one
situation and carries one code, tied to it with its severity in `_pu_write_finding`; `ai-tools-admin(8)` lists them.
The check reaches past the `.rpmnew` files to what provisioning places on an upgrade: a shipped skill, subagent
or orientation text not seeded, or an enabled agent without its link to one, needs attention, because a session is not
offered that asset.

### A config file's header is a pointer

Every config file an operator holds keeps its reference in a section 5 page, for one of two reasons. The shipped
templates, `operator.conf` and `custom-claude-endpoint.conf`, are `%config(noreplace)`, so a prose change to one reaches
an upgraded host only as an `.rpmnew` the operator reconciles by hand. The per-operator files,
`~/.config/ai-tools/project-registry` and `secret-patterns`, are seeded once, by `atr admin operators add` (the two
`*_seed` functions in `conf.lib.sh`), and no upgrade rewrites a header: the header an operator's file carries is the one
that shipped on the day that account was enrolled, for as long as the account exists. The registry takes none: its
grammar has no comment line but the format marker and every CLI write rewrites it whole, so its seed is the marker alone
and its page is its header. A header written into any of the other three therefore states what the file is, the one rule
a reader needs before writing a line, example lines or one block per option, and the page that holds the reference —
`ai-tools-operator.conf(5)`, `ai-tools-custom-claude-endpoint.conf(5)`, `ai-tools-secret-patterns(5)` — and the grammar,
the semantics and the worked examples live in the page, which the package replaces on every upgrade. An option's block
in a template is a brief description, then a `Values:` line and a `Default:` line of their own, then the option's line:
a `Values:` or `Default:` line states one value, so it is written on one line however long, which the checker's
`--config-header` mode does not measure and the comment filler does not join into the description it follows.
The option's line is either the shipped setting (`KEY=value`, for the keys the file ships set) or a commented example
(`#KEY=value`), and an example is a value an operator would write rather than the empty list, since a present `[]` is
an explicit none and equals the default of a list key only by coincidence. Either form is
what `ai_tools_conf__read_keys` counts as *mentioned*, which keeps `system post-upgrade` from announcing every option
as new.

A config header is read in a terminal, which does not reflow it, so it holds to 72 columns, ragged right, with no
comment line ending on an article, a conjunction, a preposition, or a wh-word — the words `msg.lib.sh` carries
to the next line when it wraps a runtime message, and the rule the checker's opt-in `--wrap` mode holds a source comment
to. The checker's `--config-header` mode reports both for a header; `tests/unit/man.sh` runs it over the shipped
headers, holds the registry's seed to the marker alone, and reads each page's own examples through the reader that file
is read with, so an example the manual shows is one the file accepts ([tests](tests.rule.md)). The one claim that stays
in a header whatever its page says is the fail direction a reader must know before writing a line —
for `secret-patterns`, that a pattern listed there **replaces** the built-in baseline
([secret-handling](secret-handling.rule.md)), which `tests/unit/secret-patterns.sh` asserts on the seeded text.

### Deferred: `operator.conf.d/`

A drop-in directory read after `operator.conf` would end the reconciliation question outright: the package would own
the defaults and the documentation, the host only its own fragments, and the two would never share a file.

The options `operator.conf` holds do not earn it. A `.d` directory is not one convention but several — `sysctl.d` takes
the last assignment, `sshd_config.d` the first — so its semantics cannot be inferred from having seen another, and it
becomes one more thing to learn before an upgrade is predictable. That price is worth paying against a file large enough
to make hand-merging error-prone, and not before.

## Enablement is fail-closed

`operator.conf` `AI_TOOLS_AGENTS` / `AI_TOOLS_INTEGRATIONS` (provider names, in the [shared config
grammar](#the-shared-config-grammar-conflibsh)) gates each kind:

- **key present** → enabled = exactly the listed names (an allowlist; an empty value = none). `default_enable` is
  ignored, so an operator's explicit list always wins.
- **key absent** → enabled = installed providers with `default_enable=yes` (the baseline). Both keys ship commented
  in the template, so a fresh or upgraded host (whose `%config(noreplace)` file may predate them) runs the baseline.
- **config untrusted** → treated as absent (the baseline; never "enable all"); **a list the grammar refuses** →
  the empty set.
- **config present, trusted, and unreadable to the reader** → its own gate state, `unreadable`: the trust predicate
  reads the file with `stat` alone, so a `0600 root:root` file passes it while the sandbox account's read of the content
  fails. The enabled set is the baseline, as for an untrusted file, and the state is reported under `MSG-V2R5`
  with the account, the mode read and `atr admin system layout reconcile`. The set the file declares is unknown rather
  than absent, so the empty-set verdict is a `fault` and the residue readers do not read any package as residue
  ([updater](updater.rule.md)).
- **a listed name with no installed manifest** → reported and skipped, never guessed.

For an **integration**, `default_enable=yes` is the shipping package's claim that its provider leaves host surface
unchanged beyond the sandbox; a surface-widening one ships `default_enable=no` and is enabled only when an operator
names it (dotnet). This is the fail-closed default-when-unset rule.

**Every agent manifest ships `default_enable=no`**, so the agents' baseline is empty and which agents a host runs is
the operator's declaration, written once: `ai-tools-bootstrap` asks which **one** installed agent to enable
when `AI_TOOLS_AGENTS` is absent and writes the line through `ai_tools_conf__set_list` before its first network step,
or takes the names from `--agents` after checking each against `ai_tools_providers__list_installed_agents` (see
[updater](updater.rule.md)). The pure verdict and the grammar are unchanged; what changed is the shipped data.
An untrusted `operator.conf` therefore does not enable any agent — one step tighter than a baseline that carried one —
and a key naming more than one agent is answered with a notice, since every agent named runs as the one sandbox account
([ref-section-x6a9](../../CLAUDE.md#ref-section-x6a9)). `tests/unit/providers.sh` holds every shipped agent manifest
to `default_enable=no` and the shipped set under an absent key to the empty set with verdict `none`.

**The toolchain holds exactly the enabled agents' packages.** A package of an agent whose manifest is installed
and whose name the enabled set does not carry is *residue*: every path that writes the toolchain removes it, and both
launch tiers refuse every agent's launch while one is present. The readers, the writer and the callers are
`toolchain.lib.sh`'s ([updater](updater.rule.md)); what this rule contributes is the set they iterate,
`ai_tools_providers__list_installed_agents` minus `ai_tools_providers__list_enabled_agents`, so a manifest the trust
predicate refuses is skipped by both readers as it is by the enabled-set reader, and its launcher is refused on its own.

## The sandbox cannot widen its own surface

The inputs this rule states decide which agents get installed and what environment a session is handed, and the code
that reads them runs **as `SANDBOX_USER`** (`ai-tools-run`, `nvm-update`). So each input is honored only while
`ai_tools_conf__is_trusted` holds for it — it exists, is not a symlink, is owned by root, and is writable by neither
group nor other — and so is the **directory** holding it, since a group-writable directory lets a non-root writer unlink
a root-owned file and put its own in that name. Each refusal moves to *less* access and is reported, never silently:
an agent refusal reaches the operator's terminal through the launch wrapper's own read and the journal for the trail,
and an integration refusal the shim reads is reported in the journal:

| untrusted input | verdict |
|---|---|
| `operator.conf` | ignored → the baseline (which only enables what a package marked `default_enable=yes`) |
| `operator.conf` trusted and unreadable to the reader | the baseline, reported; the declared set is unknown, so no package is residue |
| a manifest directory | that whole provider kind is refused |
| one manifest | that one provider is skipped |
| `session-env.d` or a fragment | that fragment is not sourced |
| `launch.d` or a declared launch hook | the launch is refused |
| `admin-commands.d` | no contributed command dispatches at all |
| one command fragment | that one domain does not dispatch |
| `/usr/local/lib/ai-tools` itself | the launch is refused (`ai-tools-run`'s bootstrap check) |

A refusal reports the owner uid and the mode the predicate read, against what it requires
(`ai_tools_conf__read_untrusted_reason`). What that uid means under the reader's uid map, and where every reader runs,
is [The uid a trust predicate reads is the reader's uid
map's](#the-uid-a-trust-predicate-reads-is-the-readers-uid-maps).

Trust bootstraps on the lib directory, which `ai-tools-run` checks inline before sourcing anything from it —
the predicate that checks everything else lives inside it. `0751 root:SANDBOX_GROUP` on that directory is therefore
load-bearing, not housekeeping, and `tests/integration/perms.sh` asserts it along with the provider directories.

The last two rows carry the predicate one step further out than the rest of this table: what they gate is not
what a confined session receives but what **root executes**, since `ai-tools-admin` execs a fragment as root. The reader
there is root, so the check does not protect a confined reader: the file it would run sits in a directory the sandbox
account can reach, and a planted or replaced fragment would be a root command of the agent's choosing.

The `launch.d` row is the one refusal that stops a launch rather than dropping an addition: a declared hook carries
an input the operator configured, so launching without it would run a session they did not set up. Its reader is
the operator's own process, so what the check keeps out is sandbox-planted code running with the operator's identity.

This is enforced from both ends, and both halves are required: `tests/unit/providers.sh`, `tests/unit/admin-commands.sh`
and `tests/unit/launch-wrapper.sh` drive each untrusted state through the resolver and the dispatch and assert each
fails closed (catching a host someone has already broken), while `tests/boundary/providers.sh` probes the deployed
surface **as the agent** and asserts none of it is agent-writable (catching the agent trying to break it).

### The uid a trust predicate reads is the reader's uid map's <a id="ref-section-x4z9"></a>

`ai_tools_conf__is_trusted` requires owner 0, as seen through the calling process's uid map:

- The identity map (initial namespace) returns the on-disk owner.
- Any other map translates. A uid the map does not carry becomes the overflow uid `65534`, so a root-owned file is
  refused wherever the map does not carry host root.

On the refusal path `ai_tools_conf__read_untrusted_reason` reads `/proc/self/uid_map` (via
`ai_tools_conf__is_uid_map_identity`) and names the translation. Investigation therefore starts at the map, not
at the file's mode or SELinux label. A `--user` unit that also carries a mount-namespace option reaches this state
through `PrivateUsers=` ([updater](updater.rule.md)).

**The opposite direction never appears in the owner field.** An unprivileged user namespace maps its creator to 0 inside
the namespace, so files it owns appear root-owned and the predicate accepts them. The predicate itself does not read
the map; the on-disk owner is trustworthy only when the reader's map was established by root. That guarantee is kept
per reader:

- **Session** (hooks and filter): the unit's `RestrictNamespaces=yes` ([confinement](confinement.rule.md), ESC-001).
- **Updater**: `nvm-update.service`'s `RestrictNamespaces=yes` ([updater](updater.rule.md)), so a package install script
  cannot create its own namespace.
- **`ai-tools-run`** (before the unit exists): started by `sudo` in the operator's namespace; refuses a launch
  from an unprivileged namespace at both the library-directory gate and the uid-0 guard ([launch](launch.rule.md)).
- **Root readers**: system units and `sudo`, already in the initial namespace.

`tests/unit/conf.sh` exercises both the refusal path and the acceptance path (the latter as the project user inside
`unshare -Ur`); `tests/integration/systemd.sh` asserts the updater directive; `tests/integration/ai-tools-run.sh` drives
the shim from inside such a namespace.

## Resolution

`providers.lib.sh` splits a pure verdict from the I/O, mirroring `confinement.lib.sh`:

- `ai_tools_providers__is_enabled <name> <default_enable> <allowlist_active> <allowlist>` — the pure enablement
  decision, no I/O, unit-tested over the truth table (`tests/unit/providers.sh`).
- `ai_tools_providers__is_exit_sweep_required <handback-declaration>` — the pure handback-driver decision (the [handback
  capability](#the-handback-capability--which-side-converges-ownership)), likewise no I/O and unit-tested.
- `ai_tools_providers__list_enabled_agents` — prints `name<TAB>npm_package<TAB>launcher` per enabled installed agent.
- `ai_tools_providers__list_installed_agents` — the same line per **installed** agent, enabled or not: every trusted
  manifest naming an `npm_package`, under the same trust rules. The set the toolchain provisioning offers an operator
  to choose from, and checks an `--agents` name against, before the enabling key exists.
- `ai_tools_providers__list_enabled_integrations` — prints one enabled installed integration name per line.
- `ai_tools_providers__list_integrations_declaring <key>` — prints `name<TAB>value` for every **installed** integration
  whose trusted manifest carries `<key>`, enabled or not, under the same trust rules. For a field that describes
  a toolchain present on the host rather than what a session receives. Two libraries read keys this way:
  `relabel.lib.sh` for the build-output directory names, and `ancestor-config.lib.sh` for the project markers
  and the ancestor configuration filenames — each validating every item it takes to one plain component, since a name is
  joined to a path and a marker is expanded as a glob there.
- `ai_tools_providers__evaluate_empty_agents` — for a caller whose `ai_tools_providers__list_enabled_agents` printed
  an empty set, one `fault`/`none` line saying why, every refused path named with what the predicate read. The resolver
  reports a refusal on stderr only, so a caller reading its stdout sees an empty set for a tampered manifest directory
  and for a host with no agent package alike; `nvm-update` ends the first as a fault and logs the second (see
  [updater](updater.rule.md)). An allowlist naming agents none of which resolved is a fault too: the operator asked
  for agents the run does not maintain.
- `ai_tools_providers__read_agent_manifest_field <name> <key>` — one further field of a trusted manifest, for a caller
  that has already resolved which agent it has. The name is allowlisted to a plain identifier before it becomes a path,
  so it cannot address a file outside the manifest directory. Its status tells a key the manifest does not carry (1)
  from a manifest it cannot read as trusted data (2), for the one caller whose fail direction turns on the difference:
  the assets resolver reads the second as receivers it cannot know, where an absent key reads as a default. Every other
  caller reads either as no value.
- `ai_tools_providers__read_provider_manifest_field <name> <key>` — the same read across both manifest kinds,
  for a caller holding a provider name without knowing which kind carries it (`ai-tools-admin` reads `admin_summary`
  this way). The namespace is flat, so at most one kind holds the name; integrations are tried first.
- `ai_tools_providers__is_launcher_target_valid <value>` — the pure shape check on a declared `launcher_target`;
  `ai_tools_providers__is_entrypoint_fcontext_valid <pattern> <containment-root>` — the pure containment check
  on a declared `entrypoint_fcontext`, which `relabel.lib.sh` calls with the Node versions root it pins and the two
  writers of the launcher chain call with the directory the resolved version directory sits
  in; and `ai_tools_providers__relink_launcher <version-dir> <launcher> <target> <entrypoint-fcontext>` — the one write
  this library makes, the versioned launcher re-link (see
  [`launcher_target`](#launcher_target--where-the-versioned-launcher-points)). Each takes its inputs as arguments;
  the callers read the fields through `ai_tools_providers__read_agent_manifest_field`.
- `ai_tools_providers__list_agent_managed_files <name>` — one `<live>\t<reference>` pair per file a trusted manifest
  names in `managed_files`: the live path directly under `/etc/<name>/` and the reference the same name
  under `AI_TOOLS_MANAGED_REFERENCE_DIR/<name>/`, so the pair differs only in its root. Because the reference is
  composed rather than declared, the live path is held to the one directory that composition describes — an entry
  that is relative, nested, a traversal, or under another package's directory is refused on stderr, and so is a second
  entry repeating a name already paired, which would set two live paths against one reference copy. What root `cmp`s is
  then that agent's own configuration rather than a path of the manifest's choosing.
  `ai_tools_providers__evaluate_managed_file <live> <reference>` is the pure verdict beside it — `shipped`, `edited`,
  `missing`, or `unknown` wherever the comparison cannot be made (an unreadable reference, a symlink or a directory
  on either side), so a report never guesses "shipped" over a file it could not read, nor `edited` over a path that does
  not hold any content. `ai_tools_providers__find_managed_file_missing_keys <live> <reference>` names the dotted keys
  the reference sets and the live file does not, which `system post-upgrade` reports as `key-missing` with the merge
  command: a key a release adds to a kept file is not read until the operator carries it over, and the file itself is
  left as written. It reads the shape the shipped files take — table keys and top-level keys, not entries in an array
  of tables — and returns non-zero where either file cannot be read, which the report treats as a check that did not
  run. `ai_tools_providers__retire_managed_file <live> <reference>` is the write beside them, the step a from-source
  uninstall takes over each pair: a file still byte-identical to its reference is removed, and every other state —
  an edit, or a comparison that cannot be made — is moved aside as `<live>.<YYYYMMDD>-<N>.retired` and reported,
  so the only copy of what a host configured survives the uninstall that no longer ships it. That is `rpm -e`'s
  treatment of an edited `%config(noreplace)` file, and moving rather than leaving is what keeps a live managed file
  from naming hook scripts the same uninstall removed. `tests/unit/providers.sh` drives the verdict, the reader
  and the write.
- `ai_tools_providers__read_gate <conf-key>` — how a kind's enabled set is being decided (`allowlist` / `baseline` /
  `untrusted` / `unreadable`), read-only and side-effect free. The resolvers read it, and so does `atr providers` (see
  [cli](cli.rule.md)), so an operator asking what is enabled and a session being launched consult one implementation.

Data-only stdout (safe in `$(...)`); enabled-but-uninstalled names and every trust refusal go to stderr, and to journald
when `log.lib.sh` is loadable. `AI_TOOLS_{AGENTS,INTEGRATIONS}_DIR` and `AI_TOOLS_OPERATOR_CONF` are root-only test
hooks.

`conf.lib.sh` is a **required** dependency: without it `providers.lib.sh` can neither parse a manifest nor tell
a trusted input from a planted one, and guessing either is the fail-open this seam exists to prevent. It therefore
returns non-zero and does not define any resolver. `ai-tools-run` sources it bare under `set -e` and refuses the launch,
as the launch wrapper does (`MSG-C2M7`, `MSG-C2C9`); every other consumer loads it
as `source … && declare -F <resolver>` and falls back when that fails — Node-only for `ai-tools-bootstrap`, npm-only
for `nvm-update`.

## The `session-env.d` seam

A fragment `/usr/local/lib/ai-tools/session-env.d/<name>.env.sh` appends to two arrays the launcher owns —
`session_environment_options` (`--setenv=` entries) and `session_path_entries` (PATH tail) — which `ai-tools-run` emits
into the transient unit. Both provider kinds use it, and an agent ships a second file beside its fragment,
`<name>.pins.env.sh`, holding its **pins**. `ai-tools-run` sources each enabled **integration**'s fragment, then every
enabled **agent**'s pins in manifest order, then the launching agent's fragment last, so an agent's pins are
authoritative over an integration's and the launching agent's fragment over everything. See [launch](launch.rule.md)
for where that sits in the launch sequence.

This is where per-agent environment lives, rather than as manifest fields: an agent's pins are arbitrary `KEY=value`
shell, and a fragment is a mechanism the seam already has.

**A pin reaches every session of the account; a fragment reaches the launching agent's sessions alone.** Every enabled
agent's pins go into every session because an agent entrypoint started from inside another agent's session
([launch](launch.rule.md)) reads the environment its parent was launched with: with its pins there it finds its state
directory, its updater switch and its cache, and without them it resolves each under the root-owned home root.
The launching agent's fragment is where a credential or a route lives — the claude-code endpoint imports a bearer token
by name — and sourcing every agent's fragment would hand that token to the other agents' sessions, which the split
refuses by construction. So a pin is a `--setenv=NAME=value` whose value is a path under `/opt/ai-tools` or a switch
(`0`/`1`); it appends to `session_environment_options` alone, with no PATH tail and no name-only import;
and `tests/unit/session-env.sh` holds every shipped pins file to that allowlist. An agent whose every variable is a pin
does not ship a fragment (codex), and the shim's existence check makes the absent file a no-op.

The seam is **best-effort**, not the fail-closed tier `msg.lib`/`confinement.lib` hold: a missing or untrusted lib,
directory, or fragment leaves the integration env empty and the confined launch unaffected, because the integration env
is additive, not load-bearing — "fail closed" here means *no integration*. Everything it sources is gated by the trust
rules in [The sandbox cannot widen its own surface](#the-sandbox-cannot-widen-its-own-surface); a fragment self-gates
on its host tool, so it is inert on a host without the toolchain even when enabled.

A fragment runs in `ai-tools-run`'s own scope, so it appends to the two arrays and stops there: it must not exec,
prompt, read stdin (the loop feeding it is on a process substitution), or depend on the caller's environment, and it
unsets its own temporaries. The **agent** fragment (`source_session_env_fragment "${agent_name}"`) is sourced
by a direct call in `ai-tools-run`'s main shell rather than in that loop, which is what lets the two sanctioned
exceptions reach the launch: an `export` it makes persists into the `systemd-run` invocation, and an `exit` it takes
refuses the launch (it runs before the unit is created and before the session-end sweep trap, so the refusal is clean).
A pins file takes neither exception: it is sourced for every enabled agent into every session, so an `export` there
would reach sessions of every agent and an `exit` there would refuse every agent's launch for one agent's file.

### A fragment may resolve operator configuration of its own

A fragment is where an agent turns operator configuration into session environment, and the `claude-code` one does
exactly that for a custom API endpoint (`claude-endpoint.lib.sh`). Two properties of that pattern belong to the seam
rather than to any one provider:

- **A credential is read sandbox-side and imported by name.** A token the *operator* cannot read (a `640 root:ai-tools`
  file, pointed at from `operator.conf`) is resolved in the fragment, which runs as the sandbox account, and forwarded
  as a name-only `--setenv=NAME` — the same value-off-the-command-line discipline `ai-tools-run` uses for the forwarded
  environment, and the reason `export` is a sanctioned fragment exception.
- **A configured-but-invalid option `exit`s the launch.** The fragment is sourced before the unit is created
  and before the session-end sweep trap, so an `exit` there is a clean fail-closed with no session started — the second
  sanctioned exception.

The endpoint's own keys, validation, precedence, and the boundary it does *not* claim are
in [agent-claude-code](agent-claude-code.rule.md).

## The `launch.d` seam

An agent that needs launch-time arguments of its own declares `launch_hook=yes` and ships
`/usr/local/lib/ai-tools/launch.d/<name>.sh`, which defines `ai_tools_launch_hook__append_args <array> <arg>...`: it
appends to the named array, which the launch wrapper places ahead of the operator's arguments, or refuses
through `ai_tools_launch_wrapper__die`. The key is the declaration, and the file is read only when the manifest makes
it; a file present for an agent that does not declare it is not sourced. Where the hook runs in the launch,
and the codes its loader refuses with, are [launch](launch.rule.md)'s.

A hook runs in the operator's process, before the drop to `SANDBOX_USER`, so it appends to the array and stops there: it
does not `exec` or write files, it reads configuration only through `conf.lib.sh`, and a check it makes on a file
the operator cannot read is a `stat`. It is the one seam that is not best-effort: a declared hook that is missing,
untrusted or does not complete refuses the launch, the same tier as the input it carries. An agent that needs only
session environment ships a fragment instead, and one that needs neither, as codex does, does not ship a file in either
directory.

## The `admin-commands.d` seam

The same shape one privilege level up: a provider package contributes its own **domain of `ai-tools-admin`**,
so `ai-tools-base` dispatches administration for integrations it ships without. The spelling that surface takes —
bare-word domains, the verb after the noun, and which names base keeps — is in [cli-grammar](cli-grammar.rule.md);
the mechanism is here.

A domain is an executable at `/usr/local/lib/ai-tools/admin-commands.d/<name>`, `0750 root:root`, in a `0755 root:root`
directory base owns. The basename is the domain token, the same `<name>` the provider takes
in `agents.d`/`integrations.d` and in `operator.conf`, so a host has one name for a provider everywhere.
`ai_tools_help__read_admin_domains` (`help.lib.sh`) discovers the set, and `ai-tools-admin`'s dispatch, its help
and `atr`'s rendering of the admin help for an operator read that one list:

- **Dispatch is an `exec`, not a `source`.** The fragment runs as its own process with the remaining arguments, keeping
  its own `set -euo pipefail`, root guard and logging, and cannot collide with the dispatcher's function names. It is
  also what keeps a fragment runnable directly — the dotnet package's `%post` execs its own at that path rather than
  through the dispatcher.
- **The gate is integrity, not enablement.** `ai_tools_conf__is_trusted` must hold for the fragment
  and for the directory; a basename outside `[a-z][a-z0-9-]*` is skipped before it is joined to a path; and a fragment
  claiming a base name is refused rather than merged. Every refusal is reported and leaves the command surface smaller.
  **Installation** is what makes a command exist, since `AI_TOOLS_INTEGRATIONS` decides what a confined *session*
  receives and an administrator configuring a provider is a different question — what a command *reports* still names
  the enablement state.
- **One untrusted entry refuses the whole set.** Per-file skipping alone would run the entries that still pass and leave
  a root-executable file the sandbox account can rewrite sitting where root looks for commands, with no finding obliging
  anyone to act. Base's own commands are unaffected, so the host stays administrable, and the refusal names the remedy:
  a packaged command installs root-owned and unwritable by anyone else, so that state is either a command installed
  by hand or a change to the host — `rpm -qf` names the package to reinstall, and how the file came to be writable is
  worth knowing. Re-permissioning it in place is **not** the remedy: it would re-bless content whoever could write
  the file may already have rewritten.
- **The summary is manifest data.** The help prints each domain with the `admin_summary` from that provider's manifest,
  read through `ai_tools_providers__read_provider_manifest_field` (which applies the trust predicate and the same name
  allowlist as `ai_tools_providers__read_agent_manifest_field`). No fragment is executed to ask it what it is,
  so building the help reads manifests alone and does not run contributed code.
- **`system bootstrap --scope full` iterates the enabled set** and runs each enabled integration's own `bootstrap`
  through this seam, reporting an enabled integration that contributes none. That is the one place the two gates meet:
  installation decides the command exists, enablement decides it is run.

The 0750 fragment mode and the world-readable directory answer two different questions: the agent must not read or run
a root command, while the help — answered ahead of the root check, and by `atr` without `sudo` — must list the same
domains for any caller that the dispatch would accept.

### The interface a contributed command declares

Trust decides *who wrote* a fragment; the declaration decides whether the file is a command of this seam at all. It is
a **conformance contract, not a security boundary** — what stops a file the agent wrote is the trust predicate — and it
is read, never executed, so a report is built by reading alone, without forking or running the fragment. A conforming
fragment is a script (`#!`) carrying three declarations in its first 20 lines:

| declaration | what it states |
|---|---|
| `# ai-tools-admin-command: <domain>` | the domain it is installed as |
| `# ai-tools-admin-api-min-version: <major>.<minor>` | the least interface version it needs from `ai-tools-admin` |
| `# ai-tools-admin-verbs: <verb> ...` | the top-level verbs it answers (the shared list grammar) |

Each does work base would otherwise have to guess at:

- **`command`** makes a fragment self-identifying, so a root-owned executable that merely ends up in the directory —
  a stray tool, an editor's backup, one provider's command copied under another provider's name — does not claim to be
  a command and is not run as one.
- **`api-min-version`** is a **floor**, not a stamp of what the fragment was built against: a provider ships
  in a package that upgrades independently of base and does not re-declare it per release, so `1.0` means "any
  `ai-tools-admin` implementing 1.0 or later can run me" and stays true as this project moves. `ADMIN_COMMAND_API` is
  the single version base holds, and the comparison is the one Apache httpd makes against a module's Module Magic
  Number: the **major must match** (a different major is a different contract) and the **minor must be at least**
  the declared floor. Retirement therefore lives in the major digit rather than in a second constant. A minor revision
  only adds — base learning to *call* a new verb is additive, since a fragment that does not declare it is skipped —
  so a breaking change is the only thing that moves the major, and a provider adding a verb *to itself* moves neither
  digit.
- **`verbs`** is a capability list base **reads rather than probes**: `system bootstrap --scope full` asks whether
  a provider has a `bootstrap` before running anything, so an integration whose commands are something else is reported
  as having no provisioning to do rather than as having failed. It is not argument validation — what a verb accepts is
  the fragment's own dispatch to answer, and a base second-guessing it would drift out of agreement with it.

There is deliberately no date and no "written against" version: the package that installs the fragment carries both,
and a hand-maintained copy of either would drift from it.

Beyond the declaration, a contributed command holds the conventions every command on this binary does — it refuses
a non-root caller, answers `--help` ahead of that refusal, exits `0`/`1`/`2` on the same split `ai-tools-admin(8)`
documents, and keeps a `bootstrap` idempotent and answerable without a terminal, since full-scope provisioning runs it
unattended. Those are behaviour rather than text, so they are contracted here and asserted by the provider's own tests.

## The integration this project ships

`dotnet` (`ai-tools-integration-dotnet`) uses every seam this rule states — a manifest with `default_enable=no`,
a session-env fragment, a filter rule set, and a contributed `dotnet` domain — and what each of those does for .NET,
together with the SELinux groups the runtime needs under enforcing, is in [dotnet](dotnet.rule.md). `typesafe`
(`ai-tools-integration-typesafe`) uses the manifest and the fragment alone: the fragment hands a session two paths
and the command reads a credential from one of them at call time, which is the seam's credential pattern with the read
moved from the fragment into the command ([typesafe](typesafe.rule.md)).

## Boundaries

Two limits of this seam are deliberate, stated so neither reads as an oversight:

**The provider namespace is flat.** A name is unique host-wide, not per kind: an agent and an integration both called
`foo` are one token in two different gating keys and share one fragment, `session-env.d/foo.env.sh`. Every manifest
and fragment is root-owned, so a collision is a packaging mistake — a provider cannot capture another's fragment without
root — which makes it a correctness wart rather than a hole, and a naming convention (`ai-tools-agents-<name>` /
`ai-tools-integration-<name>`, so the clash is visible where it would be made) the lightest mechanism that answers it.
No enforcement code.

**An agent is an npm package on the sandbox's Node toolchain.** `npm_package` is in practice required (a manifest
lacking it does not provision an agent), `ai-tools-bootstrap`/`nvm-update` install it with `npm install -g`,
and `ai-tools-run` accepts an executable only under `/opt/ai-tools/.nvm/versions/node/<semver>/bin/`. That assumption
lives in exactly two places — **provisioning** (which command installs the agent, where its launcher lands, and —
through `launcher_target` — which file inside that version directory the launcher resolves to) and **exec validation**
(which paths may start a session) — and nowhere else in the seam.

### Fitting a second agent runtime

A non-npm agent is an open direction, not a closed one: the host-managed .NET toolchain already sits in this seam
as an integration, so a thin .NET agent is the near case. What it would add, and what it would leave alone:

- **A `runtime` field on the agent manifest** (`nodejs` when absent, so today's manifests are unchanged) selecting both
  halves of that assumption. `npm_package` becomes the `nodejs` runtime's provisioning key rather than a universal one.
- **An exec root and a launcher shape per runtime.** The current rule is `<nvm>/versions/node/ <semver>/bin/<launcher>`;
  the version directory pins the launcher to the toolchain version the updater installed. A dotnet global tool has no
  version directory, so its rule is its own exec root (`/opt/ai-tools/integrations/dotnet/tools/<launcher>`, root-owned
  and read-only to the agent — stricter than the nvm tree, which the sandbox account owns).

  A **host-packaged** runtime has neither property and must not be expressed as a root at all. Its binary lands
  in a shared system directory (`/usr/bin`), so allowing that directory as a prefix would let a manifest name any binary
  on the host — `/usr/bin/sudo` — as its entrypoint and have `relabel.lib.sh` grant it `ai_tools_exec_t`, the confined
  domain's exec entrypoint. The rule for such a runtime is therefore **exact-path**: one file, `/usr/bin/<launcher>`
  for that manifest's own claimed `launcher`, with no pattern language. So this is a containment rule **per runtime**,
  not one more entry in a list of roots, and the host-packaged rule is *stricter* than today's.

  What every rule must keep is the property the current one carries: an absolute, `..`-free path whose launcher
  an **enabled manifest claims**, decided only by input the agent cannot write — so a file the agent drops beside
  a launcher cannot start a session.
- **A provisioning branch** for that runtime (`dotnet tool install --tool-path` in place of `npm install -g`), invoked
  from the same enabled-agent loop `ai-tools-bootstrap` and `nvm-update` already run.
- **Its SELinux entrypoint file-context**, which the manifest already carries per agent, so a new entrypoint takes
  `ai_tools_exec_t` without touching the base policy.

Unchanged: enablement and its fail-closed trust rules, the `session-env.d` fragment (a .NET agent inherits the dotnet
integration's `DOTNET_ROOT`/NuGet-cache pins by enabling it), the `handback` capability (an agent with no hook system
declares `handback=none` and gets the shim's session-end sweep), its own `config_dir` (mode, label, and ownership
already follow the manifest), the confinement unit, and the single `%ai-ops` sudoers grant.

None of it is built. The fields are named here so the first non-npm agent adds a runtime to the seam rather than
reshaping it.
