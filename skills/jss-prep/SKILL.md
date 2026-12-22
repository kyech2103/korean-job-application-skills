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

결정은 모델이, 수집·전개·검사는 스크립트가 한다. **본문 문장은 쓰지 않는다.** 스크립트 소스는 읽을 필요 없다(오류 메시지가 고칠 곳을 알려 준다).

`<SKILLS>`는 이 스킬들이 설치된 폴더, `JSS_HOME`은 개인 데이터 폴더(기본 `~/.jss`)다. 근거 은행이 없으면 README의 '설정'대로 먼저 만든다.

## 불변 규칙

1. **지어내지 않는다.** 지원자에 관한 것은 근거 은행(`EV#n`)이나 사용자 답변(`USER#n`)에만 있다. 감정·동기·대안·후회·타인 반응·빈도·습관·수치 추론 금지. 분량이나 품질 목표보다 우선한다.
2. **없으면 묻는다.** 문항이 요구하는데 근거가 없으면 `MISSING` → 사용자 질문. 감정·생각·한계를 묻는 문항은 거의 항상 해당한다. 답을 못 받으면 근거가 있는 다른 장면으로 바꾸거나 짧게 쓰기로 합의한다.
3. **인물상은 상향식.** 두 경험 이상에서 반복된 행동에서 뽑는다. 인재상 문구에서 거꾸로 만들지 않는다. **약점도 소스나 사용자 답변에 있는 것만** 쓴다.
4. **승인 전에는 `jss`로 넘어가지 않는다.**

레드라인: `config.json`의 `redlines`에 적힌 표현은 코드가 차단한다. 지원자가 "이건 사실이 아니다"라고 정한 것이므로 우회하지 않는다.

## 절차

### 1. 수집 — 명령 1번
```powershell
python "<SKILLS>\jss-prep\scripts\jss_collect.py" "<기업명>" --out "<scratch>\<기업명>"
```
문항·분량, 공고 이미지 경로, 원문 대조를 마친 근거 은행, 이전에 사용자가 확인해 준 사실이 한 번에 나온다. 이걸로 끝이며 소스 문서를 따로 열지 않는다.
- 문항 파일이 다른 곳에 있으면 `--prompts <파일>`, Google 문서를 직접 받았으면 `--source <이름>=<파일>`.
- `주의`에 내보내기 실패가 있으면 안내된 방법으로 최신본을 받아 1회 재실행. 며칠 이내 사본이고 받을 방법이 없으면 그 날짜를 사용자에게 알리고 진행한다.
- `[STALE]` 줄은 쓰지 않는다. 문항이 없으면 채팅에서 받고, 그동안 조사를 먼저 한다.

### 2. 공고 확인과 조사 — 한 턴에 병렬로
- 공고 이미지를 열어 담당업무·자격·우대·사업장·팀을 확인한다.
- `references/tracks.md`로 트랙을 **하나** 확정한다. 사업장이나 트랙이 불명확하면 추측하지 말고 질문 목록에 넣는다.
- `references/company_sites.md`에서 해당 기업 행만 grep한다.
- `search_web` 4~6건을 **한 번에** 보낸다: DART 사업의 내용(생산능력·가동률) / 사업장 제형·라인·인증 / 공식 인재상 / 최근 6~12개월 전문지(히트뉴스·바이오스펙테이터·약사공론·더바이오·의약뉴스). 공고에 해당할 때만 추가 2~3건: 무균·cGMP·수출(규제 현황), MES·LIMS(실제 시스템), 산업 이슈 문항(규제 동향).
- 확인된 사실만 `co`에 출처·날짜와 함께 등록한다. 주가·커뮤니티 소문·2년 지난 뉴스는 버린다. 행정처분·483은 비판 소재로 쓰지 않는다. 미확인 시스템은 언급하지 않는다.

### 3. 배분 결정
- **요구 분해**: 문항이 명시한 요소를 빠짐없이 `demand`에 적고 근거를 붙인다.
- **깊이 > 가짓수**: 1,000자 이하 = 경험 2개까지(주연 1개), 그 이상 = 3개까지. 문단 하나 = 요점 하나 + 장면 하나. 문항당 2~3문단(600자 이하는 1~2).
- **직접 만든 도구**: 문항당 1개, 전체 2개까지. `MFG_AX`만 전체 4개(1,000자 초과 문항은 2개). 비핵심 지원 도구이며 사내 시스템 대체나 GMP 원본 자동 수정으로 쓰지 않는다.
- **교육**: 직무와 직접 맞는 교육만 쓴다. 며칠짜리 교육은 한 구절 보조로만.
- **실험실 ↔ 현장**: 학부·교육의 배양·분석 경험을 실제 GMP 업무와 잇는다. 단, 교육을 상업 생산 경험으로 부풀리지 않는다.
- **읽는 사람 기준**: 면접관이 볼 것은 상황·판단·행동·결과다. 시약명·장비 모델명·전 공정 나열은 경력기술서 몫이다. 주연 장면만 풀고 조연은 한 구절로 줄인다.
- **나만 쓸 수 있는가**: 회사 사실만으로 된 문단 금지. 반드시 이 지원자의 경험과 묶는다.
- **분량 점검**: 근거 줄로 90%를 채우기 어려우면 지금 구체 정보(수치·단계·장애물)를 묻는다.

### 4. plan.json 작성 → 컴파일 — 명령 1번
`references/plan_format.md` 형식으로 `<scratch>\<기업명>\plan.json`을 쓰고:
```powershell
python "<SKILLS>\jss-prep\scripts\build_handoff.py" "<scratch>\<기업명>\plan.json" --collect "<scratch>\<기업명>\collect.json"
```
`[FAIL]`이면 지목된 칸만 고쳐 재실행한다. `MISSING` 오류를 근거 바꿔치기로 없애지 않는다. handoff를 손으로 고치지 말고 plan을 고친다.

### 5. 검토 요청 후 정지
채팅에는 짧게: ① 생성된 `_기획검토.md` 링크 ② 트랙·인물상 한 줄 ③ 문항별 요점·장면 표 ④ **확인 질문**(문항별로 묶어 짧고 구체적으로, 개수 제한 없음). ID만 단독으로 쓰지 않고 한글 제목을 먼저 쓴다. 서브에이전트로 실행 중이면 같은 내용을 호출자에게 돌려준다.

### 6. 답변 반영
1. 답을 `plan.user`에 **말 그대로** 넣고 `MISSING`을 `USER#n`으로 바꿔 재컴파일한다 → `READY_FOR_WRITER`.
2. `sources_dir`의 `confirmed_facts` 파일 끝에 `- [YYYY-MM-DD] <경험명> | <항목> | "<사용자 말 그대로>"`를 추가한다(없으면 생성, 기존 줄 수정 금지). 다음 회사부터 다시 묻지 않는다.
3. 승인받으면 `jss`로 넘긴다.

과거 자소서(`*_자기소개서_*.docx`)는 사실 근거로도 문체 본보기로도 쓰지 않는다.
