#!/usr/bin/env bash
set -euo pipefail

ScriptDir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
RepoRoot="$(cd "$ScriptDir/.." && pwd -P)"
SkillSource="$RepoRoot/Skills"
TargetDir="${OpenCodeSkillsDir:-${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills}"
Force=0
DryRun=0
ExitCode=0
BackupDir=""

Usage() {
  cat <<'EOF'
Usage: RestoreSkills.sh [--Target DIR] [--Force] [--DryRun] [--Help]

Link every skill in <repo>/Skills into the OpenCode global skills directory.

  --Target DIR   Destination directory
                 (default: $XDG_CONFIG_HOME/opencode/skills or ~/.config/opencode/skills)
  --Force        Back up conflicting entries to .Backup-<timestamp> and replace
  --DryRun       Print actions without changing anything
  --Help         Show this help

Environment:
  OpenCodeSkillsDir   Overrides the destination directory
EOF
}

Fail() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

ExpandHome() {
  case "$1" in
    "~") printf '%s\n' "$HOME" ;;
    "~/"*) printf '%s\n' "$HOME/${1#\~/}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

BackupEntry() {
  local Entry="$1"
  local Name="$2"
  if [ -z "$BackupDir" ]; then
    BackupDir="$TargetDir/.Backup-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$BackupDir"
  fi
  mv "$Entry" "$BackupDir/$Name"
  printf 'Backup   %s -> %s\n' "$Entry" "$BackupDir/$Name"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --Target)
      [ "$#" -ge 2 ] || Fail "--Target requires a directory"
      TargetDir="$(ExpandHome "$2")"
      shift 2
      ;;
    --Force)
      Force=1
      shift
      ;;
    --DryRun)
      DryRun=1
      shift
      ;;
    --Help)
      Usage
      exit 0
      ;;
    *)
      Fail "unknown option: $1 (try --Help)"
      ;;
  esac
done

[ -d "$SkillSource" ] || Fail "missing Skills directory: $SkillSource"

case "$TargetDir" in
  "$SkillSource"|"$SkillSource"/*)
    Fail "--Target must be outside $SkillSource"
    ;;
esac

if [ "$DryRun" -eq 0 ]; then
  mkdir -p "$TargetDir"
fi

Found=0
for SkillDir in "$SkillSource"/*/; do
  [ -d "$SkillDir" ] || continue
  SkillDir="${SkillDir%/}"
  [ -f "$SkillDir/SKILL.md" ] || continue

  Found=1
  SkillName="$(basename "$SkillDir")"
  LinkPath="$TargetDir/$SkillName"

  if [ -L "$LinkPath" ]; then
    CurrentTarget="$(readlink "$LinkPath")"
    if [ "$CurrentTarget" = "$SkillDir" ]; then
      printf 'Linked   %s -> %s\n' "$LinkPath" "$SkillDir"
      continue
    fi
    if [ "$Force" -eq 0 ]; then
      printf 'Conflict %s -> %s\n' "$LinkPath" "$CurrentTarget" >&2
      printf '         rerun with --Force to back it up and replace\n' >&2
      ExitCode=1
      continue
    fi
    if [ "$DryRun" -eq 1 ]; then
      printf 'WouldBackup %s -> %s/.Backup-<timestamp>/\n' "$LinkPath" "$TargetDir"
    else
      BackupEntry "$LinkPath" "$SkillName"
    fi
  elif [ -e "$LinkPath" ]; then
    if [ "$Force" -eq 0 ]; then
      printf 'Conflict %s already exists\n' "$LinkPath" >&2
      printf '         rerun with --Force to back it up and replace\n' >&2
      ExitCode=1
      continue
    fi
    if [ "$DryRun" -eq 1 ]; then
      printf 'WouldBackup %s -> %s/.Backup-<timestamp>/\n' "$LinkPath" "$TargetDir"
    else
      BackupEntry "$LinkPath" "$SkillName"
    fi
  fi

  if [ "$DryRun" -eq 1 ]; then
    printf 'WouldLink %s -> %s\n' "$LinkPath" "$SkillDir"
  else
    ln -s "$SkillDir" "$LinkPath"
    printf 'Linked   %s -> %s\n' "$LinkPath" "$SkillDir"
  fi
done

[ "$Found" -eq 1 ] || Fail "no skills found under $SkillSource"

if [ "$ExitCode" -eq 0 ]; then
  printf '\nDone. Reload OpenCode or start a new session to load the skills.\n'
else
  printf '\nFinished with conflicts. Use --Force to replace them.\n' >&2
fi

exit "$ExitCode"
