#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# /usr/local/lib/ai-tools/path-order.lib.sh
# Where an operator's shell finds an agent launcher. Every wrapper this project ships lives in /usr/local/bin and is
# the only route into the sandbox, so a launcher of the same name earlier on that operator's PATH -- an agent they
# installed under their own nvm -- starts an UNCONFINED session as them, holding their credentials and their home
# and outside the project registry, the SELinux domain and the ownership handback. path-order.sh ranks /usr/local/bin
# first and is what settles it; this library reads which of the two an account gets, so the question can be asked
# with the stake named and re-checked afterwards. What each state means is launch.rule.md's (ref-section-p3k8).
#
# The decision is pure (ai_tools_path_order__evaluate) and the probing is separate, the split confinement.lib.sh makes
# for the launch decision, so the truth table is driven in tests/unit/path-order.sh against no account at all.
# The callers: `atr admin operators add` (asks, then wires), `atr status` (re-checks, from the operator's own shell),
# `atr admin system bootstrap` (names each operator whose shell reaches an agent elsewhere), the base package's %post
# (repoints an init file that still sources the fragment's former path, and names the operators it could not write
# for), and `install.sh`, which repoints as the %post does and names each operator whose shell reaches an agent
# elsewhere.
#
# It reports where a name resolves and does not decide any access question, so a reading it cannot take yields `unknown`
# and the caller asks or reports rather than refusing.
#
# Sourced, not executed. Deployed 644 root:root -- no secrets; sourced by root (the admin helper, the scriptlet)
# and by the operator (the CLI).
#
# Deploy:
#   ```bash
#   install -o root -g root -m 644 \
#       src/usr/local/lib/ai-tools/path-order.lib.sh /usr/local/lib/ai-tools/path-order.lib.sh
#   ```

[[ -n "${_AI_TOOLS_PATH_ORDER__LOADED:-}" ]] && return 0
# shellcheck disable=SC2034  # include guard, read on the next source of this lib
_AI_TOOLS_PATH_ORDER__LOADED=1

# The directory every agent wrapper ships into, and the fragment that ranks it first. The guard line is defined here
# and nowhere else: ai_tools_path_order__read_guard_state matches on the fragment path, wire_init_file appends the line,
# and the two agree because they read one string.
readonly AI_TOOLS_PATH_ORDER__WRAPPER_DIR="/usr/local/bin"
readonly AI_TOOLS_PATH_ORDER__FRAGMENT="/usr/local/lib/ai-tools/path-order.sh"
# The name the fragment shipped under before it was renamed to match this library. The guard line sources the fragment
# only while the file is present, so an upgraded host carrying the old path keeps a line that succeeds without applying
# the ordering. ai_tools_path_order__repoint is what follows the file, and the former name is recorded here for the same
# reason the SELinux registry records a group's former module name: a rename answers for the hosts already running
# the old name.
readonly AI_TOOLS_PATH_ORDER__FRAGMENT_FORMER="/usr/local/lib/ai-tools/path-dedup.sh"
# shellcheck disable=SC2034  # read by ai-tools-admin, which appends this line, and by `atr status`
readonly AI_TOOLS_PATH_ORDER__GUARD='[[ -f /usr/local/lib/ai-tools/path-order.sh ]] && source /usr/local/lib/ai-tools/path-order.sh || true'

# ai_tools_path_order__evaluate <wired> <winner>... Echo a verdict token and return 0 (the ordering is right), 1 (a
# launcher is shadowed) or 2 (the reading could not be taken) from the account's wiring and one winner per launcher:
#   wired   "yes" when an init file already sources the fragment, else "no"
#   winner  "<launcher>=<path>" -- where that launcher resolves for the account. The path is empty when this host
#           does not install a wrapper of that name, and "?" when the reading could not be taken.
#
#   wired |                  winners                  | verdict  | status
#   ------+-------------------------------------------+----------+--------
#     -   | any winner other than the wrapper         | shadowed |      1
#     -   | no shadow, any "?"                        | unknown  |      2
#   yes   | every winner is the wrapper or empty      | wired    |      0
#   no    | every winner is the wrapper or empty      | clear    |      0
#
# `shadowed` outranks `unknown`, since one launcher read as shadowed states what that account gets whatever another
# launcher's probe did. An empty winner leaves the verdict alone: this host does not install a wrapper of that name,
# so the PATH has no ordering to get wrong there. A call that passes an empty winner list reads `unknown` rather than
# as a clean bill, which is what an unloaded provider resolver produces.
#
# `wired` and `clear` differ in whether the reading survives the next change to PATH: each reaches the wrapper today,
# and an unwired account loses that as soon as anything prepends to its PATH.
ai_tools_path_order__evaluate() {
    local wired="${1:-no}"; shift || true
    local pair launcher winner unknown=0 seen=0
    for pair in "$@"; do
        launcher="${pair%%=*}"; winner="${pair#*=}"
        seen=1
        case "${winner}" in
            '')  continue ;;
            '?') unknown=1 ;;
            "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}") ;;
            *)   printf 'shadowed\n'; return 1 ;;
        esac
    done
    if (( unknown )) || (( ! seen )); then printf 'unknown\n'; return 2; fi
    if [[ "${wired}" == yes ]]; then printf 'wired\n'; else printf 'clear\n'; fi
    return 0
}

