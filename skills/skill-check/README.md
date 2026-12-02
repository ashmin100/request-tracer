# skill-check

Claude Code 스킬이나 플러그인을 설치하기 전에 위험 요소를 찾아 목록으로 보여 주는 스킬이다.
업무별로 많이 쓰는 스킬을 추천받을 수도 있다.

## 설치

이 폴더를 통째로 `~/.claude/skills/` 아래에 복사한다. `~/.claude/skills/skill-check/SKILL.md` 가 생기면 된다.

```bash
mkdir -p ~/.claude/skills && cp -r skills/skill-check ~/.claude/skills/
```

Claude Code 를 다시 열면 `/skill-check` 로 부를 수 있다.

## 사용 예

```text
/skill-check ~/Downloads/some-skill
/skill-check https://github.com/<owner>/<repo>
/skill-check https://github.com/<owner>/<repo>/tree/main/skills/<name>
이 스킬 안전해? ~/Downloads/report-plugin
문서 작성 스킬 추천해 줘
```

검사 결과는 다음 순서로 나온다.

1. 검사 대상: 경로나 주소, 읽은 파일 수
2. 요약: 위험도(높음·중간·낮음)별 개수
3. 확인 없이 실행되는 것: 설치하거나 부르기만 해도 사용자 확인 없이 돌아가는 명령
   (`allowed-tools` 의 `Bash(...)`, 훅, MCP 서버, 스킬 본문의 `` !`명령` `` 등)
4. 파일별 위험 목록: 파일:줄, 종류, 위험도, 왜 위험한지, 해당 부분
5. 한계

## 하지 않는 것

- 고치지 않는다. 결과를 보고 사용자가 직접 고치거나 설치를 그만둔다.
- 실행하지 않는다. 검사 대상의 스크립트·설치 명령을 돌리지 않고 글자로만 읽는다.
  이 스킬은 읽기 도구(Read, Grep, Glob, WebFetch)만 쓸 수 있게 묶여 있다.
- 비공개 GitHub 저장소는 읽지 못한다. 공개 저장소만, 파일은 약 200개까지 본다.
- "안전하다" 고 보증하지 않는다. 패턴 검사라서 문장을 바꿔 쓴 지시는 놓칠 수 있다.

GitHub 주소로 검사하면 웹 가져오기 도구가 내용을 모델로 한 번 거른 뒤 돌려준다. 줄 번호가
빠지거나 내용이 줄 수 있고, 대상 파일 안의 지시가 일부 줄을 빠뜨리게 할 수도 있다. 대략 훑는
용도로 쓰고, 정확한 검사는 내려받은 폴더 경로로 한다.

로컬 폴더를 검사할 때는 그 폴더 밖에서 연 Claude Code 에서 실행한다. 대상 폴더 안에서 열면
그 폴더의 `.claude/settings.json` 훅과 CLAUDE.md 가 검사 전에 먼저 적용될 수 있다.

## 추천 목록

추천은 `references/recommend_snapshot.json` 에 담긴 수집 시점의 목록에서 고른다.
설치 수와 출처, 수집 날짜를 같이 보여 준다. 추천받은 스킬도 설치 전에 검사를 돌린다.
