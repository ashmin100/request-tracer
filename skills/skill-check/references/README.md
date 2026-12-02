# references

`rules.yaml` 과 `recommend_snapshot.json` 은 분석기 파일의 사본이다. 여기서 고치지 않고
원본(`analyzer/tracer/skills/`)을 고친 뒤 저장소 루트에서 다시 복사한다.

```bash
cp analyzer/tracer/skills/{rules.yaml,recommend_snapshot.json} skills/skill-check/references/
```

`method.md` 는 이 스킬만 쓰는 검사 절차라 여기서 직접 고친다.
