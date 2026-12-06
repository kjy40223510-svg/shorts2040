# shorts2040 — 2040 타깃 데일리 20초 쇼츠 자동화

20~40대 직장인·신혼부부·사회초년생을 겨냥한 세로 쇼츠를 매일 만든다. 단계는 소재 수집 → 대본 → 음성·배경 → 편집 → 유튜브 업로드 순서다.

## 구조

```
shorts2040/
├─ main.py             통합 실행 (단계별 로그, 실패 알림, --dry-run)
├─ collector.py        1. 소재 수집: topics.json 대기열 → 구글 뉴스 RSS (테마 5개 날짜 순환)
├─ scriptwriter.py     2. Claude API 대본 JSON 생성 + 검증 (글자 수, 팩트에 없는 숫자)
├─ asset_generator.py  3. TTS(단어 타이밍 포함, 20초 자동 맞춤) + 배경(Pexels / 그라데이션)
├─ sound_design.py     3. BGM 합성 + 효과음 6종 + 음성 덕킹 믹스
├─ video_editor.py     4. 1080x1920 프레임 애니메이션 편집 (상단 제목 패널, 진행바, 핵심 카드, 싱크 자막)
├─ uploader.py         5. YouTube Data API v3 업로드 (기본 private)
├─ config.py           .env, ffmpeg·폰트 자동 감지
├─ topics.json         검증된 팩트가 있는 주제 대기열 (+ API 키 없을 때 쓰는 대본)
├─ history.json        업로드한 주제 기록 (중복 방지, 실행 중 생성)
├─ run_daily.bat       Windows 작업 스케줄러용
└─ .github/workflows/daily_shorts.yml
```

출력은 `output/<날짜>_<제목>/`에 `short.mp4`, `preview.png`, `script.json`(대본, 팩트, 출처), `upload.json` 순으로 쌓인다.

## 빠른 시작

```powershell
cd C:\Users\ddb72\Downloads\shorts2040
pip install -r requirements.txt
copy .env.example .env          # 키 입력 (없어도 dry-run 가능)
python main.py --dry-run        # 업로드 없이 영상만 생성
```

- **API 키가 없을 때:** `topics.json`에 사람이 써 둔 대본으로 만든다. 지금은 월세 세액공제 1개뿐이다.
- **`ANTHROPIC_API_KEY`가 있을 때:** Claude(`claude-opus-5-5`)가 대본을 쓴다.
- **dry-run과 중복 방지:** dry-run 결과는 history.json에 남기지 않는다. 그래서 dry-run을 반복하면 같은 주제가 다시 나온다.

옵션은 `--theme "부동산·청약 분석"`, `--topic-id rent-tax-credit`, `--offline`(API 키 무시), `--no-bgm`, `--privacy unlisted`가 있다.

## 사실성 장치 (어그로와 별개로 지키는 선)

- **사용 가능한 정보:** 대본은 수집된 팩트 안의 금액, 비율, 날짜, 조건만 쓴다.
- **숫자 검사:** 나레이션, 자막, 제목, 설명에 나온 숫자가 팩트에 없으면 다시 생성한다. 두 번 실패하면 중단한다.
- **팩트 부족:** RSS 헤드라인만으로 부족하면 모델이 `insufficient_facts`를 반환하고, 다음 소재로 넘어간다(최대 3회).
- **과장 표현:** '100%·무조건' 같은 과장은 상단 배너에만 허용한다. 고정댓글도 질문만 쓰고 지어낸 경험담은 금지한다.
- **topics.json:** 직접 확인한 내용만 적고 `sources`, `verified_at`을 남긴다. 정책 수치는 해마다 바뀐다.

## 길이: 20초 맞추기

처음 요구사항의 "70~90자 = 20초"는 실측과 달랐다. edge-tts `+15%`는 초당 약 8.3자를 읽어서, 90자는 11초 정도다. 그래서 두 가지를 바꿨다.

