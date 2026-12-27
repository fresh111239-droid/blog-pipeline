# 인스타그램 자동 게시 설정 (사용자가 한 번만 한다)

흐름: 매일 08:00 정기취재가 글 6개를 만든 뒤 `tools/insta_pack.py`로 인스타용 슬라이드(1080×1350 JPEG)와 캡션을 만들어 `claude/insta-[날짜]` 브랜치에 올린다. GitHub Actions `Instagram publish`가 KST 09:23부터 21:23까지 **매시간 한 번** 돌며 한 번에 1개씩 게시한다. 계정의 마지막 게시 뒤 55분이 지나지 않았으면 그 실행은 올리지 않고 넘긴다(2026-12-25부터. GitHub 예약 실행이 몇 시간씩 늦거나 빠져서 실행을 늘리고, 몰려 올라가는 것은 간격 검사로 막는다). 저장소 변수 `IG_PAUSE_UNTIL`(KST 날짜)이 있으면 그 날짜 전까지 예약 게시를 쉬고 그날부터 저절로 다시 올린다(수동 실행은 된다). **2026-12-27부터 `INSTAGRAM_ENABLED=false`로 실게시를 꺼 두었다**: 인스타 API 게시 차단이 사흘 이어져, 사용자가 다시 말할 때까지 자동 업로드를 하지 않는다. 정기취재의 인스타 세트 만들기(`insta_pack.py --push`)는 그대로 돈다. 다시 켤 때는 `INSTAGRAM_ENABLED=true`. 저장소 변수 `INSTAGRAM_ENABLED`가 `true`가 되기 전까지는 **게시하지 않고 목록만 보여 주는 연습 실행**이다.

토큰과 비밀번호는 아래 화면에 직접 넣는다. 채팅이나 파일에 붙여 넣지 않는다.

## 1. 인스타그램 계정을 프로페셔널 계정으로

인스타그램 앱 → 설정 → 계정 유형 및 도구 → 프로페셔널 계정으로 전환(크리에이터나 비즈니스). Facebook 페이지 연결은 필요 없다.

## 2. Meta 앱 만들고 토큰 받기

1. developers.facebook.com → 내 앱 → 앱 만들기. 사용 사례에서 **Instagram에서 메시지 및 콘텐츠 관리**를 고른다.
2. 앱 대시보드 → Instagram → **Instagram 로그인을 통한 API 설정**.
3. "액세스 토큰 생성"에서 계정 추가 → 인스타 로그인 → 권한 허용(`instagram_business_basic`, `instagram_business_content_publish`).
   - 계정이 앱 역할에 없다고 나오면: 앱 역할 → 역할 → Instagram 테스터로 내 계정을 추가하고, 인스타그램 앱(또는 웹) 설정 → 앱 및 웹사이트 → 테스터 초대에서 수락한 뒤 다시 한다.
4. 화면에 나온 **토큰**(60일짜리 장기 토큰)과 계정 이름 아래 **Instagram 사용자 ID**(숫자)를 확인한다. 앱은 개발 모드 그대로 두면 된다(내 계정에만 올리므로 앱 검수가 필요 없다).

### 2-1. 통합 로그인(Unified login)만 보이는 경우 (2026-12 새 앱)

새 앱은 "Instagram 로그인" 설정이 없고 **API setup with Unified login**만 있다. 이때는 비즈니스 포트폴리오의 **시스템 사용자 토큰**(만료 없음)을 쓴다.
- 저장소 변수 `IG_API_HOST` = `graph.facebook.com` 을 추가한다(Variables 탭). 이러면 토큰 연장 단계를 건너뛴다. `SECRETS_PAT`도 필요 없다.
- `IG_USER_ID`는 인스타 비즈니스 계정 ID(보통 17841로 시작하는 숫자)다.

## 3. GitHub Secrets 넣기

저장소 `fresh111239-droid/blog-pipeline` → Settings → Secrets and variables → Actions → **New repository secret**.

