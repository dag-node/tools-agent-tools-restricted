---
paths:
  - "src/usr/local/lib/ai-tools/session-env.d/dotnet.env.sh"
  - "src/usr/local/lib/ai-tools/filters.d/dotnet.rules"
  - "src/usr/local/lib/ai-tools/integrations.d/dotnet.conf"
  - "src/usr/local/lib/ai-tools/ancestor-config.lib.sh"
  - "src/usr/local/lib/ai-tools/admin-commands.d/**"
  - "selinux/policy/ai_tools_tmpmap.te"
  - "selinux/policy/ai_tools_memfdexec.te"
  - "selinux/policy/ai_tools_localipc.te"
  - "selinux/policy/ai_tools_buildexec.te"
  - "selinux/policy/ai_tools_dotnet.te"
  - "selinux/policy/ai_tools_dotnet.fc"
  - "src/usr/local/share/man/man5/ai-tools-providers.5"
  - "packaging/ai-tools.spec"
---

# Running .NET (CoreCLR) in the sandbox

The `dotnet` **integration** (`ai-tools-integration-dotnet`) hands a session the host .NET toolchain
through the provider seam — a manifest, a session-env fragment, a filter rule set, and a contributed `ai-tools-admin`
domain, whose contracts are [providers](providers.rule.md). This rule holds what each of those does for .NET,
and what the **SELinux** confinement additionally needs, because CoreCLR's runtime behaviour — memory-mapping a shared
mutex, executing JIT'd code, opening diagnostic IPC sockets, running a native host it built — reaches past the repo-only
base domain. None of that is required by the Claude Code agent itself, so all of it lives in **optional policy groups**,
off by default, loaded only where .NET is brought up. On a DAC-only host (no SELinux) the groups do not apply
and the integration alone is the whole mechanism.

## The integration

Integrates a **host-managed** .NET toolchain (RPM `dotnet`, at `/usr/bin/dotnet` + `/usr/lib64/dotnet`); the package
carries **no dotnet RPM dependency** and is inert without one. The `ai-tools-integration` umbrella pulls it as a dnf
**weak dependency** (`Recommends`), so it installs by default on every host yet stays fully optional — removable with no
effect on the rest of the stack. `default_enable=no` (it widens surface: a new runtime exec, NuGet egress, a writable
cache), so a session gets dotnet only when `integration-dotnet` is in `AI_TOOLS_INTEGRATIONS`.

- `session-env.d/dotnet.env.sh` self-gates on `/usr/bin/dotnet`, then sets the variables the fragment declares —
  the toolchain root, the NuGet cache and CLI home under its state root, the telemetry and banner opt-outs, the MSBuild
  node-reuse switch, and the first-run opt-out — and adds `integrations/dotnet/tools` to PATH. The set is the one
  current for **.NET 8 LTS and later**, `DOTNET_SKIP_FIRST_TIME_EXPERIENCE` among them: the SDK reads it, and with it
  set the first-run configurer does not run, so a session's first `dotnet` command does not write first-use sentinels
  or run the NuGet migration. `ASPNETCORE_ENVIRONMENT` and `DOTNET_ENVIRONMENT` ship **commented** rather than set,
  so a deployed host states the environment it wants explicitly; the commented line carries the spelling, so turning one
  on is an uncomment rather than a lookup, and it carries `Production`, so uncommenting one does not turn on developer
  exception pages or a development configuration on a host that only wanted the variable present.
  `DOTNET_CLI_HOME=…/integrations/dotnet/cli` is what keeps the shared-tools tree read-only: the SDK's own state
  (first-use sentinels, CLI logs) defaults to `$HOME/.dotnet`, so it is pinned at a writable sibling inside the same
  state root. Only the root-owned tools dir joins PATH; a tool the agent installs for itself under `DOTNET_CLI_HOME`
  stays reachable by full path but never lands on the session PATH, so the sandbox cannot put an executable of its
  choosing on it.
