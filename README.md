# 시드니 틀린그림찾기

시드니 명소 사진으로 즐기는 **틀린그림찾기** 게임입니다. 명소 12곳 × 2라운드 = **24개 장면**, 장면마다 **6개의 차이**, 총 **144개**의 차이를 찾습니다. 천천히 즐기면 약 **2시간** 분량입니다.

웹 앱(PWA)으로 만들어져 **앱처럼 설치**할 수 있고, 한 번 열어두면 **인터넷 없이(오프라인)** 플레이할 수 있습니다. 별도 설치 프로그램이나 빌드 과정은 필요 없습니다.

## 바로 플레이

저장소를 내려받은 뒤 폴더에서 실행하세요.

```powershell
python serve.py
```

브라우저가 `http://localhost:8080` 으로 열립니다. (Windows에서는 `start.bat` 더블클릭도 가능)

> `index.html` 파일을 직접 열어도 게임은 동작하지만, 서비스 워커는 `http://` 또는 `https://` 에서만 동작하므로 **앱 설치와 오프라인 플레이**는 `serve.py` 로 실행해야 합니다.

## 앱으로 설치 / 오프라인 사용

| 환경 | 방법 |
| --- | --- |
| Chrome · Edge (PC/Android) | 주소창 오른쪽의 설치 아이콘 또는 상단 **앱으로 설치** 버튼 |
| iPhone · iPad (Safari) | 공유 버튼 → **홈 화면에 추가** |

설치 후 첫 실행에서 84개 파일(약 17.5MB, 사진 포함)이 캐시에 저장됩니다. 그 다음부터는 와이파이가 없어도 모든 장면을 플레이할 수 있고, 진행 기록은 기기에 저장됩니다.

## 게임 방법

1. 홈에서 **이어서 하기** 또는 **레벨 선택**으로 라운드를 고릅니다.
2. 위아래(모바일) 또는 좌우(PC)로 놓인 두 사진에서 다른 곳을 찾아 클릭합니다.
3. 차이를 찾으면 점수가 오르고, 6개를 모두 찾으면 라운드가 끝납니다.

- **힌트** 라운드당 3회 · 흰 점선 원으로 위치를 표시합니다 (`H` 키).
- **오답** 클릭할 때마다 점수가 깎입니다.
- **확대 보기** 사진의 돋보기 버튼으로 원본 해상도까지 확대할 수 있습니다. 휠/핀치로 확대, 드래그로 이동, 더블클릭으로 초기화.
- **일시정지** `Esc`, 상단 일시정지 버튼.
- 별 1~3개: 사용한 힌트 수, 오답 수, 제한 시간을 기준으로 계산합니다.

진행률·플레이 시간·별은 브라우저 `localStorage` 에 저장되며, 설정에서 초기화할 수 있습니다.

## 구성

- **12개 명소** — Bondi Beach, Botanic Garden, Circular Quay, Darling Harbour, Harbour Bridge, Luna Park, Manly Beach, Opera House, QVB, St Mary's Cathedral, Sydney Tower, The Rocks
- **라운드 1 · 보통 / 라운드 2 · 어려움** — 같은 명소의 다른 사진과 더 미묘한 차이
- 한국어 UI, 태블릿·모바일·데스크톱 반응형
- 사운드(WebAudio), 모션 최소화 설정, 이미지 미리 불러오기 설정

## 폴더 구조

```
index.html              앱 셸 (홈 / 레벨 선택 / 플레이 / 크레딧)
manifest.webmanifest    PWA 매니페스트
sw.js                   서비스 워커 (tools/build_sw.py 가 생성)
css/style.css           스타일
js/app.js               게임 로직
data/levels.js          라운드·차이 좌표 데이터 (생성물)
data/credits.js         사진 출처 (생성물)
assets/levels/          장면별 원본/변형 이미지 48장
assets/thumbs/          레벨 선택 썸네일 24장
assets/photos/          원본 사진 24장 + 메타데이터 (재생성용)
assets/icons/           PWA 아이콘
tools/                  이미지 수집·레벨 생성·아이콘·서비스 워커 빌드 스크립트
serve.py, start.bat     로컬 실행
```

## 레벨 다시 만들기

이미지 처리에는 Python 3 + Pillow, numpy, scipy, requests 가 필요합니다.

```powershell
python tools/fetch_images.py      # Wikimedia Commons 에서 원본 사진 내려받기
python tools/generate_levels.py   # 차이 생성 + 검증 + data/*.js, assets/levels, thumbs 출력
python tools/make_icons.py        # PWA 아이콘 생성
python tools/build_sw.py          # 변경된 파일 기준으로 sw.js 재생성 (버전 해시 갱신)
```

차이는 색조/채도/밝기 변화, 블러, 질감 제거, 작은 오브젝트 추가 등의 방식으로 만들고, 생성 후 픽셀 차이를 수치로 검증해 너무 미묘한 차이는 버립니다.

## 사진 출처와 라이선스

모든 사진은 [Wikimedia Commons](https://commons.wikimedia.org/) 에서 내려받았습니다. 각 사진의 제목·작가·라이선스·원본 페이지는 앱의 **크레딧** 화면과 `data/credits.js` 에 표시되어 있습니다. 대부분 CC BY-SA 계열이며, 변형 이미지(틀린그림)는 원본과 같은 라이선스를 따릅니다.

게임 코드는 개인 프로젝트 용도로 작성되었습니다. 사진을 재사용할 때는 각 사진의 라이선스 조건(저작자 표시, 동일조건변경허락 등)을 확인하세요.
