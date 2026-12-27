---
name: korean-resume-autofill
description: >-
  Automates filling out Korean job application and resume forms in ego-browser
  using the user's master resume sheet (a Markdown file), excluding
  cover letters and final submission. Ships a tested form engine (compact scan,
  read-back verified fill, save-dialog handling, Midas IT preset) so no form code
  is written per run. Use when the user asks to fill out an online job
  application/resume (입사지원서, 이력서 작성, 채용 지원서 자동 입력) in a browser,
  save as draft (임시저장), or collect cover letter prompts.
---

# Korean Resume Autofill

폼 조작 코드는 이미 `scripts/krform.mjs`에 있다. **클릭·입력·모달·스캔 함수를 새로 쓰지 말고** 짧은 라운드 파일에서 불러 쓴다. `<SKILLS>`는 이 스킬들이 설치된 폴더다.

## 불변 규칙
- **최종제출 금지.** `임시저장`까지만. 자기소개서 칸은 비워 두고, 완성된 글을 넣어 달라고 하면 `kr.essays`(5번)로만 넣는다.
- 이미 채워진 값(지원분야·희망연봉·주소·연락처·사진 등)은 덮어쓰지 않는다. 엔진이 `KEEP`으로 알린다. `force:true`는 이번 실행에서 내가 잘못 넣은 값을 고칠 때만.
- 원문 블록은 `profile.json`에서 그대로 넣는다. 손으로 옮겨 적거나 줄이지 않는다. 길이 초과·정보 없음(`ASK`)은 사용자에게 묻는다.
- 로그인·본인인증·CAPTCHA는 우회하지 않는다. `await task.handOff()` 후 할 일을 알리고, 완료되면 `takeOverTaskSpace()`.

`[UPDATE]` 줄이 나오면 새 버전이 나온 것이다. 할 일을 마친 뒤 함께 나온 명령과 같이 한 줄로 알리고, 사용자가 시킬 때만 실행한다.

## 1. 준비 (한 턴에 병렬로)
```powershell
python "<SKILLS>\korean-resume-autofill\scripts\master_to_profile.py" "<마스터 시트.md>" --out "<scratch>\profile.json"
```
- 대화에서 처음이면 `ego-browser skill`도 함께 실행한다.
- 시트 양식은 저장소의 `examples/master_sheet.md`. 온라인 문서로 관리하면 Markdown으로 내보내 쓴다. `[FAIL]`이면 시트 구조가 바뀐 것이니 지목된 항목만 시트에서 확인한다.

## 2. 단계별 입력 — 단계당 라운드 1개
라운드 파일은 `<scratch>/ego/round-NN.mjs`, 실행은 `ego-browser nodejs -e "await import('file:///<경로>')"`.

### Midas IT (`*.recruiter.co.kr`) — 전 단계를 한 라운드로
```js
import * as kr from 'file:///<SKILLS>/korean-resume-autofill/scripts/krform.mjs';
const P = await kr.loadProfile('<scratch>/profile.json');
const { task, page } = await kr.open({ match: 'recruiter.co.kr' });
for (let i = 0; i < 4; i++) {                       // 기본정보 → 학력/경력 → 어학/자격 …
  const r = await kr.midasStep(page, P);            // 입력 → 되읽기 → 필수칸 점검 → 저장·이동
  if (r.ybm || !r.moved) { await kr.scan(page, { file: '<scratch>/scan.json' }); break; }
  if (await page.evaluate(() => !!document.querySelector('textarea[name^="introduction"]'))) {
    await kr.prompts(page, { file: '<scratch>/자소서_문항.txt', company: '<기업명>', role: '<직무명>' }); break;
  }
}
```
- 멈추면 출력의 `FAIL`·`ASK`·`MISSING`만 처리하고 같은 라운드를 다시 돌린다. 이미 들어간 칸은 건너뛴다.
- 프리셋에 없는 칸은 `midasStep(page, P, { extra: [...] })`에 아래 연산을 추가한다.
- `ybm: true`: 토익스피킹 팝업이 열린 상태. 그 탭을 확인해 로그인돼 있으면 점수 선택까지 마치고, 로그인·인증을 요구하면 `handOff()`. 끝나면 라운드를 다시 돌린다.

### 그 외 ATS (사람인·잡코리아·그리팅·SK·자체 사이트)
1. `await kr.scan(page, { file: '<scratch>/scan.json' })` — 칸마다 한 줄. 목록이 긴 select는 파일에만 있다.
2. 화면의 칸을 프로필에 대응시켜 **한 번에** 넣고, 같은 라운드에서 저장 후 다음 단계까지 스캔한다.
```js
const u = P.university, c = P.careers[0];
await kr.fill(page, [
  { t: 'radio',  f: 'eduDaytimeYN', v: u.day },              // 값 또는 라벨
  { t: 'select', f: 'k31', v: u.region },                    // 스캔의 k번호(같은 name이 반복될 때)
  { t: 'text',   f: 'eduFromDate', v: u.start, date: true }, // 형식은 칸에 맞춰 자동 변환
  { t: 'search', f: 'k33', v: u.name },                      // 검색 후 정확히 일치하는 항목만 선택
  { t: 'row',    base: 'career[0].company', next: 'career[1].company' },
  { t: 'text',   f: 'carDescription', v: c.summary },
]);
await kr.missing(page); await kr.press(page, '임시저장'); await kr.scan(page, { file: '<scratch>/scan2.json' });
```
옵션: `opt:true`(칸이 없거나 비활성이면 생략), `zeroIfRequired:true`(교육시간 필수칸 0), `pick`(검색어와 고를 이름이 다를 때), `{t:'wait', v:300}`.

폴백: 경력별 요약 칸이 없으면 `P.careerMerged`. 활동에 기관 칸이 없으면 역할에 `<기관명> <역할>`. 교육시간은 선택칸이면 비움, 필수면 0. 첨부 칸은 사용자가 알려 준 파일만 `page.setInputFiles()`로 올린다.

## 3. 문항 수집과 보고
1. 자기소개서 단계에서 `kr.prompts(...)`. `.fields.json`에는 칸 선택자와 분량이 남는다. 문항 문구가 어색하면 그 파일의 `raw`와 대조해 고친다.
2. **별도 마지막 라운드**: `await task.finish({ keep: [page.label] })` — 탭은 열어 둔다.
3. 보고: 단계별 결과 / 폴백·`KEEP`·`ASK` 항목 / 문항 전문과 분량.

## 4. 문항 파일 보관 (첫 임시저장 성공 후 1회만)
`자소서_문항.txt`를 `JSS_HOME/config.json`의 `postings_dir` 아래 `<기업명>` 폴더에 복사한다. `(주)`·`주식회사`는 뺀 이름으로 찾고, 폴더가 없으면 생략하며, 이미 있는 파일은 덮어쓰지 않는다.

## 5. 자소서 넣기 (사용자가 시킬 때만)
```js
await kr.essays(page, { file: '<work>/<기업명>_essays.json', save: '임시저장' });
```
문항 문구로 칸을 찾아 소제목·짧은 문단·빈 줄 그대로 넣고, 되읽어 글자까지 맞는지와 화면 글자 수를 본다. 모두 맞을 때만 저장한다.
- `칸에 다른 글이 있음`: 내가 전에 넣은 글이면 `force: true`, 사용자가 쓴 글이면 먼저 묻는다.
- `문항 칸을 못 찾음`: `map: { 1: '<name 또는 id>' }`.
- 사용자가 줄바꿈이 이상하다고 하면 코드를 새로 쓰지 말고 `essays.json`의 `paste`를 고쳐 `force: true`로 다시 넣는다.