- The manifest (`ai-tools-providers(5)` is the operator's statement of every key) declares what the SELinux layer needs
  from this toolchain: `build_output_dirs`, the directories that hold its build output, which `relabel.lib.sh` maps
  to the build-output type; `selinux_layout_module`, the module that types them at creation; and `selinux_groups`,
  the policy groups a full workflow needs (see [The policy
  groups](#the-policy-groups-a-net-workflow-needs-and-the-layout-module-that-is-not-one)).
- `filters.d/dotnet.rules` quiets `build`, `publish`, `restore`, `run` and `test` with `-v q`; the rule,
  and why verbosity is a command rule rather than a fragment variable, are in [filters](filters.rule.md).
- `admin-commands.d/dotnet` is this package's contributed domain, so its administration is spelled
  `atr admin dotnet <verb>` ([cli-grammar](cli-grammar.rule.md) for the spelling). `dotnet bootstrap` brings that state
  root and the directories under it to their rows by running the layout reconcile ([layout](layout.rule.md)), then reads
  each of those directories through the layout's own reader, which decides whether the command goes on, and the rows
  in `layout.lib.sh` hold the modes: the NuGet cache and the SDK's CLI home are agent-**writable** (setgid), the shared
  tools are **read-only** to the agent (root-only writes). The command does not create a directory itself, since
  the NuGet cache is sandbox-group-writable and a by-path `install -d` follows a link planted there; the reconcile is
  the one writer under the state root. The rows apply while the package's sentinel files exist,
  so `ai-tools-admin system layout` reports their drift and a host without the package does not carry them. Its
  `bootstrap` loads the layout module and deletes the legacy local file-context rules, and does **not** add an effective
  SELinux permission of its own — the base's static rule on `integrations(/.*)?` already maps the whole tree
  to `ai_tools_home_t`, so the type grants `ai_tools_t` the access (write on the cache, exec on the tools) while the DAC
  modes are the enforced read/write boundary. The rows carry that label and the reconcile applies it to each directory;
  a file a session creates under them takes the type from its parent at creation. The command does not run a recursive
  `restorecon` over the tree, whose `nuget` rows the sandbox account writes; an interior a move left mislabelled is
  relabelled by an operator running `sudo restorecon -R /opt/ai-tools/integrations/dotnet` while no session runs.
  `dotnet tools install` relabels `tools` recursively after writing it, since that tree is root's alone. It also drops
  the local fcontext rules earlier versions added for the old home-root dotdirs. `dotnet tools install <pkg...>`
  installs shared global tools; `dotnet status` reports host SDKs/runtimes, and reads enablement
  through `ai_tools_providers__list_enabled_integrations` so it reports the same verdict `ai-tools-run` reaches. Its
  journald tag and log file are `ai-tools-dotnet`/`dotnet.log`, the identity an operator queries.
- Every step **fails loudly**. The command exits non-zero, with the cause logged through `log.lib.sh` to journald
  and `/var/log/ai-tools/dotnet.log` (see [logging](logging.rule.md)), when a state directory is not at its row
  after the reconcile — missing, a link or another type at its name, another owner, mode, ACL or label, or a row
  the reader could not read (`MSG-N6G6`) — or when `dotnet tools install` cannot relabel the tools it wrote on a host
  that supports labelling — a half-provisioned integration that looks installed surfaces later as an opaque denial
  inside a confined session. The genuine no-ops are recognized as such: `selinux_active` gates the SELinux steps
  on SELinux being enabled, `policycoreutils` present, and the `ai_tools` module loaded, and skips with a logged line
  otherwise. The RPM `%post` runs `dotnet bootstrap`, reports the remedy and exits non-zero on failure (rpm records
  a scriptlet failure against this package while the transaction completes — the right blast radius for a weakly-pulled
  optional integration); `%postun` unloads the layout module on final erase. `bootstrap` also loads the layout module
  the manifest declares, and `status` reports it and the declared groups' state.

The state root's label comes from the base's static rule on `integrations(/.*)?`; the CLR runs on the already-granted
`execmem` (shared with V8). Everything past that point is the optional groups, which a DAC-only host does not need.

## The policy groups a .NET workflow needs, and the layout module that is not one

The groups are named for the **capability** each grants, not for .NET, because each is a class of SELinux access another
toolchain needs too ([confinement](confinement.rule.md) covers the group machinery). They are disjoint — one never
implies another — so a session takes on only the surface its workload needs. What is .NET's about them is declared
in the integration's manifest (`ai-tools-providers(5)`): `selinux_groups` names the set, and the `providers` status
block and `atr admin dotnet status` read that key to name the ones not loaded, with the command that enables them. No
group is enabled automatically.

| group | grants | needed for |
|---|---|---|
| `tmpmap` | `ai_tools_tmp_t:file map` | NuGet **restore** and **build** — the runtime mmaps a shared-memory mutex under `/tmp/.dotnet/shm`. Also git/SQLite in `/tmp`. |
| `memfdexec` | `open read write getattr map execute` on `ai_tools_memfd_t`, the private type a tmpfs `type_transition` gives the memfds the session creates | **building/JIT-ing** an executable — CoreCLR maps generated code and the apphost from a memfd `PROT_EXEC`. `execmem` (base) covers anonymous exec; this covers a file-backed one, and only for a memfd this domain created itself. |
| `localipc` | unix sockets and FIFOs under `/tmp` and the home state, `connectto` on the domain's own stream sockets, TCP to an unreserved or ephemeral port (on any address: the grant is by port type), `getsid`, `/proc/sys/net` | **`dotnet test`** (diagnostic socket, test-host connect) and **multi-node MSBuild** (worker pipes); also a dev server and the browser driven against it, a language server |
| `buildexec` | execute on `ai_tools_project_build_t` (`file { map execute execute_no_trans execmod }`), the base's build-output type | **running** an apphost/testhost/R2R image the agent built |

**The layout module `ai_tools_dotnet` is not a group.** It carries the `bin`/`obj`/`artifacts` transitions
and the sandbox-clone rule that put .NET's output on the build-output type at creation ([The build-output
type](#the-build-output-type-and-what-scoping-to-it-does-and-does-not-do)), and it does not add any effective
permission, so it is not an operator's consent point: `ai-tools-admin dotnet bootstrap` loads it where the policy
package is installed, the policy package's `%post` loads the layout module of every installed integration that declares
one (`selinux_layout_module`), the integration's `%postun` unloads it on final erase,
and `install-selinux.sh install`/`rebuild` compile and load it from source. Without it, output is typed at the next
relabel instead of when it is created.

## Which groups a project needs

| workload | tmpmap | memfdexec | localipc | buildexec |
|---|---|---|---|---|
| class **library** build | ✓ | | | |
| **executable / host** build (console, ASP.NET Core, worker, single-file) | ✓ | ✓ | | |
| **run** an IL-only assembly through the host binary (`dotnet exec App.dll`) | | ✓ | | |
| **in-process** tests (MSTest on Microsoft.Testing.Platform) | ✓ | ✓ | ✓ | |
| **run** a native host / out-of-process testhost / R2R image (`dotnet run`, `./App`, `xunit.v3`) | ✓ | ✓ | ✓ | ✓ |
| multi-node MSBuild (drop the `-m:1` workaround) | ✓ | ✓ | ✓ | |

The short version: **`tmpmap` to restore/build, `+memfdexec` to build an executable, `+localipc` to test, `+buildexec`
to run what was built.** Enable all four for a full build-test-run .NET workflow; `atr admin selinux groups enable`
takes them in one command, all four being on the shipped set.

An IL-only assembly run through the host binary does not need execute on any project file: the process image is
`/usr/bin/dotnet`, the assembly is mapped for reading, and the JIT emits into the memfd mapping `memfdexec` covers,
so that row holds wherever in the tree the assembly sits. What `buildexec` is for is a process image or an executable
mapping that *is* a project file: the apphost ELF, a test host, a ReadyToRun image.

## Why the denials split the way they do

An enforcing bring-up of a build-test-run cycle produces a small, fixed denial set. It sorts into one benign group
and one sensitive one — the reasoning that shaped `localipc` and `buildexec`:

| denial (`ai_tools_t` →) | what it is | home |
|---|---|---|
| `tmp_t:sock_file create` | `/tmp/dotnet-diagnostic-*` port; MSBuild worker pipes | `localipc` |
| `tmp_t:fifo_file create` | `/tmp/clr-debug-pipe-*` | `localipc` |
| `ai_tools_home_t:sock_file create` | `.local/share/<guid>/.p` IPC socket | `localipc` |
| `self:unix_stream_socket connectto` | Microsoft.Testing.Platform runner → test-host connect | `localipc` |
| `self:process getsession` | `getsid(2)` from `csc`/`dotnet` | `localipc` |
| `kernel_read_network_state_symlinks` | `/proc/sys/net/*` at startup | `localipc` |
| `corenet_tcp_connect_generic_port` | xUnit/VSTest runner → out-of-process test host over loopback TCP (the grant itself is by port type, any address) | `localipc` |
| `ai_tools_project_build_t:file execute` (+`execmod`/`execute_no_trans`) | running a native host / R2R code built in the tree | `buildexec` |

The `/tmp` socket/FIFO **create** denials have a precise cause: the base `files_tmp_filetrans` transitions new `/tmp`
**files/dirs/symlinks** to the private `ai_tools_tmp_t` but **not sockets or FIFOs**, so those default to `tmp_t`,
which the domain cannot create — which is why multi-node MSBuild hangs on its worker **named pipes** (the `-m:1`
workaround avoids the pipes). A named-socket **connect** needs a second grant the base also lacks:
`create_stream_socket_perms` covers `connect` but **not `connectto`** (the peer permission to a listener),
so `dotnet test`'s Microsoft.Testing.Platform runner gets `EACCES` reaching its test host over the `.local/share` socket
even once the socket file exists. `localipc` grants the socket/FIFO transition and management **and**
`self:unix_stream_socket connectto`. Creating sockets and FIFOs in the sandbox's own tmp/home is the same class
as the file management the base already grants. The `connectto` is keyed on the domain, not on the listening process,
so it reaches any `ai_tools_t` socket whose file DAC lets the session open, another session's included — the shared
account boundary of [ref-section-x6a9](../../CLAUDE.md#ref-section-x6a9) — and the TCP grant is keyed on the port type,
so it reaches that port on any address.

`buildexec` is the boundary: **execute on `ai_tools_project_build_t`** is on-disk code run as a new process image. It
does not grant a new privilege (`execmem` already concedes in-process native code, and `execute_no_trans` keeps
the child in `ai_tools_t` with no entrypoint to a more privileged domain), but it is the reason the module is
off by default; its stability is the registry's field to state (`selinux-groups.lib.sh`). `execmod` covers an R2R image
relocated in place.

### The build-output type, and what scoping to it does and does not do

`ai_tools_project_build_t` is a second project type the **base** declares, mirroring every grant it holds
on `ai_tools_project_t` (`ai_tools_t` manage and `map`, the operator domains' manage and relabel, `ai_tools_handback_t`
manage), so a build, an operator's own work, a claim relabel and the ownership handback treat the two types alike.
The base names **no directory** for it — a base that named `bin/` would carry one toolchain's layout, which the provider
seam exists to keep out of it — and declares it rather than the group because `semanage fcontext` refuses a type
the loaded policy does not define, and the per-project rule is written whether or not any group is loaded. `buildexec`
grants execute on this type and not on `ai_tools_project_t`, so loading it lets the session run what it built without
git running a project's hooks or a Makefile recipe running a script the tree carries.

**This is a convenience, not a security control.** The type follows the directory *name*: a script the session writes
under `bin/`, and a source directory that happens to be called `bin/` (this repository's own `bin/`
and `src/opt/ai-tools/bin/`), carry it too, and with `buildexec` loaded the files in them are executable to the session.
That is the same class as a script an agent drops under `bin/`, it is accepted, and it is why the group stays
off by default. The narrowing is not presented anywhere as closing it.

**Which names, declared once as data and twice as policy literals.** The `dotnet` integration manifest's
`build_output_dirs` (`bin obj artifacts`: the SDK's defaults, and the root of the .NET 8 artifacts layout, whose own
`bin`, `obj`, `publish` and `package` sit under it) is the declared set. `relabel.lib.sh` reads it from every
**installed** integration manifest — installed, not enabled, since a label is a property of the tree and stays correct
whichever integrations a later session enables — validates each name to one plain component, and writes a second
per-project rule beside the project rule, `<dir>(/.*)?/(artifacts|bin|obj)(/.*)?`, the names in C-locale order,
so existing output at any depth takes the type at claim and at `install-selinux.sh relabel`. The same three names are
literals in the layout module: `filetrans_pattern` rules in `ai_tools_dotnet.te` type a directory of that name
at creation, for `ai_tools_t` and for the operator domains (`ai_tools_operator_domain`, see
[confinement](confinement.rule.md)), so a fresh build and an operator's own build both land on the type with no relabel,
and a static rule in `ai_tools_dotnet.fc` covers sandbox clones, which take no per-project rule. The three MUST agree:
a name known to the manifest alone is typed only at the next relabel, and one known to the policy alone only when it is
created. The **precedence** of the build rule over the project rule, and the `matchpathcon` check that verifies it
on a host, are stated in `ai_tools_relabel__read_project_build_pattern` (`relabel.lib.sh`); the same property holds
between the two clone rules.

What follows from that placement:

- A project that redirects its output (`OutDir`, `-o`, `BaseIntermediateOutputPath`) to a name outside the set gets
  `ai_tools_project_t` output, which `buildexec` does not let it run.
- Without the layout module, a session's build creates `bin/` as `ai_tools_project_t`; the next relabel corrects it,
  and neither type is executable without `buildexec`, so the difference has no effect until then. Both group paths
  restore labels after a module change: `install-selinux.sh enable-group`/`disable-group` re-run the project and clone
  sweeps, and `atr admin selinux groups enable`/`disable` restore the sandbox-clone area, the one tree a module's own
  file contexts decide.
- `SKIP_ARTIFACT_DIRS` (`skip-dirs.lib.sh`) is a walk-cost setting with its own name set; the two mechanisms do not read
  each other.
- `ai_tools_relabel__is_project_labelled` and the project verdict in `status` read the project root's type alone;
  a build directory carrying the wrong type is not reported anywhere. A build-type check belongs in `dotnet status`,
  and is not built.
- Unclaim finds the build rule by **listing** the local rules registered under the project rule, so a rule written
  under an earlier name set is dropped with the claim and does not keep a subtree of an unclaimed project on a type
  the confined domain manages.

## Configuration the build reads from a project's ancestors <a id="ref-section-t8k3"></a>

MSBuild, NuGet and Roslyn collect configuration by walking from the project directory toward `/`, opening every file
of a name they recognise. A session reaches the project and not its ancestor directories, so each such file found there
is opened and denied, and every one of them is a **hard error** naming an ancestor path, with no mention of the sandbox
boundary in the message:

| file | error |
|---|---|
| `.editorconfig` | `CS1504` |
| `Directory.Build.props` | `MSB4024` |
| `Directory.Packages.props` | `MSB4024` |
| `global.json` | `error 13` |
| `NuGet.config` | hard error |

`ancestor-config.lib.sh` reports them, and the manifest supplies both halves of what it looks for: `project_markers`
decides that a directory is a project of this toolchain's, so a tree built with another one does not raise a notice,
and `ancestor_config_files` names the files. Base names neither, and a second toolchain adds a manifest.
`ai-tools projects claim` prints the paths in its Review block and the launch wrapper prints them with its pre-launch
notices; neither repairs one, since every step either of them performs acts inside the project.

Three things that look like the fix and are not:

- **`root = true` does not bound the walk.** Roslyn applies the marker when it **parses** the file, so a file is opened
  before it can say the search should have stopped: with the marker at a middle level, discovery still collected every
  ancestor past it, and an unreadable file among those still produced `CS1504`.
- **DAC is not the binding constraint.** An ancestor `.editorconfig` at `640 <operator>:SANDBOX_GROUP` — the shape
  an operator reaches for, read for the group and write for nobody but themselves — grants the group `r` and the read is
  still denied, the file being `user_home_t`, which the base policy grants `ai_tools_t` no read on. A `setfacl`
  or `chmod` remedy therefore does not work on an enforcing host, and a readability check computed from mode and group
  alone answers "readable" exactly where the report is needed — which is
  why `ai_tools_ancestor_config__can_session_read` asks both layers.
- **`DiscoverEditorConfigFiles=false` is not the fix**, and neither is a filter rule. The property empties
  `EditorConfigFiles` entirely, the project's own file included, so analyzer severities and naming rules stop applying
  and the sandbox build diverges silently from the operator's; and a `-p:` that changes what the compiler is handed is
  a semantics change wearing a verbosity rule's clothes ([filters](filters.rule.md) holds what that layer is for).

**A read grant on an ancestor is not built.** Two problems are open. A `semanage fcontext` rule plus `restorecon` does
not survive an editor's write-and-rename: the new inode takes the default type, so the grant lapses on each edit
the operator makes to their own file, and the next session reports that path again exactly as it did before the grant.
And one ancestor serves every project beneath it, so `projects unclaim` would have to refcount a shared rule. The report
states the reading as it stands at each launch, which is why it ships first.

## Not SELinux

One .NET fix is runtime-env, not policy, and applies on a DAC-only host too: **`MSBUILDDISABLENODEREUSE=1`**
(`dotnet.env.sh`) — persistent MSBuild nodes lock a prior project's output between builds (dotnet/msbuild#6461);
disabling reuse makes sequential builds in one solution deterministic under the shared UID.

The `setfscreate` grant (base) is also .NET-adjacent — it silences the libselinux "failed to set default file creation
context" warnings most visible in `dotnet build`/restore output — but it is a general coreutils fix in the core domain,
not a .NET group ([confinement](confinement.rule.md)).

## Design notes

- **Groups are named for the capability, and the integration names the set.** `memfdexec`, `localipc` and `buildexec`
  each read as one class of access an administrator could have written, and none of the modules names a toolchain.
  A host that only runs in-process MSTest enables `localipc` without `buildexec`, and a Node workload driving a browser
  over a socket enables `localipc` without any .NET at all. What is .NET's — the output layout and the list of groups —
  is the integration's manifest and its layout module, so a second toolchain adds a manifest and a layout module
  and touches neither the base nor a group.
- **Base stays minimal.** Even the benign IPC is kept out of the core domain. A foreground agent session runs without
  it, and the agent features that use it — Claude Code's background sessions, codex's app-server — load it as a group,
  as a toolchain does, so the connect reach it carries is an operator's choice ([confinement](confinement.rule.md)).
- **A group graduates to `stable`** — the registry field in `selinux-groups.lib.sh` that decides how it ships
  and which front door enables it — after an enforcing `selinux/avc` bring-up trims its rule to the observed minimum.
  `localipc` and `buildexec` are stable: the IPC rules were brought up against `dotnet test` and multi-node MSBuild,
  and the execute rule only narrows the grant that bring-up carried. `memfdexec` is stable on a bring-up
  against an out-of-process test host and a single-file publish, with its `type_transition` confirmed firing:
  `avc-testsuite.sh` reads a memfd's live type back through `/proc/self/fd`, so a fallback to the host-shared `tmpfs_t`
  is a visible failure there rather than a silently broader grant. `dotnet exec` of an R2R assembly is the case to watch
  for extra `map`/`execmod` on `ai_tools_project_build_t`, and Native AOT needs a host carrying `clang` to exercise
  at all.
