---
paths:
  - "src/opt/ai-tools/agents/*/settings.json"
  - "src/etc/claude-code/managed-settings.json"
  - "src/usr/local/lib/ai-tools/settings-merge.lib.sh"
---

# Claude Code settings (`settings.json`)

`settings.json` is the agent session's Claude Code configuration. It declares the ownership hooks (covered
in [ownership-and-hooks](ownership-and-hooks.rule.md)), the token-saving filter hook on both `Bash` events (covered
in [filters](filters.rule.md)), the permission rules, an `env` block, the starting permission mode, the observability
defaults, and display and cost tuning (`modelSettings`, `prefersReducedMotion`, `spinnerTipsEnabled`, `tui`). This rule
covers the **permission rules** and how they couple to the SELinux policy, the **`env` block**, the **observability
defaults**, and the **starting permission mode**. The tuning keys, and the catalog of other Claude Code options
an operator MAY add and of those set elsewhere, are in [`docs/agents/claude-code.md`](../../docs/agents/claude-code.md).

Settings coupled to the sandbox's layout rather than to Claude Code policy live outside this file: the agent's session
pins set `CLAUDE_CONFIG_DIR`, `NODE_COMPILE_CACHE`, and `DISABLE_AUTOUPDATER=1` (see
[agent-claude-code](agent-claude-code.rule.md)), and `ai-tools-run` pins `HOME`, `SHELL`, and `PATH` (see
[launch](launch.rule.md)).

## Permission rules — three outcomes

The arrays sort a tool call into one of three observable outcomes: **runs without asking** (`allow`), **asks first**
(`ask`), or **refused** (`deny`). An unlisted call goes to the permission mode: `default` mode, the shipped one, prompts
for it, and auto mode has Claude Code's classifier run or block it (see [Unlisted](#unlisted)). None of this is
a capability boundary — whatever runs still executes as `SANDBOX_USER` confined by `ai_tools_t`, and a tool absent
from the host fails to resolve. The lists manage the **operator-visibility surface**: what is silent, what is mediated
by a prompt, and what the agent must raise with the operator in conversation. JSON does not carry comments,
so the per-entry rationale lives here.

### Runs without asking (`allow`)

An entry earns its place by being **frequent** and **inspection-only**: it discloses only what the harness's dedicated
read tools (Read/Grep/Glob) already access without any Bash prompt, or it processes data already in hand.

**Project VCS state** — the working set every session touches:

| Entry | Why |
|---|---|
| `git status`, `git status *` | Working-tree state — the agent's most frequent check. |
| `git diff`, `git diff --staged*`, `git diff --cached*` | Pending and staged changes. Only these forms; other `git diff` arguments still go to the permission mode. |
| `git branch`, `git branch *` | Branch listing and context. The starred form also covers create/delete — accepted: branches are project-tree state the agent already fully writes. |

**History and search**:

| Entry | Why |
|---|---|
| `git log`, `git log *`, `git show`, `git show *`, `git blame *` | Project history — what changed, when, in which commit. |
| `git grep *`, `git ls-files*` | Search and list tracked content, which the Grep and Glob tools already reach. |
| `git rev-parse *` | Resolve a ref, the repository root, or the current branch. |

**Lint**:

| Entry | Why |
|---|---|
| `shellcheck *`, `rpmlint *`, `yamllint *` | Lint project sources in-session instead of pushing the first lint to CI. Host-provided (EPEL packages all three on EL; `install.sh` suggests whichever the enabled repos offer, print-only — it never installs them or enables a repo). |

**Inspection**:

| Entry | Why |
|---|---|
| `ls`, `ls *`, `tree`, `tree *` | Listings with owner/mode — the ownership model's primary observable. |
| `stat *`, `getfacl *` | Per-path owner/mode/context and the collaborative-ownership ACL grants — diagnose handback and claim state ([ownership-and-hooks](ownership-and-hooks.rule.md)). |
| `file *` | Identify a file's type before reading it. |
| `jq *` | Filter/inspect JSON already in hand (tool output, configs). |

**Pipeline staples** — bound, filter, and compare the output of the other listed commands, or files the Read tool
already reaches:

| Entry | Why |
|---|---|
| `head *`, `tail *`, `wc *`, `sort`, `sort *`, `uniq`, `uniq *`, `grep *`, `nl *`, `column *` | Bound, filter, number, and align output. |
| `comm *`, `diff *` | Compare two files or two listings. |

