---
name: jss
description: >-
  Korean self-introduction letter (자기소개서/자소서) writer and Word (.docx)
  generator, Step 3 of the korean-resume-autofill -> jss-prep -> jss
  pipeline, tuned for pharma and
  biotech roles. Writes from an approved prep_handoff.json: free prose
  first, then a separate first-time reader reacts, the writer rewrites, and a
  separate fact checker compares every sentence with its source; a script
  blocks unsupported numbers, claims, symbols and overlong answers and builds
  the 맑은 고딕 .docx plus essays.json for ATS pasting. Use when writing,
  drafting, revising or evaluating Korean cover letters.
---

# jss — 자소서 작성 (파이프라인 3단계)

**쓰는 사람, 처음 읽는 사람, 사실을 확인하는 사람을 나눈다.** 쓰는 사람에게는 기획에서 정한 메모와 본인이 한 말만 준다. 경력 사실 문장을 보여 주면 그대로 옮겨 이력서가 된다. 사실 대조는 글이 다 된 뒤에 따로 한다.

`<SKILLS>`는 이 스킬들이 설치된 폴더, `JSS_HOME`은 개인 데이터 폴더(기본 `~/.jss`)다.

## 시작
- **handoff가 있으면** 그 파일만 쓴다. 조사와 소스 재확인은 하지 않는다. `NEEDS_CLARIFICATION`이면 먼저 사용자 답을 받는다.
- **없으면** `jss-prep`을 먼저 실행한다(수집 → plan → 승인).
- **글 평가만** 요청받으면 문항과 글만 읽고 문단마다 무슨 말로 읽히는지, 문항에 대한 답인지, 어디서 걸리는지 말한다. 파일을 만들지 않는다.

`[UPDATE]` 줄이 나오면 새 버전이 나온 것이다. 할 일을 마친 뒤 함께 나온 명령과 같이 한 줄로 알리고, 사용자가 시킬 때만 실행한다.

## 1. 쓰기: 명령 1번
```powershell
python "<SKILLS>\jss\scripts\write_essay.py" "<prep_handoff.json>" --work "<scratch>\<기업명>\essay"
```
**2문항 12분, 4문항 18분쯤 걸리고 고칠 곳이 많으면 25분까지 간다.** 끝날 때까지 기다리는 시간(명령 제한 시간, 알림 시간)을 1800초로 잡고, 진행 줄(`[03:12] 1-write1 (190초)`)이 뜸해도 중간에 끊지 않는다. 끊겼으면 같은 명령을 다시 실행한다. 끝난 단계는 건너뛴다.

초안 2개 → 처음 읽는 사람의 반응 → 다시 쓰기 → 새로 읽는 사람이 전후 중 나은 쪽 고르기(동시에 다시 쓴 글 문장별 사실 대조) → 틀린 문장이 있는 문항만 고치기 → 검사 → 고친 글 다시 읽기까지 한 번에 한다. 단계마다 새 대화라서 앞 단계의 의도를 모른다. 결과는 `<work>\draft.md`다.

- `완료` → 2로 간다. `아직 걸리는 곳`이 같이 나오면 먼저 본다. 메모에 없는 내용을 궁금해하는 것이면 글을 고치지 말고 `jss-prep`의 plan에서 그 칸을 채우거나 이야기를 바꿔 다시 컴파일하고 새 `--work`로 다시 쓴다. 근거에도 없으면 그대로 두되, `문항이 물었는데 답이 없다`는 본인만 답할 수 있으니 한 번 묻는다.
- `NEEDS_ANSWER` → 한도가 끝났거나 `agy`를 부를 수 없는 것이다. 출력된 `*.prompt.md`를 하나씩 읽고 거기 적힌 대로 답을 `*.answer.json`에 저장한 뒤 `--engine files`를 붙여 다시 실행한다. `완료`가 나올 때까지 되풀이한다. 서브에이전트를 쓸 수 있으면 `1-write`, `2-read`, `3-reread`, `4-audit`을 서로 다른 서브에이전트에게 맡긴다. 직접 해야 하면 프롬프트에 없는 내용(기획, 앞 단계의 생각)은 끌어오지 않는다.
- `사실 확인에서 남은 문제` → 근거가 모자란 것이다. **채우지 않는다.** 그 문장을 `draft.md`에서 지우거나 사용자에게 묻는다.

## 2. 넘기기 전에 직접 읽기
`draft.md`를 문항과 함께 처음 보는 사람처럼 읽는다.
- 문항이 물은 것에 첫 문장이 답하는가? 문단마다 "그래서 무슨 말이지?"가 남지 않는가?
- 그 직무 사람이 할 말인가? 다른 지원자가 베껴도 말이 되는 문장은 없는가?
- 문항끼리 같은 사람인가? 면접에서 바로 설명할 수 있는가?

걸리면 그 문단만 고친다. 글 전체를 다시 쓰지 않는다. 고친 문장 끝의 `{출처}`도 맞춘다: `{EV-01-01#2}` 근거 줄, `{USER#1}` 사용자 답변, `{CO-01}` 회사 사실, `{R}` 앞으로 하고 싶은 일이나 바로 앞 사실에서 나오는 생각. 여러 줄이면 `+`로 잇는다. 형식은 한 줄에 한 문장, 빈 줄은 문단 구분이다.

## 3. 검사하고 Word 만들기
```powershell
python "<SKILLS>\jss\scripts\validate_and_build_docx.py" "<work>\draft.md" --handoff "<prep_handoff.json>" --out "<저장 폴더>\<기업명>_<직무명>_자기소개서.docx"
```
- `[FAIL]`은 사실, 금지 표현, 기호, 분량처럼 프로그램이 확실히 아는 것만 나온다. 그 줄을 고친다. 출처 딱지만 바꿔 통과시키지 않는다.
- 통과는 "지어낸 게 없다"는 뜻이지 "잘 읽힌다"는 뜻이 아니다.
- 이미 있는 Word 파일은 제출본일 수 있어 자동으로 날짜를 붙여 저장한다. `<기업명>_essays.json`은 `draft.md` 옆에 생기며, 웹 칸에 넣을 글(`paste`)이 짧은 문단과 빈 줄로 나뉘어 들어 있고 글자 수는 이 글로 센다.

## 4. 칸에 넣기 (사용자가 입력까지 시켰을 때)
지원서 탭이 열려 있으면 `korean-resume-autofill`의 엔진으로 넣는다. 붙여넣기 코드나 줄바꿈을 새로 만들지 않는다.
```js
import * as kr from 'file:///<SKILLS>/korean-resume-autofill/scripts/krform.mjs';
const { task, page } = await kr.open({ match: '<주소 일부>' });
await kr.essays(page, { file: '<work>/<기업명>_essays.json', save: '임시저장' });
```
고친 글을 다시 넣을 때는 `draft.md`를 고치고 3번을 다시 돌린 뒤 `force: true`를 준다. 최종제출은 하지 않는다.

## 5. 전달
1. Word 링크
2. 문항별 본문(출처 표시 제외) + `공백 포함 N자 / 최대 M자`
3. **제출 전에 본인이 확인할 문장**: 검사기가 출력한 목록을 그대로 보여 준다.
4. **면접 꼬리질문**: 본문의 핵심 용어, 도구, 수치마다 2개(원리와 목적 / 한계와 본인 수행 범위).
