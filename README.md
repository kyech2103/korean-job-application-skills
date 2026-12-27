# korean-job-application-skills

Antigravity CLI(`agy`)용 한국어 입사지원 스킬 3개입니다. 지원서 칸을 채우고, 자기소개서를 기획하고 써서, 사실을 확인한 뒤 Word 파일로 만듭니다.

| 순서 | 스킬 | 하는 일 |
|---|---|---|
| 1 | `korean-resume-autofill` | 마스터 시트의 정보를 온라인 지원서에 입력하고 임시저장, 자소서 문항 수집, 완성된 자소서 자동 붙여넣기(`kr.essays`) |
| 2 | `jss-prep` | 어떤 사람으로 보일지, 문항마다 뭐라고 대답할지 정하고, 근거가 없으면 사용자에게 질문 |
| 3 | `jss` | 초안 작성, 처음 읽는 사람 반응, 병렬 재읽기·문장별 증분 사실 대조, 문단/줄바꿈 계산 후 `.docx`·`essays.json` 생성 |

결정은 AI 모델이 하고, 수집·폼 조작·검사는 스크립트가 합니다.

```mermaid
flowchart TD
    A["1. korean-resume-autofill<br/>이력서 자동 입력 · 문항 수집"] --> B["2. jss-prep<br/>인물상 · 문항별 기획 (handoff)"]
    B --> C["3. jss (write_essay.py)<br/>초안 2개 → 독자 반응 → 수정"]
    C --> D["병렬 처리<br/>새 독자 비교 + 문장별 사실 대조"]
    D --> E["검사 · Word · essays.json<br/>줄바꿈 · 바이트 분량 포함"]
    E --> F["kr.essays<br/>문항 매칭 · 되읽기 검증 · 임시저장"]
```

## 자소서를 쓰는 방식

경력 문장을 보여 주고 쓰게 하면 그 문장을 그대로 옮겨 이력서 같은 글이 됩니다. 그래서 역할을 나눕니다. 역할마다 새 대화로 실행합니다.

1. **쓰는 사람**은 기획 메모(상황, 판단, 행동, 결과)와 본인이 한 말만 봅니다. 경력 문장은 보지 않습니다.
2. **처음 읽는 사람**은 기획을 모른 채 문항과 글만 읽고, 무슨 말로 읽혔는지와 어디서 걸렸는지 적습니다.
3. 쓰는 사람이 그 반응을 보고 다시 쓰면, 새로 읽는 사람이 전후 가운데 나은 쪽을 고르는 **동시에** 문장별 사실 대조가 병렬로 돕니다. 바이트 제한(`bytes_euckr`/`bytes_utf8`)도 글자 수로 환산해 안내합니다.
4. **사실을 확인하는 사람**이 문장마다 경력 자료와 대조하고, 틀린 문장이 있는 문항만 고쳐 바뀐 문장(과 직전 문장이 바뀐 뒤 문장)만 다시 확인합니다. 완성본은 `validate_and_build_docx.py`가 짧은 문단·빈 줄 기준(`paste`)으로 줄바꿈까지 계산해 `essays.json`과 `.docx`에 담고, `kr.essays()`가 문항 문구로 칸을 찾아 되읽기 검증 후 임시저장합니다.

"왜 그랬는지", "왜 지원하는지"는 경력 자료에 없습니다. 한 번 답한 말을 파일에 쌓아 두고 다시 쓰며, 없으면 지어내지 않고 묻습니다.

## 지키는 것

- **최종제출을 누르지 않습니다.** 임시저장까지만 합니다. 제출은 직접 확인하고 하세요.
- **이미 채워진 칸은 덮어쓰지 않고**, 입력한 값은 다시 읽어 확인합니다.
- **지어낸 내용을 막습니다.** 모든 문장에 출처를 달고, 소스에 없는 숫자나 감정, 금지한 표현, 출처 없는 경험이 있으면 Word 파일을 만들지 않습니다.
- **완벽하지는 않습니다.** 사실 대조는 AI가, 숫자와 금지 표현은 코드가 보지만 교묘한 과장은 놓칠 수 있습니다. 검사기가 출력하는 "제출 전에 본인이 확인할 문장"을 직접 확인하세요.

## 준비물

- Python 3.10 이상 (외부 패키지 없음)
- 스킬을 지원하는 AI 에이전트. Antigravity CLI 기준으로 작성했습니다. 자소서 한 편에 모델을 4~11번 부릅니다. `agy`를 못 쓰거나 한도가 끝나면 `--engine files`로 프롬프트를 파일로 뽑아 다른 모델에 맡길 수 있습니다.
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
| `confirmed_facts` | 본인이 한 말을 쌓아 두는 파일. 한 줄 형식은 `- [날짜] 경험 \| 항목 \| "말 그대로"`이고, 다음 회사 때 다시 묻지 않습니다 |
| `redlines` | 절대 쓰면 안 되는 표현(정규식)과 이유 |
| `gdocs`, `gdocs_cmd` | 선택. `{"이름.md": "문서 ID"}` |