- **글자 수:** 나레이션 기본값은 공백 포함 200~235자다(`NARRATION_MIN/MAX`). 남성 음성 InJoon +85%(초당 약 12자) 기준이다. 첫 문장은 인사 없이 "형누나들" + 금액으로 시작하고(예: "청약통장 있는 형누나들, 이거 안 하면 120만 원 날려!"), 훅 카드는 0초부터 보인다. 분량은 1컷 20%, 2컷 55%, 3컷 25%로 나눈다.
- **속도 보정:** TTS를 합성한 뒤 전체 길이가 `TARGET_SECONDS`(20초)에서 ±0.4초를 벗어나면 말 속도를 ±12% 안에서 보정한다. 샘플은 20.01초로 나왔다.
- **보정 한계:** ±12%로도 맞지 않으면 경고를 남긴다. 이 경우 대본 길이를 고쳐야 한다.

## 화면 구성

| 영역 | 내용 |
|---|---|
| 0~600px | 검은 상단 패널에 2줄 대형 제목을 고정한다. `banner`의 `**강조**`는 노랑. 탐색 화면에서 제목이 크게 보이게 하는 장치 |
| 600~612px | 빨강 진행바가 영상 길이에 맞춰 찬다 |
| 카드 | 클립마다 흰 카드에 핵심 숫자·단어를 크게 띄운다(빨강 강조). 튀어나오는 팝 애니메이션이 있고, 훅 클립은 흔들림도 들어간다 |
| 자막 | TTS 단어 타이밍에 맞춰 2~4어절씩 뜬다. 숫자와 금액은 노랑, 바뀔 때 살짝 커진다 |
| 배경 | Pexels 세로 영상을 쓰고, 키가 없으면 선명한 그라데이션에 회전 빛줄기를 깐다. (2026-12 기준 Pexels는 신규 API 키 발급을 중단한 상태) |
| 아이콘 | 클립마다 `icons`(컬러 이모지 1~3개)를 쓴다. 강조어가 나오기 전 빈 가운데에 큰 아이콘이 튀어나오고, 가장자리에 작은 아이콘이 떠다닌다. 없으면 대본 단어로 자동 선택 |
| 마지막 | "댓글로 알려주세요 ▼" 버튼이 펄스한다 |

쇼츠 UI가 가리는 상단 아이콘, 하단 제목, 우측 버튼 영역은 피해서 배치했다. 채널 태그는 `CHANNEL_TAG`로 상단 패널에 넣을 수 있다.

## 소리

| 요소 | 내용 |
|---|---|
| BGM | `assets/bgm/`나 `BGM_PATH`가 있으면 그 음원을 쓴다. 없으면 124BPM 업비트 팝을 코드로 합성한다(저작권 문제 없음). 목소리가 나올 때 자동으로 낮아진다 |
| 효과음 | 시작 '쿵'(impact), 클립 전환 '휙'(whoosh), 카드 '뽁'(pop), 금액·퍼센트 카드 '챙'(cash), 자막 전환 '틱'(tick), 마지막 질문 '띵'(ding) |
| 음량 | `BGM_VOLUME`, `SFX_VOLUME`으로 조절한다. 샘플 영상의 통합 음량은 -14.5 LUFS로, 쇼츠 권장 수준이다 |

폰트는 Windows에서 맑은 고딕 Bold, Linux에서 나눔고딕 순으로 찾는다. `FONT_PATH`나 `assets/fonts/`로 바꿀 수 있다. 더 두꺼운 폰트(예: Gmarket Sans Bold, 무료 라이선스 확인)를 넣으면 인상이 더 강해진다.

## 목소리·말투

기본은 남성 `ko-KR-InJoonNeural`(+25%)에 친한 형이 알려주는 반말 대본(`SCRIPT_TONE=hyung`)이다. 여성 음성은 `TTS_VOICE=ko-KR-SunHiNeural`, 해요체는 `SCRIPT_TONE=polite`로 바꾼다. `TTS_PITCH`(예: `-5Hz`)로 톤을 낮출 수 있다. `ko-KR-HyunsuMultilingualNeural`은 한국어 합성이 되지 않아 쓰지 않는다. 실존 유튜버 목소리 복제는 하지 않는다.

## TTS 엔진 교체