**Tool names** — `Read`, `Grep`, `Glob`, and `Skill` are not Bash rules: each allows the harness tool of that name
for every argument. The three read tools then run without a prompt on a path outside the working directory as well,
where they otherwise ask; what they reach is still what DAC and `ai_tools_t` allow the session to read. `Skill` runs
a skill without a prompt; a skill's own tool calls pass these rules one by one. The list does not carry `Agent`: auto
mode drops an `Agent` allow entry when a session enters it.

### A rewritten command is what these rules match

The `PreToolUse` filter hook may narrow a Bash command before it runs ([filters](filters.rule.md)). It does not return
a permission decision, so the three outcomes are decided on the **rewritten** command. Two consequences bound
what a rule may do:

- A rule that only inserts arguments after the leading words leaves every entry here matching as written —
  `Bash(git log *)` covers `git log --format=… -- src/x.c`, so a narrowing rule does not need a new allow entry of its
  own.
- A rule that changes the leading command word is matched as that new command, and an entry broad enough to cover
  a general-purpose wrapper (`Bash(<wrapper> *)`) is broader than the inspection-only criterion this list holds to.
  Narrow per-command entries are the form that fits.

A `deny` entry overrides a rewrite in either shape, so no rule can turn a refused command into a permitted one.

### Unlisted

