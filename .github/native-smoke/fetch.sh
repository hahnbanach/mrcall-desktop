#!/bin/bash
set -euo pipefail
umask 077
params=${1:?installer identity JSON}
report=${2:?receipt directory}
archive=${3:?new installer ZIP path}
mkdir -p "$report"
[[ ! -e "$archive" ]]
trap 'echo "Failed at fetch step line $LINENO" > "$report/fetch-error.txt"' ERR
jq -e '(.run | type=="number" and .>0 and floor==.) and (.commit|test("^[0-9a-f]{40}$")) and (.zip_sha256|test("^[0-9a-f]{64}$")) and (.desktop_version|test("^[0-9]+([.][0-9]+){2}$")) and (.engine_version|test("^[A-Za-z0-9.+-]+$"))' "$params" >/dev/null
run=$(jq -r '.run' "$params")
commit=$(jq -r '.commit' "$params")
sha=$(jq -r '.zip_sha256' "$params")
repo=hahnbanach/mrcall-desktop
gh api "repos/$repo/actions/runs/$run" --jq '{id,head_sha,path,status,conclusion,repository:.repository.full_name,head_repository:.head_repository.full_name}' > "$report/run.json"
jq -e --arg sha "$commit" --arg repo "$repo" --argjson run "$run" '.id==$run and .head_sha==$sha and .repository==$repo and .head_repository==$repo and .path==".github/workflows/release.yml" and .status=="completed" and .conclusion=="success"' "$report/run.json" >/dev/null
gh api --paginate --slurp "repos/$repo/actions/runs/$run/artifacts?per_page=100" | jq -e --arg sha "$commit" --arg digest "sha256:$sha" --argjson run "$run" '
  [.[].artifacts[] | select(.name=="installers-mac-arm64")] |
  select(length==1) | .[0] |
  select(.expired==false and .digest==$digest and .workflow_run.id==$run and .workflow_run.head_sha==$sha) |
  {id,name,digest,size_in_bytes}' > "$report/artifact.json"
id=$(jq -r '.id' "$report/artifact.json")
gh api "repos/$repo/actions/artifacts/$id/zip" > "$archive"
actual=$(shasum -a 256 "$archive" | cut -d' ' -f1)
[[ "$actual" == "$sha" ]]
printf '%s\n' "$actual" > "$report/downloaded-zip.sha256"
