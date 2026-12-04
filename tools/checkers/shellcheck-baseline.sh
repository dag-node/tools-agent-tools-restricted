#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# tools/checkers/shellcheck-baseline.sh -- lint the ShellCheck baseline: every `*.sh` under src/, packaging/, selinux/
# and tools/, and install.sh, with the repository's .shellcheckrc and no `--severity` override. CI's `shellcheck` job
# runs this file, so a run on a branch reads the files and the severities CI reads.
#
#     ```text
#     bash tools/checkers/shellcheck-baseline.sh     lint every tree of the baseline
#     ```
#
# The whole baseline is linted, never the changed files alone: .shellcheckrc follows `source` chains, so a name one
# library adds is reported in a consumer the change did not touch. The trees are linted one after another, since
# ShellCheck holds every followed source in memory and two runs at once reach a session's memory limit. Every tree is
# linted before the exit, so one run lists the findings of all of them.
#
# Exit status: 0 with no finding; 1 with a finding in any tree; 2 where ShellCheck is not on PATH or a tree does not
# hold a `*.sh` file, which is a baseline the run did not read. The scope is the one .claude/rules/shellcheck.rule.md
# states; a tree joins here and in the rule together.
set -euo pipefail

AI_TOOLS_SHELLCHECK_BASELINE__ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly AI_TOOLS_SHELLCHECK_BASELINE__ROOT
readonly -a AI_TOOLS_SHELLCHECK_BASELINE__TREES=( src packaging selinux tools )

# _ai_tools_shellcheck_baseline__lint_trees : lint each tree of the baseline, then install.sh. Returns 0 with no finding
# and 1 with one; exits 2 on a tree that does not hold a `*.sh` file.
_ai_tools_shellcheck_baseline__lint_trees() {
    local tree file status=0
    local -a files
    for tree in "${AI_TOOLS_SHELLCHECK_BASELINE__TREES[@]}"; do
        files=()
        while IFS= read -r -d '' file; do
            files+=( "${file}" )
        done < <(find "${tree}" -name '*.sh' -print0)
        if (( ${#files[@]} == 0 )); then
            printf 'shellcheck-baseline: no *.sh file under %s/\n' "${tree}" >&2
            exit 2
        fi
        printf '%s\0' "${files[@]}" | xargs -0 shellcheck || status=1
    done
    shellcheck install.sh || status=1
    return "${status}"
}

cd "${AI_TOOLS_SHELLCHECK_BASELINE__ROOT}"
command -v shellcheck >/dev/null 2>&1 || { printf 'shellcheck-baseline: shellcheck is not on PATH\n' >&2; exit 2; }
_ai_tools_shellcheck_baseline__lint_trees