A command in neither list — mutations (`chmod`, `git push`, …) and one-off tools — goes to the permission mode.
In `default` mode, the shipped one ([`permissions.defaultMode`](#permissionsdefaultmode--manual-mode)), it prompts;
in auto mode Claude Code's classifier runs or blocks it without a prompt. Under either mode, the harness's own command
analysis auto-approves commands it classifies as safe reads, **past both the allow list and the prompt** (verified
empirically: `df` ran silently in a session whose local settings layers were empty, while `ls > file` in the same
session prompted — the same analysis reclassifies a redirect as a write). An unlisted safe-read therefore does **not**
reliably prompt in any mode; a read that must stay operator-visible needs a `deny` entry, which is why the host-survey
group is denied rather than merely unlisted.

### Asks every time (`ask`)

An `ask` entry is the prompt that holds where the default does not. Claude Code prompts for a matching command in every
permission mode, `auto` and `bypassPermissions` included; a matching `ask` wins over a matching `allow` in any settings
layer, so a project's own allow list cannot silence it; and it matches a command inside a pipeline. The list holds four
entries:

| Entry | Why |
|---|---|
| `Bash(node /usr/local/lib/ai-tools/typesafe/decide.mjs *)` | Each call sends listing lines off the host ([typesafe](typesafe.rule.md)), so the operator sees each one before it goes. The entry ships with base's file whether or not the integration is installed, since `settings.json` is one file; where the command is absent the entry does not match anything. |
| `Edit`, `NotebookEdit`, `Write` | Each change made through Claude Code's own file tools waits for the operator in every mode. `default` mode, the shipped one, prompts for an edit without them; in a session switched to auto mode or `acceptEdits`, where Claude Code does not ask for an edit by itself, they keep the operator confirming each edit while the mode approves commands. These entries are this file's choice, and an operator removes them for fewer prompts in those modes. They cover the file tools alone: a file a command writes (`sed -i`, a heredoc, `cp`) goes to the permission mode, which in auto mode is the classifier, so they make the agent's usual edit path visible and do not confirm every change. |

A kept `settings.json` does not gain these entries on upgrade: the merge carries hook declarations and leaves
the permission arrays as the host wrote them ([An upgrade keeps host tuning and still lands this version's
hooks](#an-upgrade-keeps-host-tuning-and-still-lands-this-versions-hooks)), so an upgraded host adds them by hand.
A host may drop the file-tool entries, and their absence is reported as any other shipped rule's is: while a `.rpmnew`
is waiting, `atr admin system post-upgrade` lists every rule the copy carries and the file does not, and `--check`
writes a `rule-missing` row for each; the comparison cannot tell a removed entry from one never added. The ask-gate
table leaves them out, since it lists the commands that send data off the host. `ai_tools_settings_merge__find_ask_gaps`
(`settings-merge.lib.sh`) names the entry a kept file lacks for an installed command, checked against a table there
rather than a shipped copy, since a host may hold none after an upgrade. Three paths print it as a warning and none
writes it: `install.sh` on a kept file, `atr admin system post-upgrade` whether or not a `.rpmnew` is waiting,
and the agent package's rpm trigger on the typesafe package, which fires when either is installed or upgraded while
the other is present, so the line shows in the `dnf` output. `tests/integration/hooks.sh` fails on the same gap. Codex's
counterpart is a requirements rule marked `prompt` ([agent-codex](agent-codex.rule.md)), which is not shipped.

### Refused (`deny`)

Three groups with distinct criteria.

**Irreversible VCS operations** — these **succeed**, and what they take has no undo: history rewritten, a published
branch overwritten for everyone else holding it, uncommitted or untracked work deleted from the tree.

| Entry | What it destroys |
|---|---|
| `git push --force*` | The remote's history for every other clone. The pattern also covers `--force-with-lease`, which narrows the race but still overwrites. |
| `git push -f *` | The short spelling of the same. |
| `git reset --hard*` | The working tree and index, including uncommitted changes. |
| `git clean -f*` | Untracked files, which no commit and no reflog can bring back. |

The criterion is **destruction with no undo**, so the refusal holds regardless of target: a scratch branch and `main`
are denied alike, because a deny rule matches a command string and cannot tell them apart. Merely unlisted, these would
go to the permission mode (they are mutations, not the auto-approved safe reads of the host-survey group): a prompt
in `default` mode, the classifier in auto mode. Neither is the right gate for them — each approves a command string,
while what the operator has to weigh is what is about to be lost. Denied, the agent raises the operation
in conversation, and the operator runs it where the consequence lands.

The group is deliberately narrow, and it is a gate rather than a boundary: the same destruction is still reachable
through a spelling the pattern does not match (`--force` placed after the refspec, `git push origin +branch`,
an `rm -rf` of the work tree), and matching those would take a matcher over intent rather than over text. What it buys
is that the **habitual** spellings — the ones an agent reaches for without deliberating — cannot be taken silently.

**Categorical dead-ends** — the core posture refuses these regardless of arguments or target, so a deny stops the agent
spending a tool call, and emitting an AVC, on an action the kernel refuses anyway:

- `sudo`, `su` — SUID is inoperative under the session's `PR_SET_NO_NEW_PRIVS` (see [confinement](confinement.rule.md)),
  so both fail by construction.
- `journalctl`, `systemctl` — the SELinux core module denies talking to the user/system manager and reading the journal.
- `ausearch`/`auditctl`/`aureport` — the core module denies the audit surface.
- `dnf`, `yum` — package management is the `pkgmgmt` optional group, disabled by default; with it off the core module
  refuses the package-manager stack.
- `mount *`, `umount` — mounting needs `CAP_SYS_ADMIN`, and `RestrictNamespaces=yes` closes the user-namespace route
  to it. (Bare `mount` succeeds — it lists the mount table — so it is denied with the host-survey group instead.)
- `setenforce`/`semodule`/`semanage` — root-only SELinux management; label repair flows through the root-side relabel
  path, never the agent.
- `gpg` — the core module does not grant gpg's own exec type, so the session can neither run nor `stat` it
  and `command -v` prints nothing. `gpgv` is an ordinary binary and runs, and it is the verifier a session uses.

`sudo` is the purest case: it is structurally inoperative under the session's `PR_SET_NO_NEW_PRIVS`, which drops
the SUID bit (see [confinement](confinement.rule.md)), so its deny entry corresponds to a capability no policy change
can restore — pure noise suppression. A command that fails only situationally does not belong in this group (see
Why not).

**Host-survey queries** — these **succeed** but disclose system state beyond the file-read baseline, and the harness's
safe-read auto-approval means an unlisted one runs silently (see [Unlisted](#unlisted)). `deny` is the one settings
layer that overrides that auto-approval, so the set ships denied. This is stronger mediation than a prompt, not weaker:
the agent that genuinely needs one must ask the operator in conversation, with its reasoning, instead of the operator
approving a bare command string. A settings layer that drops the deny entry returns that command to the silent
auto-approval.

| Entry | What it discloses |
|---|---|
| `id`, `id *`, `getent *` | Account and group enumeration — NSS can reach a directory service (sssd/LDAP), beyond local file reads. |
| `rpm`, `rpm *` | Installed-package inventory — a classic reconnaissance target (the write forms fail as non-root anyway). |
| `ps`, `ps *` | Host-wide process survey. |
| `df`, `df *`, `du`, `du *`, `mount` | Mount/storage topology and tree-size surveys. |
| `readlink *` | Runtime layout via `/proc` magic links; benign in-project symlink inspection is covered by the allowed `ls -l`. |
| `getenforce`, `matchpathcon *` | Security-posture probing — whether enforcement is on, which labels are expected. When diagnosing confinement *with* the operator, the operator runs them or relaxes the entry. |

This layer is a **tooling hint, not a boundary.** The enforced isolation is SELinux type enforcement plus DAC (see
[confinement](confinement.rule.md)); a `deny` entry only keeps the agent from attempting a denied action. Removing
an entry re-exposes the attempt to the SELinux floor — it does not by itself grant the capability.

`tests/integration/hooks.sh` pins all three deny groups at install time (the verify phase runs it): a missing
categorical or irreversible-VCS entry fails; host-survey relaxations are reported by name and pass, but a file with none
of them (a kept pre-upgrade `settings.json`) fails; an entry in both lists fails as drift. The irreversible-VCS entries
are pinned strictly rather than reported, because the paths that preserve a host's tuning — the keep-existing install
and `%config(noreplace)` on upgrade — are also the paths by which a `settings.json` predating them, or edited
in the permission arrays it invites tuning of, silently loses the gate.

## The tool-call record is declared under its own matcher

`post-tool-hook.sh` appears twice under `PostToolUse`: argument-less on `Write|Edit` (record then hand back)
and as `post-tool-hook.sh record` on `Bash` (record only). One widened `Write|Edit|Bash` matcher would express the same
intent in a single group and **would not reach an upgraded host**: `ai_tools_settings_merge__merge_hook_declarations`
keys on the *command string*, not on the matcher, so a kept `settings.json` already declaring that command counts
the group as present and the widened matcher is never merged in. The `Bash` records would then be emitted on a fresh
install and silently nowhere else — precisely the failure the merge exists to prevent. A distinct argument makes it
a distinct command string, so the merge carries it like any other newly shipped declaration. This is the same
dispatch-on-`$1` shape `session-hook.sh` and `filter-hook.sh` already use, and it is why the argument-less form must
stay argument-less: renaming it would leave the old declaration in place beside the new one and run the handback twice
per write.

## `env` — the privacy and output defaults

The top-level `env` block applies environment variables to every session. It ships two entries, each a string, since
Claude Code reads `env` as a map of names to string values:

```json
"env": {
  "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
  "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "131072"
}
```

`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` opts the session out of all non-essential outbound traffic in one variable:
it subsumes `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_FEEDBACK_COMMAND`,
and `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY`, so the four are redundant beside it and are not set individually.
The essential Anthropic API traffic the agent needs is unaffected, as is the WebFetch domain safety check (which has its
own `skipWebFetchPreflight` opt-out, left on).

`CLAUDE_CODE_MAX_OUTPUT_TOKENS=131072` sets the per-response output-token cap a session requests. It shapes response
length and cost, not authority — a capped and an uncapped session may do exactly the same things.

Both live here rather than in `ai-tools-run`'s allowlist because they are Claude Code product policy, not confinement
structure — Claude Code's own config surface, beside the permission and hook declarations. Layering and override are
under [Control-plane integrity](#control-plane-integrity).

## `showThinkingSummaries` and `verbose` — the observability defaults

```json
"showThinkingSummaries": true,
"verbose": true
```

Both put more of a session in front of the operator watching it: `showThinkingSummaries` re-shows the thinking blocks
Claude Code hides by default, and `verbose` shows Bash and command output in full rather than truncated. They cost
terminal space alone — the session's authority is identical either way — and what they buy is that the operator
confirming an action sees the reasoning that produced it and the output it produced, which is the difference
between approving a command string and approving what the command did.

They serve the operator whichever party approves an action, the operator at a prompt in `default` mode or the classifier
in auto mode: these decide *how much* of it the operator watching is shown. The catalog of the other UI and behavior
keys an operator MAY add is in [`docs/agents/claude-code.md`](../../docs/agents/claude-code.md).

## `permissions.defaultMode` — manual mode

```json
"permissions": {
  "defaultMode": "default",
```

A session starts in `default` mode, manual mode: a tool call the permission lists do not decide prompts the operator.
`Shift+Tab` moves a running session to another mode — `acceptEdits`, `plan`, or auto mode, where Claude Code's
classifier runs or blocks such a call without a prompt — and the next session starts in `default` mode again, since
the session cannot write this file. A `deny` entry refuses and an `ask` entry prompts in every mode, so both lists keep
the meaning this rule gives them. A mode changes who approves a call, not what the call may reach: whatever runs still
executes as `SANDBOX_USER` under `ai_tools_t`. In auto mode the classifier reads the session's `CLAUDE.md`,
which the orientation text supplies with the sandbox's boundaries; the file does not set `autoMode`, so the classifier's
built-in rules apply.

Claude Code ignores `"auto"` as `defaultMode` in a project or local layer, as it does `"bypassPermissions"`. A project
or local layer can therefore start a session in `acceptEdits`, `plan` or `dontAsk`, and only the user layer, this file,
can start one in auto mode. To make auto mode unavailable, an operator sets `disableAutoMode: "disable"` in managed
policy, where a project layer cannot undo it; the operator page lists it
with `permissions.disableBypassPermissionsMode`, which this file does not set either.

## Coupling to optional SELinux groups

The deny list is matched to the **core** policy alone. Enabling an optional SELinux group — one of the registry
in `selinux-groups.lib.sh`, through the front doors [confinement](confinement.rule.md) describes — widens
what `ai_tools_t` may do, but a `deny` entry here still blocks the matching command **before** SELinux is consulted.
A capability a group newly grants stays unreachable until its deny entry is relaxed in the same change.

For example, enabling the `systemd` group so the agent can drive its own services has no effect while `Bash(systemctl)`,
`Bash(systemctl *)`, `Bash(journalctl)`, and `Bash(journalctl *)` remain in `deny`: the tool refuses the command first.
An operator who enables a group relaxes the corresponding deny entries alongside it. The audit CLIs are outside every
optional group; granting them needs a new policy module, and the same relax-the-deny-entry step applies.

## Control-plane integrity

`settings.json` is root-owned (`root:SANDBOX_GROUP`, no group write) and lives under the setgid+sticky `.claude`
directory, so the agent cannot edit or replace **this file** from inside a session (see
[ownership-and-hooks](ownership-and-hooks.rule.md)). It is the user-level settings layer; Claude Code merges
a higher-precedence **project** layer (`.claude/settings.local.json`, then `.claude/settings.json`) over it,
and that layer lives in the agent-writable project tree. The layers compose differently per setting:

- The **deny rules** and **hook declarations** merge additively across every layer — a deny from any source wins
  over any allow, and project hooks add to rather than replace these — so a project layer cannot remove them. They hold
  for the whole session.
- The **`env` block**, the **observability defaults**, the tuning keys, and **`permissions.defaultMode`** are
  single-valued: a higher-precedence project layer overrides them per key — control-plane defaults, not locks. A project
  layer's `permissions.defaultMode` takes every mode but `auto` and `bypassPermissions`
  ([`permissions.defaultMode`](#permissionsdefaultmode--manual-mode)). None is a containment boundary (telemetry
  and an output cap are not one, the observability and tuning keys change what is displayed and what a session costs,
  and the permission mode decides who approves a call; the session's confinement is unchanged either way), so a lock is
  unneeded. The one unoverridable layer, managed policy (`/etc/claude-code/managed-settings.json`), is machine-wide — it
  applies to every Claude Code user on the host — so the package does not install it. The repository carries a reference
  copy, `src/etc/claude-code/managed-settings.json`, which an operator deploys by hand. A session reads it at start
  and is refused `watch` on `/etc/claude-code` (`etc_t`, which the core grants read and not `watch` on), so an edit
  applies from the next session start. The reference copy carries `autoCompactWindow`, which the user layer leaves
  at Claude Code's 400K default: Claude Code asks at session start whether to lower a window larger than that default
  set in a lower layer, and does not ask for one set in managed policy.

### An upgrade keeps host tuning and still lands this version's hooks

An install **keeps** an existing `settings.json` by default (`install.sh`'s `keep_existing` prompt; an unattended run
always keeps), because the file carries host tuning a reset would revert — a deny entry relaxed alongside an enabled
SELinux group, an added `env` key. The file is kept only at its layout row ([layout](layout.rule.md)), since a kept file
becomes the control plane and the sticky, sandbox-group-writable `.claude` lets the sandbox account place the name
before the file exists: `read_settings_keep_refusal` keeps a file whose row reader returns a label finding or none,
with one link, and any other is moved aside as a dated `.bak`, named under `MSG-Y3Z9`, and replaced by the shipped file
without the operator being asked. Kept files then have this version's **hook declarations** merged
in (`ai_tools_settings_merge__merge_hook_declarations`, in `settings-merge.lib.sh`): each shipped declaration the file
does not carry is added under its shipped matcher, every other key — the permission arrays it was kept
for, an operator's own hook — is left as written, and each addition is named in the install log. A shipped command
the file declares more than once under one event and matcher is reduced to its first declaration, since Claude Code runs
every declaration and a repeat runs that hook twice per call; that repairs the repeat an earlier merge left by appending
a shipped group whole over a file already declaring one of its commands, and each removal is named beside the additions.
A repeat of an operator's own hook is left as written.

The split follows that layering: hook declarations are control plane that merges additively and that no lower-precedence
layer may remove, while the permission rules are the host's to tune. The merge is what carries a newly shipped hook
onto an existing host: its body and data arrive with the package, and this is the step that makes the file declare it,
so the hook runs rather than sitting installed and uninvoked.

Each outcome is reported at the severity it earns, so neither is lost in an install's output: a merge reports at `ok`
and **names every declaration it added or removed**, which is what makes an edit to an operator-owned file reviewable.
A file already declaring everything shipped is not rewritten.

Two sidecar files serve two different recoveries, and neither substitutes for the other:

| file | written when | answers |
|---|---|---|
| `settings.json.<YYYYMMDD>-<N>.bak` | a merge is about to replace the file, and an install sets aside a file not at its row | "what did I have?" — the only copy that can restore host tuning if a merge produces valid JSON that is nonetheless wrong, the one failure a parse check cannot catch |
| `settings.json.<YYYYMMDD>-<N>.shipped` | a kept file differs from the shipped copy beyond its hooks (a rule it lacks, another setting), and when a merge could **not** run — absent `jq`, malformed JSON, a result that does not parse | "what was I supposed to get?" — the baseline to merge from by hand, and the copy `system post-upgrade` compares the file with on a host no rpm parks a `.rpmnew` on |

Each failure direction leaves the deployed file byte-identical and warns, naming which check refused. Both sidecars are
date-stamped and neither overwrites an earlier copy, and a no-op run writes neither. They differ in what a repeat run
produces, because they record different things: a `.bak` records that a run replaced the file, so every rewrite writes
one, while a `.shipped` records the baseline that was on offer, so a refusal resolves to the copy already beside
the file when its content matches and dates a new one only for a baseline the directory does not hold. A host re-running
the installer therefore holds one `.shipped` per **different** baseline it was offered. The suffix is deliberately not
`.rpmnew` — no rpm transaction produced it, and rpm's suffix would both claim a provenance it lacks and hand the file
to the tooling that sweeps rpm leftovers.

**A kept file's permission rules are compared on both routes, against one reference.** `install.sh` names, on the kept
file, the rules the shipped copy carries that the file does not and whether any other setting differs
(`ai_tools_settings_merge__find_permission_gaps`, `ai_tools_settings_merge__read_settings_rest`), and leaves the shipped
copy beside it as the dated `.shipped` baseline where it found a difference. `system post-upgrade` then compares
the file with **the newest copy beside it** of either kind, the package's `.rpmnew` or the installer's `.shipped`
(`ai_tools_conf__find_latest_copy`, by modification time, the package copy winning a tie), so a host whose install
routes alternated — an rpm upgrade over a from-source install, a from-source install over an rpm — is compared
with the baseline that reached it last, and each block names which route left the copy it read. That order is a reading
of the clock, so both runs ask `ai_tools_conf__find_paths_ahead_of_clock` first: a file or copy dated after now says
the clock is behind (a host with no battery-backed clock boots into an earlier time until it reaches a time source),
and the run then names the clock as the first thing to correct and does not compare a file — `--check` writes an `error`
row and exits 5 — while the installer names the gaps and does not leave a stamped copy, since one dated under such
a clock would sort before the copies it supersedes. The version gate keeps that order true: an older checkout
over a newer installation is refused unless `--allow-downgrade` states the decision, since a downgrade's baseline would
be the newest copy while the file still carries the newer version's hook declarations.

**On an RPM host the same merge runs on request.** `settings.json` is `%config(noreplace)`, so an upgrade keeps a file
the host edited and parks this version's copy as `settings.json.rpmnew`. A file the host never edited is replaced
outright and its hook declarations are current with no operator step.

No rpm directive resolves the split on its own, because rpm has no vocabulary for merging one subtree of a file: plain
`%config` would install the shipped file and move the host's aside to `.rpmsave`, reverting the permission rules
the file was kept for, while `%config(noreplace)` alone leaves a newly shipped hook declared nowhere. The merge
therefore runs on request — **`atr admin system post-upgrade`**, through the same `settings-merge.lib.sh` entry point —
and the agent package's `%post` prints that pointer whenever a `.rpmnew` is present. No scriptlet edits a config file.

The command runs the merge on a throwaway copy first, so the list it shows is the exact set of declarations the real
merge adds rather than a promise of one. It then confirms, writes the dated `.bak`, and names that backup. **The
reference copy stays on disk**: the merge covers the hook declarations alone, so what is left — the permission rules,
which are the host's — is the operator's own edit, made from that copy. What is left is compared as data, not as text:
the permission rule lists as sets (`ai_tools_settings_merge__find_permission_gaps`) and every other setting with its
keys sorted (`ai_tools_settings_merge__read_settings_rest`), so a list's order, a key's place in the object,
and how the merge grouped the hooks are not reported. A rule the copy carries and the file does not — a deny rule
a release added — is named for the operator to add and reported by `--check` as `rule-missing`; a rule only the file
carries is listed as the host's and not counted. The block closes with the `sudoedit` merge, the live file on the left,
or, when no difference is left, by naming the copy as the operator's to delete. A refusal on this path does not need
a `.shipped` sidecar — the reference copy is that baseline, and the throwaway copy is where the refused merge's own copy
lands and is discarded.

The merge and every hook this agent ships read JSON with `jq`, which the agent package requires
([ownership-and-hooks](ownership-and-hooks.rule.md)).

## Why not

- **Denying `chmod`/`chown` and other target-dependent refusals**: they succeed on agent-owned files (the routine case —
  making a generated script executable) and fail only on operator-owned ones; a deny rule matches the command string,
  not the target's owner, so it would break the valid majority to suppress an occasional EPERM — and that EPERM is
  informative (it names the file as the operator's; the agent asks instead of retrying). A deny here also leaves
  the surface unchanged: mode changes are reachable through `install -m`, `cp -p`, `setfacl`, `os.chmod`, …,
  and the abuse-shaped forms (`777`/`o+w`/`+s`) are already reverted by the handback's world-bit stripping while setuid
  on a sandbox-owned file does not grant a new privilege. The same reasoning keeps a "safe subset" like `chmod +x *`
  out of `allow`: the allow list stays inspection-only so its criterion stays crisp.
- **Filtering `allow` to the host's installed tools** (at install or after): an entry for an absent tool is inert —
  the command fails to resolve — and *removing* it makes the interaction worse (the operator gets prompted for a tool
  that then fails anyway). A filtered file also drifts from the package (`rpm -V` flags the root-of-trust file), goes
  stale the moment an admin installs a tool afterwards, and the keep-existing install prompt then preserves the stale
  filter across reinstalls. Host- or project-specific tuning layers **additively** via Claude Code's settings merge;
  the shipped baseline stays byte-identical on every host.
- **Leaving the host-survey reads unlisted (or allowing them) instead of denying**: no capability is at stake either way
  (DAC + `ai_tools_t` decide), but "unlisted" does not mean "prompted" — the harness's safe-read analysis auto-approves
  them silently (see [Unlisted](#unlisted)), and allowing them would make that silence official. Only a deny keeps
  reconnaissance-shaped queries operator-mediated, by forcing the agent to ask in conversation.

## Deferred

The deny list and optional-group enablement are kept in sync **by hand** — no code links enabling a group to relaxing
the matching deny entry, so a group enabled on its own has no effect at the tooling layer. A durable fix derives
the deny set from the loaded policy groups, or has the group-enable path adjust `settings.json`, so the two layers
cannot drift.