| 이름 | 값 |
|---|---|
| `IG_ACCESS_TOKEN` | 2-4의 토큰 |
| `IG_USER_ID` | 2-4의 숫자 ID |
| `SECRETS_PAT` (권장) | 아래에서 만든 토큰 |

`SECRETS_PAT`: GitHub → Settings → Developer settings → Fine-grained tokens → Generate. Repository access는 `blog-pipeline`만, Permissions → **Secrets: Read and write**. 워크플로가 매일 인스타 토큰을 연장하고 바뀐 토큰을 이 권한으로 저장한다. 없으면 토큰이 바뀐 날 워크플로가 실패로 표시되고, 60일 안에 `IG_ACCESS_TOKEN`을 직접 새로 넣어야 한다.

터미널을 쓰면 값을 화면에 직접 치는 방식으로 넣을 수 있다: `gh secret set IG_ACCESS_TOKEN --repo fresh111239-droid/blog-pipeline` (값을 물어본다).

## 4. 연습 실행으로 확인

정기취재가 `claude/insta-[날짜]` 브랜치를 올린 날, GitHub → Actions → **Instagram publish** → Run workflow(날짜 비우면 오늘, `dry_run` 체크 유지). 로그의 Post 단계에 글 제목·슬라이드 수·첫 이미지 주소가 나오면 된다. 예약 실행도 이 단계까지는 연습 실행이다.

## 5. 실제 게시 켜기

Settings → Secrets and variables → Actions → **Variables** 탭 → New repository variable: `INSTAGRAM_ENABLED` = `true`. 다음 슬롯부터 실제로 올라간다. 끄려면 값을 `false`로 바꾸거나 변수를 지운다.

## 알아 둘 것

- 하루 6개 글(머니인덱스 3 + 그게 좀 궁금해서 3)이 모두 한 인스타 계정에 올라간다.
- 슬라이드는 대표 이미지(4:5로 채움) + 본문 카드다. **뉴스 기사 사진으로 만든 본문 이미지는 넣지 않는다**(저작권 위험).
- 캡션: 제목, ①②③ 요약, "자세한 내용은 프로필 링크의 블로그 글에 정리했어요."(요약도 ~요 말투), AI 연출 이미지 안내(있는 글만), 글의 해시태그.
- **AI 레이블(2026-12-26부터)**: 모든 게시물에 인스타 "AI 정보" 레이블을 단다(게시 API `is_ai_generated=true`, 캐러셀은 묶음 컨테이너에만). 게시 뒤 레이블이 붙었는지 다시 읽어 실행 기록의 `ai_label`에 남긴다(`true`가 아니면 레이블이 빠진 것).
- 게시에 실패한 글은 다음 실행에서 한 번 더 시도하고, 그래도 안 되면 건너뛴다. 실패하면 GitHub가 메일로 알린다.
- 실행마다 **그날 글을 먼저**, 그날 글이 다 올라갔거나 아직 없으면 **지난 날짜에 못 올린 글(인스타 차단, 빠진 날 등)을 가장 오래된 것부터** 1개 올린다. 하루 최대 13개(09~21시)라 그날 6개를 올리고 남는 실행이 밀린 글을 처리한다. 인스타 한도·차단에 걸리면 그 실행은 멈추고 다음 실행에서 이어 간다.
- 한꺼번에 여러 개를 연달아 올리면 인스타가 계정에 게시 차단("행동이 차단되었습니다")을 건다(2026-12-24, 8개쯤에서). 수동 `count`는 2~3 이하로 쓴다.
- 다 올린 `claude/insta-*` 브랜치는 3일 뒤, 못 올린 글이 남은 브랜치는 14일 뒤 자동으로 지운다.
- 저장소가 공개라 슬라이드 이미지는 그 브랜치에 있는 동안 누구나 볼 수 있다(어차피 인스타에 공개되는 이미지다).
