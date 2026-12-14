#!/usr/bin/env bash
# main(데모·튜토리얼 포함)의 변경을 service(정식 서비스용) 브랜치로 합친다. 고치는 순서는 main 이 먼저다.
# service 에서 지운 데모 전용 파일은 main 에서 바뀌면 충돌로 다시 나타나므로, 합칠 때마다 다시 지운다.
# main 에 데모 전용 파일을 새로 만들면 DEMO_ONLY 에 더한다.
# 사용: scripts/sync_service.sh   (커밋하지 않은 변경이 없을 때만)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
DEMO_ONLY=(site intro scripts/build_site_demo.py docs/plan.md)

[ -z "$(git status --porcelain)" ] || { echo "커밋하지 않은 변경이 있어 멈춘다." >&2; exit 1; }
back="$(git branch --show-current)"
[ -n "$back" ] || { echo "브랜치 위에서 실행한다(브랜치가 없는 상태에서는 끝나고 돌아갈 곳이 없다)." >&2; exit 1; }
# 원격 main 을 받지 않고 이 저장소의 main 을 합친다. 다른 곳에서 올린 변경이 아직 없으면 알린다(받기는 직접 한다)
if git rev-parse -q --verify origin/main >/dev/null && ! git merge-base --is-ancestor origin/main main; then
  echo "참고: 마지막으로 받아 온 origin/main 에 이 저장소 main 에 없는 커밋이 있다. 먼저 main 에서 pull 한다." >&2
fi
git switch -q service
# 충돌 없이 멈춘 경우(.git/index.lock 이 남음 등)를 "합칠 변경이 없다"로 넘기지 않게, 충돌 말고는 오류를 보여 주고 멈춘다
trap 'echo "중간에 멈췄다. 지금 service 브랜치에 있다. 합치는 중이면 git merge --abort 뒤 git switch $back" >&2' ERR
if ! out="$(git merge --no-ff --no-commit main 2>&1)" && [ -z "$(git diff --name-only --diff-filter=U)" ]; then
  echo "$out" >&2; git merge --abort 2>/dev/null || true; git switch -q "$back"; exit 1
fi
# main 에서 새로 생긴 데모 파일은 합치는 중에 "새로 추가할 파일"로 올라가 있어 -f 없이는 git rm 이 멈춘다
git rm -rqf --ignore-unmatch -- "${DEMO_ONLY[@]}"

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