지원서에 넣을 정보는 [examples/master_sheet.md](examples/master_sheet.md) 형식으로 따로 만듭니다. 비밀번호나 주민등록번호는 적지 마세요.

## 사용

에이전트에 `/korean-resume-autofill`, `/jss-prep <기업명>`, `/jss` 순서로 요청합니다. 스크립트만 따로 돌려 볼 수도 있습니다. 아래 예시는 모델을 부르지 않고 이미 쓴 초안을 검사합니다.

```powershell
$env:JSS_HOME = "examples\jss_home"
python skills\jss-prep\scripts\jss_collect.py 예시바이오 --out out
python skills\jss-prep\scripts\build_handoff.py examples\plan.json --collect out\collect.json --out out\예시바이오_prep_handoff.json
Copy-Item examples\draft.md out\
python skills\jss\scripts\validate_and_build_docx.py out\draft.md --handoff out\예시바이오_prep_handoff.json --out out\자기소개서.docx
```

글까지 쓰게 하려면 `python skills\jss\scripts\write_essay.py out\예시바이오_prep_handoff.json --work out\essay`를 실행합니다.

## 새 버전 알림

`master_to_profile.py`, `jss_collect.py`, `write_essay.py`를 실행하면 하루 한 번 GitHub에 새 정식 버전이 있는지 묻고, 있으면 `[UPDATE]` 줄로 알려 줍니다. 저절로 바뀌지는 않습니다. 받으려면 함께 나온 명령을 실행합니다.

```powershell
python "$HOME\.gemini\config\skills\jss-prep\scripts\updates.py"
```

- 직접 고친 코드가 있으면 아무것도 바꾸지 않고 멈춥니다. 직접 고친 문서는 그대로 두고 새 내용을 옆에 `.new` 파일로 넣습니다.
- 개인 자료(`~/.jss`)는 건드리지 않습니다. `tracks.md`에 직접 추가한 직무 규칙도 그대로 남습니다.
- GitHub에는 버전 번호만 묻고 질문이나 개인 자료는 보내지 않습니다. 끄려면 환경 변수 `NO_UPDATE_NOTIFIER=1`을 설정합니다.
- **v1.0.0 전에 설치했다면** 알림 기능이 없으므로, 저장소를 새로 받아 설치를 한 번 다시 해야 합니다.

새 버전을 낼 때는 `updates.py`의 `VERSION`을 올려 푸시한 뒤, 같은 숫자의 태그(예: `v1.1.0`)로 GitHub Release를 만듭니다. Release를 만들어야 알림이 갑니다.

## 확인한 범위

- 가상 예시로 수집부터 Word 생성까지, 그리고 지어낸 숫자·감정·금지 표현이 막히는지, 쓰는 사람에게 경력 문장이 가지 않는지 시험합니다: `python -m unittest discover tests`
- 대역 모델로 병렬 재읽기·문장별 증분 사실 대조·재시도/429 차단·바이트 분량 계산을 시험합니다: `python tests/test_write_essay.py`
- 모의 DOM으로 `krform.mjs` 폼 입력 및 `kr.essays()`(문항 매칭, `formatted_text`, 빈 글 차단, 짧은 헤더, 날짜 오탐 방지)를 시험합니다: `node tests/test_krform.mjs`
- 글쓰기 단계는 `--engine files`로 다른 모델에 맡겨 확인했습니다. **이 버전의 글쓰기를 `agy`로 끝까지 돌려 본 적은 아직 없습니다.**
- 지원서 입력은 Midas IT(`*.recruiter.co.kr`) 형식을 흉내 낸 모의 폼에서 확인했습니다. **이 버전으로 실제 채용 사이트에 넣어 본 적은 아직 없습니다.** 사이트가 바뀌면 동작하지 않을 수 있습니다.
- 다른 채용 사이트는 화면을 훑은 결과를 보고 모델이 칸을 맞춥니다.
- 직무 규칙([tracks.md](skills/jss-prep/references/tracks.md))은 제약·바이오 기준입니다. 다른 업종은 직접 추가해야 합니다.

채용 사이트의 이용약관과 지원 기업의 AI 사용 방침은 직접 확인하세요. Google, Midas IT 등과 무관한 개인 프로젝트입니다.

## 라이선스

[Apache License 2.0](LICENSE)
