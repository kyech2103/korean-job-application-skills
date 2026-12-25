---
name: jss-prep
description: >-
  Plans Korean pharmaceutical and biotech cover letters (자소서 사전 기획) as Step 2
  of the korean-resume-autofill -> jss-prep -> jss pipeline.
  Collects prompts (자소서_문항.txt), the job posting image and source-verified
  experience facts in one command, locks one job track (DS_OP/DS_ENG,
  MFG_AX, MICRO_QC_STERILE/SOLID, CHEM_QC, QA, GENERAL), researches the company site and
  team, maps every element each prompt demands to an attested fact or a question for
  the user, and compiles a short plan into a validated prep_handoff.json plus a
  review brief. Use when planning cover letter strategy after korean-resume-autofill
  or given a company/role name. Do NOT use when prep_handoff.json is already
  approved for prose drafting (route to jss instead).
---

# jss-prep — 자소서 기획 (파이프라인 2단계)

**여기서 정한 것이 글이 된다.** 작성기는 경력 사실 목록을 보지 않는다. 이 단계에서 만든 메모(이 사람은 누구인가, 문항에 뭐라고 대답하는가, 무슨 일이 있었고 왜 그렇게 했는가)와 본인이 한 말만 보고 쓴다. 본문 문장은 쓰지 않는다. 스크립트 소스는 읽을 필요 없다.

`<SKILLS>`는 이 스킬들이 설치된 폴더, `JSS_HOME`은 개인 데이터 폴더(기본 `~/.jss`)다. 근거 은행이 없으면 README의 '설정'대로 먼저 만든다.

## 불변 규칙
1. **지어내지 않는다.** 지원자에 관한 것은 근거 은행(`EV-xx-yy#n`)과 본인이 한 말(`USER#n`)에만 있다. 하지 않은 일, 느끼지 않은 감정, 없던 이유를 넣으면 다른 문항과 앞뒤가 안 맞기 시작한다.
2. **본인이 한 말부터 찾는다.** 이유, 하고 싶은 일, 느낀 점은 경력 자료에 없다. 수집 결과의 `본인이 전에 한 말`에서 먼저 찾고, 거기에도 없고 그것 없이는 문항에 답할 수 없을 때만 `MISSING`으로 두고 묻는다. 한 번 받은 답은 저장해 다시 묻지 않는다.
3. **승인 전에는 `jss`로 넘어가지 않는다.**

`config.json`의 `redlines`는 지원자가 "이건 사실이 아니다"라고 정한 것이라 코드가 막는다. 우회하지 않는다.

`[UPDATE]` 줄이 나오면 새 버전이 나온 것이다. 할 일을 마친 뒤 함께 나온 명령과 같이 한 줄로 알리고, 사용자가 시킬 때만 실행한다.

## 절차

### 1. 수집: 명령 1번
```powershell
python "<SKILLS>\jss-prep\scripts\jss_collect.py" "<기업명>" --out "<scratch>\<기업명>"
```
문항과 분량, 공고 이미지 경로, 근거 은행, 본인이 전에 한 말이 한 번에 나온다. 소스 문서를 따로 열지 않는다.
- 문항 파일이 다른 곳에 있으면 `--prompts <파일>`, Google 문서를 직접 받았으면 `--source <이름>=<파일>`.
- `주의`에 내보내기 실패가 있으면 안내대로 최신본을 받아 한 번 다시 실행한다. 며칠 안 된 사본이면 날짜를 알리고 진행한다.
- `[STALE]` 줄은 쓰지 않는다. 문항이 없으면 채팅에서 받는다.

### 2. 공고 확인과 조사: 한 턴에 병렬로
- 공고 이미지에서 담당업무, 자격, 우대, 사업장, 팀을 확인하고 담당업무를 `duties`에 원문대로 옮긴다. 공고가 없으면 비운다.
- `references/tracks.md`로 트랙을 하나 정한다. `references/company_sites.md`에서는 해당 기업 행만 grep한다.
- `search_web` 3~4건을 한 번에 보내 그 사업장이 무엇을 만드는지, 이 팀이 무슨 일을 하는지 확인한다. 확인한 것만 `co`에 출처와 날짜를 붙여 적는다. 매출, 점유율, 인재상 문구처럼 누구나 옮겨 적는 말은 본문 근거로 쓰지 않는다.

### 3. 결정: 이 순서로
1. **이 사람은 누구인가 (`person`)**: 근거 은행을 훑어 서로 다른 경험에서 되풀이된 행동을 찾아 한 줄로 적는다. 다 읽은 면접관의 머릿속에 이 한 줄이 남아야 한다. 회사 인재상에서 거꾸로 만들지 않는다.
2. **문항에 뭐라고 대답하는가 (`answer`)**: 면접관이 말로 물었다고 생각하고 한두 문장으로 답한다. 소재 이름이 아니라 하고 싶은 말이다. 문항이 요구한 것을 하나도 빼지 않는다.
3. **무엇으로 보여 주는가 (`story`)**: 그 대답을 믿게 하는 경험을 고른다. 직무 역량은 학교와 교육 경험에서, 일하는 모습은 사회 경험에서 먼저 찾는다. 주로 할 이야기는 상황, 판단, 행동, 결과로 풀고 나머지는 `support`로 짧게 지나간다. 다 넣으려 하면 나열이 된다.
4. **이어 읽어 본다**: 문항끼리 어긋나지 않는가? 옮긴 이유가 이번 지원과 반대로 읽히지 않는가? 이 자리에서 하는 일과 맞는 말인가? 메모만 보고 "그래서 왜?"가 남으면 그 칸을 채우거나 이야기를 바꾼다.

메모는 쉬운 말로 쓰되, 읽는 사람이 바로 되물을 이름(어떤 시험이었는지, 어느 회사 일이었는지)은 남긴다. `MFG_AX`가 아니면 직접 만든 도구는 불편을 어떻게 해결했는지로만 말하고 보안이나 기능 설명은 넣지 않는다.

### 4. plan.json 작성과 컴파일: 명령 1번
`references/plan_format.md` 형식으로 `<scratch>\<기업명>\plan.json`을 쓰고:
```powershell
python "<SKILLS>\jss-prep\scripts\build_handoff.py" "<scratch>\<기업명>\plan.json" --collect "<scratch>\<기업명>\collect.json"
```
`[FAIL]`이면 지목된 칸만 고쳐 다시 실행한다. `MISSING`을 다른 근거로 바꿔치기해 없애지 않는다. handoff를 손으로 고치지 않고 plan을 고친다.

### 5. 검토 요청 후 정지
`_기획검토.md` 링크와 함께 채팅에는 짧게: 남을 사람 한 줄, 문항마다 할 대답과 이야기, 확인 질문(있을 때만). 질문은 말로 편하게 답할 수 있게 쓴다. 서브에이전트로 실행 중이면 같은 내용을 호출자에게 돌려준다.

### 6. 답변 반영
`sources_dir`의 `confirmed_facts` 파일(기본 `경험_사용자확인_사실.md`, 없으면 만든다) 끝에 `- [YYYY-MM-DD] <경험명> | <항목> | "<말 그대로>"`를 추가하고(기존 줄은 고치지 않는다) 1번 명령을 다시 실행하면 `USER#n` 번호가 붙는다. plan의 `MISSING`을 그 번호로 바꿔 다시 컴파일한다. 사용자가 자소서에 쓰지 말라고 했거나 털어놓듯 한 말은 저장하지 않는다. 승인받으면 `jss`로 넘긴다.

과거 자소서(`*_자기소개서_*.docx`)는 사실 근거로도 문체 본보기로도 쓰지 않는다.
