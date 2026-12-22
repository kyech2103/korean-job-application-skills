# korean-job-application-skills

Antigravity CLI(`agy`)용 한국어 입사지원 스킬 3개입니다. 지원서 칸을 채우고, 자기소개서를 기획하고, 출처가 달린 초안을 검사해 Word 파일로 만듭니다.

| 순서 | 스킬 | 하는 일 |
|---|---|---|
| 1 | `korean-resume-autofill` | 마스터 시트의 정보를 온라인 지원서에 입력하고 임시저장, 자소서 문항 수집 |
| 2 | `jss-prep` | 문항이 요구하는 요소마다 근거를 붙이고, 근거가 없으면 사용자에게 질문 |
| 3 | `jss` | 한 줄에 한 문장씩 출처를 달아 작성, 검사 통과 후 `.docx` 생성 |

결정은 AI 모델이 하고, 수집·폼 조작·검사는 스크립트가 합니다.

## 지키는 것

- **최종제출을 누르지 않습니다.** 임시저장까지만 합니다. 제출은 직접 확인하고 하세요.
- **이미 채워진 칸은 덮어쓰지 않고**, 입력한 값은 다시 읽어 확인합니다.
- **지어낸 내용을 막습니다.** 모든 문장에 출처를 달게 하고, 소스에 없는 숫자, 근거 없는 감정·습관·동기, 답하지 않은 문항 요소를 찾으면 Word 파일을 만들지 않습니다.
- **완벽하지는 않습니다.** 검사는 단어와 숫자를 대조하는 방식이라 교묘한 과장은 놓칠 수 있습니다. 검사기가 출력하는 "소스 밖 문장" 목록을 제출 전에 직접 확인하세요.

## 준비물

- Python 3.10 이상 (외부 패키지 없음)
- 스킬을 지원하는 AI 에이전트. Antigravity CLI 기준으로 작성했습니다.
- 지원서 자동 입력에만: `ego-browser`(ego lite). `krform.mjs`는 이 브라우저의 API를 씁니다.
- 선택: Google 문서를 바로 내보내는 `gdocs` CLI. 로컬 파일만 쓰면 필요 없습니다.

## 설치

```powershell
git clone https://github.com/kyech2103/korean-job-application-skills
cd korean-job-application-skills
Copy-Item -Recurse skills\* "$HOME\.gemini\config\skills\"
Copy-Item -Recurse examples\jss_home "$HOME\.jss"
```

세 스킬은 같은 폴더에 나란히 있어야 합니다. 이름이 같은 스킬이나 `~/.jss`가 이미 있으면 먼저 백업하세요. 문서의 `<SKILLS>`는 스킬을 설치한 폴더를 뜻합니다.

## 설정

개인 정보는 전부 `~/.jss`에 두고 이 저장소에는 넣지 않습니다. 위치는 환경변수 `JSS_HOME`으로 바꿀 수 있습니다. 복사한 예시는 가상 인물이므로 본인 내용으로 바꿉니다.

| 파일 | 내용 |
|---|---|
| `config.json` | 아래 표의 설정 |
| `sources/` | 경력 정리 문서(`.docx`, `.md`, `.txt`) |
| `evidence_bank.json` | 자소서에 쓸 사실 목록. `quote`는 소스 문서의 문장과 같아야 하며 실행할 때마다 대조합니다 |
| `postings/<기업명>/` | 공고 이미지와 `자소서_문항.txt` |

| `config.json` 항목 | 뜻 |
|---|---|
| `postings_dir`, `sources_dir` | 폴더 위치. 상대 경로는 `~/.jss` 기준 |
| `sources` | 읽을 소스 파일 이름 |
| `confirmed_facts` | 질문에 답한 사실을 쌓아 두는 파일. 다음 회사 때 다시 묻지 않습니다 |
| `redlines` | 절대 쓰면 안 되는 표현(정규식)과 이유 |
| `source_aliases` | 경험별 별칭. 한 문단에 여러 경험이 섞였는지 볼 때 씁니다 |
| `dx_tool_markers` | 직접 만든 도구 이름(정규식). 도구 나열을 막습니다 |
| `gdocs`, `gdocs_cmd` | 선택. `{"이름.md": "문서 ID"}` |

지원서에 넣을 정보는 [examples/master_sheet.md](examples/master_sheet.md) 형식으로 따로 만듭니다. 비밀번호나 주민등록번호는 적지 마세요.

## 사용

에이전트에 `/korean-resume-autofill`, `/jss-prep <기업명>`, `/jss` 순서로 요청합니다. 스크립트만 따로 돌려 볼 수도 있습니다.

```powershell
$env:JSS_HOME = "examples\jss_home"
python skills\jss-prep\scripts\jss_collect.py 예시바이오 --out out
python skills\jss-prep\scripts\build_handoff.py examples\plan.json --collect out\collect.json --out out\예시바이오_prep_handoff.json
Copy-Item examples\draft.md out\
python skills\jss\scripts\validate_and_build_docx.py out\draft.md --handoff out\예시바이오_prep_handoff.json --out out\자기소개서.docx
```

## 확인한 범위

- 가상 예시로 수집부터 Word 생성까지, 그리고 지어낸 숫자·감정·금지 표현이 막히는지 시험합니다: `python -m unittest discover tests`
- 지원서 입력은 Midas IT(`*.recruiter.co.kr`) 형식을 흉내 낸 모의 폼에서 확인했습니다. **이 버전으로 실제 채용 사이트에 넣어 본 적은 아직 없습니다.** 사이트가 바뀌면 동작하지 않을 수 있습니다.
- 다른 채용 사이트는 화면을 훑은 결과를 보고 모델이 칸을 맞춥니다.
- 직무 규칙([tracks.md](skills/jss-prep/references/tracks.md))은 제약·바이오 기준입니다. 다른 업종은 직접 추가해야 합니다.

채용 사이트의 이용약관과 지원 기업의 AI 사용 방침은 직접 확인하세요. Google, Midas IT 등과 무관한 개인 프로젝트입니다.

## 라이선스

[Apache License 2.0](LICENSE)
