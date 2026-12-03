#!/usr/bin/env bash
# main(데모·튜토리얼 포함)의 변경을 service(정식 서비스용) 브랜치로 합친다. 고치는 순서는 main 이 먼저다.
# service 에서 지운 데모 전용 파일은 main 에서 바뀌면 충돌로 다시 나타나므로, 합칠 때마다 다시 지운다.
# main 에 데모 전용 파일을 새로 만들면 DEMO_ONLY 에 더한다.
# 사용: scripts/sync_service.sh   (커밋하지 않은 변경이 없을 때만)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
DEMO_ONLY=(site intro scripts/build_site_demo.py docs/plan.md docs/ui-mockup.html)

[ -z "$(git status --porcelain)" ] || { echo "커밋하지 않은 변경이 있어 멈춘다." >&2; exit 1; }
back="$(git branch --show-current)"
git switch -q service
git merge --no-ff --no-commit main >/dev/null 2>&1 || true
git rm -rq --ignore-unmatch -- "${DEMO_ONLY[@]}"

left="$(git diff --name-only --diff-filter=U)"
if [ -n "$left" ]; then
  echo "손으로 풀어야 할 충돌(service 브랜치에 머문다):"; echo "$left"
  echo "풀고 나서 git add 후 git commit, 그만두려면 git merge --abort"
  exit 1
fi
if git rev-parse -q --verify MERGE_HEAD >/dev/null; then
  git commit -q --no-edit
  echo "main 을 service 에 합쳤다: $(git log -1 --format=%h)"
else
  echo "합칠 변경이 없다."
fi
git switch -q "$back"