# ai_tools_path_order__is_launcher_valid <name> The launcher name is interpolated into a shell command run as another
# account, so it is accepted only in the shape a launcher has: letters, digits, dot, underscore and dash. A manifest is
# root-owned and trust-checked before it is read, so this is the second fence rather than the first, and it fails closed
# -- a name outside that set is not
# probed.
ai_tools_path_order__is_launcher_valid() { [[ "${1-}" =~ ^[A-Za-z0-9._-]+$ ]]; }

# ai_tools_path_order__is_readable <path> Accept a probe result only as an absolute path that does not hold whitespace
# or a control byte. The value comes from a login shell whose dotfiles the account writes, and it is rendered
# to a terminal and compared against the wrapper path, so any other shape reads as unreadable rather than as an answer.
ai_tools_path_order__is_readable() {
    [[ "${1-}" == /* && "${1}" != *[[:space:][:cntrl:]]* ]]
}

# ai_tools_path_order__resolve_wrapper <winner> <wrapper> Print <wrapper> when <winner> is the same file (`-ef`: same
# device and inode), else <winner>. A launcher is judged by the file it executes, not by the directory name the PATH
# reached it through: where /usr/local/sbin is a symlink to /usr/local/bin (Fedora's merged layout), `command -v`
# answers /usr/local/sbin/<launcher>, which is the wrapper. A copy of the wrapper, another binary, and a path
# that cannot be stat'ed keep their own path, and so read as shadowed.
ai_tools_path_order__resolve_wrapper() {
    if [[ "$1" -ef "$2" ]]; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi
}

# ai_tools_path_order__read_guard_state <file>... Echo "yes" when one of the named init files already sources
# the fragment, else "no". Matched on the fragment's path rather than on the whole guard line, so a line an operator
# reformatted or wrote themselves counts as wired.
ai_tools_path_order__read_guard_state() {
    local f
    for f in "$@"; do
        [[ -r "${f}" ]] || continue
        if grep -qF "${AI_TOOLS_PATH_ORDER__FRAGMENT}" "${f}" 2>/dev/null; then
            printf 'yes\n'; return 0
        fi
    done
    printf 'no\n'
}

# ai_tools_path_order__read_winner_here <launcher> Where <launcher> resolves on THIS process's PATH -- the operator's
# own, when the CLI runs from their shell. Prints the path (the wrapper's own when it resolves to the wrapper file),
# an empty line when this host does not install a wrapper of that name, or "?" when the name or the answer fails its
# admission
# check.
ai_tools_path_order__read_winner_here() {
    local launcher="$1" winner
    ai_tools_path_order__is_launcher_valid "${launcher}" || { printf '?\n'; return 0; }
    [[ -x "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}" ]] || { printf '\n'; return 0; }
    winner="$(command -v -- "${launcher}" 2>/dev/null)" || winner=""
    [[ -z "${winner}" ]] && { printf '\n'; return 0; }
    ai_tools_path_order__is_readable "${winner}" || { printf '?\n'; return 0; }
    ai_tools_path_order__resolve_wrapper "${winner}" "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}"
}

# ai_tools_path_order__read_winner_for_user <user> <launcher> The same reading for ANOTHER account, taken from a login
# shell of its own: that account's init files are what decide its sessions, and grepping them answers for the guard line
# instead of for the ordering. Requires root (runuser), and is bounded by a timeout because the dotfiles it runs belong
# to the account. Prints the path (the wrapper's own when it resolves to the wrapper file), an empty line when this host
# does not install a wrapper of that name, or "?" when the reading could not be taken.
#
# The command runs AS the operator, so it carries only the access that account already has, and its output is accepted
# only in the shape a path has: a login shell prints its own banner, so the last line is taken and then validated.
ai_tools_path_order__read_winner_for_user() {
    local user="$1" launcher="$2" winner=""
    ai_tools_path_order__is_launcher_valid "${launcher}" || { printf '?\n'; return 0; }
    [[ -x "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}" ]] || { printf '\n'; return 0; }
    if [[ "${EUID:-$(id -u)}" -ne 0 ]] || ! command -v runuser >/dev/null 2>&1; then
        printf '?\n'; return 0
    fi
    winner="$(timeout 10 runuser -l "${user}" -c "command -v -- ${launcher}" 2>/dev/null \
        | tail -n 1)" || winner=""
    [[ -z "${winner}" ]] && { printf '?\n'; return 0; }
    ai_tools_path_order__is_readable "${winner}" || { printf '?\n'; return 0; }
    ai_tools_path_order__resolve_wrapper "${winner}" "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}"
}

# ai_tools_path_order__list_launchers
# One launcher name per line, for the agents operator.conf enables -- the wrappers whose ordering matters on this host.
# Prints no line when the provider resolver is not loaded, which the verdict reads as `unknown`: a set this host could
# not resolve is reported apart from one that resolved to no agent.
ai_tools_path_order__list_launchers() {
    declare -F ai_tools_providers__list_enabled_agents >/dev/null 2>&1 || return 0
    local launcher
    while IFS= read -r launcher; do
        [[ -n "${launcher}" ]] && printf '%s\n' "${launcher}"
    done < <(ai_tools_providers__list_enabled_agents 2>/dev/null | cut -f3)
}

# ai_tools_path_order__read_user <user>  -- read that account's ordering, as root
# ai_tools_path_order__read_here         -- read this process's own, whatever account it runs as
# Two named entry points rather than one optional argument, because the two readings answer for different accounts
# and an omitted argument would silently choose the other one.
#
# Each takes the whole reading in one call and publishes it in four variables, since a caller needs the verdict
# AND what to say about it:
#   AI_TOOLS_PATH_ORDER__STATE   the verdict token (wired|clear|shadowed|unknown)
#   AI_TOOLS_PATH_ORDER__WINNERS the "<launcher>=<path>" pairs behind that verdict
#   AI_TOOLS_PATH_ORDER__SHADOW  the first shadowing binary, the one a message names
#   AI_TOOLS_PATH_ORDER__WIRED   "yes" when an init file sources the fragment -- published apart from the verdict
#                               because a wired account that is STILL shadowed has a different remedy. The line
#                               has to follow whatever prepends to PATH, so appending a second copy edits
#                               the file and leaves the ordering as it was
# Returns the verdict's status.
ai_tools_path_order__read_user() { _ai_tools_path_order__read "${1:?ai_tools_path_order__read_user: user is required}"; }
ai_tools_path_order__read_here() { _ai_tools_path_order__read ""; }

_ai_tools_path_order__read() {
    local user="$1" launcher winner wired status=0
    AI_TOOLS_PATH_ORDER__WINNERS=()
    AI_TOOLS_PATH_ORDER__SHADOW=""
    while IFS= read -r launcher; do
        if [[ -n "${user}" ]]; then
            winner="$(ai_tools_path_order__read_winner_for_user "${user}" "${launcher}")"
        else
            winner="$(ai_tools_path_order__read_winner_here "${launcher}")"
        fi
        AI_TOOLS_PATH_ORDER__WINNERS+=( "${launcher}=${winner}" )
        if [[ -n "${winner}" && "${winner}" != '?' \
              && "${winner}" != "${AI_TOOLS_PATH_ORDER__WRAPPER_DIR}/${launcher}" \
              && -z "${AI_TOOLS_PATH_ORDER__SHADOW}" ]]; then
            AI_TOOLS_PATH_ORDER__SHADOW="${winner}"
        fi
    done < <(ai_tools_path_order__list_launchers)

    if [[ -n "${user}" ]]; then
        local home; home="$(getent passwd "${user}" | cut -d: -f6)"
        wired="$(ai_tools_path_order__read_guard_state "${home}/.bashrc" "${home}/.bash_profile")"
    else
        wired="$(ai_tools_path_order__read_guard_state "${HOME}/.bashrc" "${HOME}/.bash_profile")"
    fi
    # shellcheck disable=SC2034  # published for the caller, like the three names this header lists
    AI_TOOLS_PATH_ORDER__WIRED="${wired}"
    # shellcheck disable=SC2034  # published for the caller: the three consumers this file's header names
    AI_TOOLS_PATH_ORDER__STATE="$(ai_tools_path_order__evaluate "${wired}" \
        "${AI_TOOLS_PATH_ORDER__WINNERS[@]+"${AI_TOOLS_PATH_ORDER__WINNERS[@]}"}")" || status=$?
    return "${status}"
}

# ai_tools_path_order__repoint <file>... Point a guard line that names the FORMER fragment at the current one, in place,
# and print each file rewritten. Returns 0 whichever files it rewrote; a file it cannot read or write is skipped without
# a message, since the caller reports the ordering itself and the file belongs to the account.
#
# This is the one edit this project makes to an operator's shell init without asking, and the bound on it is that it is
# neither a merge nor an addition: it replaces one path token, inside a line this package wrote, that names a file this
# package moved. It does not add a line or remove one, and it leaves a file naming neither path byte-identical,
# so an operator who never had the line does not acquire one and one who wrote their own keeps its spelling. Leaving
# the line as it stands would instead stop the ordering applying at an upgrade, where no terminal exists to ask at.
#
# It does not write a sidecar. The fragment ships root-owned and the package replaces it, and the deduplication
# and ordering it performs are unchanged, so the repointed line behaves as the old one did and a backup would preserve
# a path resolving to a file that is gone.
ai_tools_path_order__repoint() {
    local f content rewritten
    for f in "$@"; do
        [[ -f "${f}" && -r "${f}" && -w "${f}" && ! -L "${f}" ]] || continue
        content="$(< "${f}")" || continue
        [[ "${content}" == *"${AI_TOOLS_PATH_ORDER__FRAGMENT_FORMER}"* ]] || continue
        rewritten="${content//${AI_TOOLS_PATH_ORDER__FRAGMENT_FORMER}/${AI_TOOLS_PATH_ORDER__FRAGMENT}}"
        # Written through the existing inode, so the file keeps the owner, group and mode the account gave it -- this
        # runs as root, and a fresh file would land root-owned.
        printf '%s\n' "${rewritten}" > "${f}" 2>/dev/null || continue
        printf '%s\n' "${f}"
    done
}

# ai_tools_path_order__repoint_user <user> The same for an account, resolved through its passwd entry: the init files
# bash reads.
ai_tools_path_order__repoint_user() {
    local home; home="$(getent passwd "${1}" | cut -d: -f6)"
    [[ -n "${home}" && -d "${home}" ]] || return 0
    ai_tools_path_order__repoint "${home}/.bashrc" "${home}/.bash_profile"
}

# ai_tools_path_order__find_shadowed_operators <user>... Print "<user><TAB><launcher><TAB><winner>" for each named
# account whose shell reaches an agent other than the wrapper, and no line for an account in any other state. Root only,
# since each reading is taken from a login shell of the account.
#
# It exists for `atr admin system bootstrap`, which reports what a freshly provisioned host still owes and does not hold
# a loop of its own. An account this reading could not be taken for is left unnamed, because a report that guessed would
# name a host it could not read, and the operator's own `atr status` answers precisely.
ai_tools_path_order__find_shadowed_operators() {
    local user pair launcher
    for user in "$@"; do
        [[ -n "${user}" ]] || continue
        ai_tools_path_order__read_user "${user}" >/dev/null 2>&1 || true
        [[ "${AI_TOOLS_PATH_ORDER__STATE:-}" == shadowed ]] || continue
        launcher=""
        for pair in "${AI_TOOLS_PATH_ORDER__WINNERS[@]+"${AI_TOOLS_PATH_ORDER__WINNERS[@]}"}"; do
            [[ "${pair#*=}" == "${AI_TOOLS_PATH_ORDER__SHADOW}" ]] && { launcher="${pair%%=*}"; break; }
        done
        printf '%s\t%s\t%s\n' "${user}" "${launcher}" "${AI_TOOLS_PATH_ORDER__SHADOW}"
    done
}

# ai_tools_path_order__find_stale_operators <user>... Print each named account whose bash init still names the FORMER
# fragment. A READ: the base package's %post repoints first and calls this after, so what it prints is the accounts
# the repoint could not write -- an unreadable home, a read-only mount -- for which `atr admin operators add` rewrites
# the line with its confirm. It does not start a login shell: the accurate reading executes the account's own init,
# which is a person's command to give rather than a transaction's.
ai_tools_path_order__find_stale_operators() {
    local user home f
    for user in "$@"; do
        [[ -n "${user}" ]] || continue
        home="$(getent passwd "${user}" | cut -d: -f6)"
        [[ -n "${home}" && -d "${home}" ]] || continue
        for f in "${home}/.bashrc" "${home}/.bash_profile"; do
            [[ -r "${f}" ]] || continue
            if grep -qF "${AI_TOOLS_PATH_ORDER__FRAGMENT_FORMER}" "${f}" 2>/dev/null; then
                printf '%s\n' "${user}"
                break
            fi
        done
    done
}