`asset_generator.py`에서 `TTSEngine`을 상속해 `synthesize(text, out_mp3)`만 구현하고 `ENGINES`에 등록한다. 그다음 `.env`에서 `TTS_ENGINE`을 바꾼다. ElevenLabs는 구현해 뒀지만 실제 호출은 테스트하지 않았다. Typecast는 API 사양을 확인한 뒤 추가하면 된다.

## YouTube 업로드 설정 (1회, 본인 계정으로)

1. Google Cloud Console에서 프로젝트를 만들고 **YouTube Data API v3**를 사용 설정한다.
2. OAuth 동의 화면을 '외부'로 만들고, 테스트 사용자에 본인 Gmail을 추가한다.
3. OAuth 클라이언트 ID를 '데스크톱 앱' 유형으로 만들고, JSON을 `client_secret.json`으로 저장한다.
4. `python uploader.py --auth`를 실행한다. 브라우저에서 허용하면 `token.json`이 생긴다.
5. `python main.py`를 실행한다. 기본은 private이고, `.env`의 `YT_PRIVACY=public`으로 공개 업로드한다.

주의할 점이 셋 있다.

- **비공개 고정:** YouTube 감사(audit)를 통과하지 않은 API 프로젝트로 올린 영상은 YouTube가 비공개로 고정할 수 있다. 공개 자동화가 목적이면 감사를 신청해야 한다.
- **토큰 만료:** OAuth 동의 화면이 '테스트' 상태면 refresh token이 7일 뒤 만료된다. 매일 자동 업로드하려면 앱을 '프로덕션'으로 게시하거나, 주기적으로 `--auth`를 다시 실행해야 한다.
- **할당량:** 기본 할당량은 하루 10,000 units이고 업로드 1회에 약 1,600 units가 든다.

## 매일 자동 실행 — Windows 작업 스케줄러

관리자 권한 없이 현재 사용자로 매일 07:00에 실행하는 명령이다. PC가 켜져 있고 로그인돼 있어야 한다.

```powershell
schtasks /create /tn "Shorts2040Daily" /tr "\"C:\Users\ddb72\Downloads\shorts2040\run_daily.bat\"" /sc daily /st 07:00 /f
schtasks /run /tn "Shorts2040Daily"      # 즉시 한 번 테스트
schtasks /query /tn "Shorts2040Daily"    # 상태 확인
schtasks /delete /tn "Shorts2040Daily" /f  # 해제
```

## 매일 자동 실행 — GitHub Actions

`.github/workflows/daily_shorts.yml`은 매일 07:00 KST에 실행되고, 수동 실행(dry-run 기본)도 된다. 영상은 Artifact로 14일 보관되고, 업로드에 성공하면 `history.json`을 커밋한다.

1. **비공개 저장소에 올리기:** `.env`, `client_secret.json`, `token.json`은 `.gitignore`에 있어서 커밋되지 않는다.
2. **Settings → Secrets and variables → Actions에 등록:**
   - `ANTHROPIC_API_KEY`, (선택) `PEXELS_API_KEY`, `NOTIFY_WEBHOOK_URL`
   - `YT_CLIENT_SECRET_B64`: PowerShell에서 `[Convert]::ToBase64String([IO.File]::ReadAllBytes("client_secret.json"))`
   - `YT_TOKEN_B64`: 같은 방법으로 `token.json`을 인코딩
   - Variables(선택): `YT_PRIVACY`, `NARRATION_MIN`, `NARRATION_MAX`
3. **먼저 dry-run으로 확인:** Actions 탭에서 `daily-shorts` → Run workflow로 실행하고 Artifact의 영상을 본다.

## 알려진 한계

- **RSS 품질:** 구글 뉴스 RSS는 헤드라인만 준다. 홍보성 기사(예: '가성비 추천 베스트 5')도 섞이니, 처음 며칠은 private로 올려 결과를 검수하는 것을 권장한다.
- **네이버 트렌드:** 네이버 데이터랩·검색어 트렌드는 API 키가 필요해서 아직 연결하지 않았다.
- **고정댓글:** API로 댓글을 고정할 수 없어 댓글만 달린다. 고정은 스튜디오에서 해야 한다.
