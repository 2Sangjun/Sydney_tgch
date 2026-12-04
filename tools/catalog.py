"""Single source of truth for every scene in the game.

Each subject becomes one or two playable rounds (one per downloaded photo).
`place` / `desc` are shown next to the board while playing.
`queries` are tried in order against Wikimedia Commons; `exclude` lists
substrings of file titles that were reviewed and rejected.
"""

from __future__ import annotations

CATEGORIES = {
    "landmark": "명소",
    "eat": "맛집·카페",
    "menu": "대표 메뉴",
    "souvenir": "기념품",
}

SUBJECTS: list[dict] = [
    # ── 명소 ───────────────────────────────────────────────────────────────
    {
        "slug": "opera-house", "category": "landmark", "name": "시드니 오페라하우스",
        "en": "Sydney Opera House", "place": "베넬롱 포인트 · 서큘러 키 바로 옆",
        "desc": "조개껍데기를 닮은 지붕으로 유명한 공연장. 지붕을 약 105만 장의 타일이 덮고 있고, 2007년 세계유산에 올랐어요.",
        "queries": ["Sydney Opera House exterior"],
    },
    {
        "slug": "harbour-bridge", "category": "landmark", "name": "하버브리지",
        "en": "Sydney Harbour Bridge", "place": "시드니 항 · 서큘러 키 ↔ 노스 시드니",
        "desc": "1932년에 개통한 강철 아치교로 '옷걸이'라는 별명이 있어요. 아치 꼭대기까지 오르는 브리지클라임이 인기예요.",
        "queries": ["Sydney Harbour Bridge"],
    },
    {
        "slug": "bondi-beach", "category": "landmark", "name": "본다이 비치",
        "en": "Bondi Beach", "place": "동부 해안 · 시내에서 동쪽으로 약 8km",
        "desc": "시드니를 대표하는 서핑 해변. 절벽 위 해안 산책로(본다이~브론테)와 바다 수영장 아이스버그스가 유명해요.",
        "queries": ["Bondi Beach Sydney"],
    },
    {
        "slug": "circular-quay", "category": "landmark", "name": "서큘러 키",
        "en": "Circular Quay", "place": "시드니 항 · 시내(CBD) 북쪽 끝",
        "desc": "페리·기차·버스가 모이는 항구 교통 허브. 오페라하우스와 하버브리지를 한 번에 볼 수 있는 산책 코스예요.",
        "queries": ["Circular Quay Sydney"],
    },
    {
        "slug": "the-rocks", "category": "landmark", "name": "더 록스",
        "en": "The Rocks", "place": "하버브리지 서쪽 · 서큘러 키에서 도보 5분",
        "desc": "1788년 첫 유럽인 정착지에서 시작된 역사 지구. 돌길과 오래된 펍, 주말 마켓이 어우러진 동네예요.",
        "queries": ["The Rocks Sydney street"],
    },
    {
        "slug": "darling-harbour", "category": "landmark", "name": "달링 하버",
        "en": "Darling Harbour", "place": "시내 서쪽 항구 · 타운홀에서 도보 15분",
        "desc": "수족관·박물관·레스토랑이 모인 워터프런트. 저녁에는 항구를 따라 산책하며 야경을 즐기기 좋아요.",
        "queries": ["Darling Harbour Sydney"],
    },
    {
        "slug": "luna-park", "category": "landmark", "name": "루나 파크",
        "en": "Luna Park Sydney", "place": "밀슨스 포인트 · 하버브리지 건너편",
        "desc": "1935년에 문을 연 놀이공원. 크게 웃는 얼굴 모양의 입구가 상징이고, 항구 건너로 시내 전망이 좋아요.",
        "queries": ["Luna Park Sydney entrance"],
    },
    {
        "slug": "qvb", "category": "landmark", "name": "퀸 빅토리아 빌딩",
        "en": "Queen Victoria Building", "place": "시내 조지 스트리트 · 타운홀역 바로 옆",
        "desc": "1898년에 지은 로마네스크 양식 쇼핑 아케이드. 스테인드글라스 돔과 화려한 천장 시계가 볼거리예요.",
        "queries": ["Queen Victoria Building Sydney"],
    },
    {
        "slug": "st-marys", "category": "landmark", "name": "세인트 메리 대성당",
        "en": "St Mary's Cathedral", "place": "하이드 파크 동쪽 · 세인트 제임스역 근처",
        "desc": "시드니 가톨릭 대교구의 중심 성당. 고딕 리바이벌 양식의 첨탑과 푸른 잔디 앞마당이 포토 스폿이에요.",
        "queries": ["St Mary's Cathedral Sydney"],
    },
    {
        "slug": "botanic-garden", "category": "landmark", "name": "왕립 식물원",
        "en": "Royal Botanic Garden", "place": "오페라하우스 동쪽 · 무료 입장",
        "desc": "1816년에 만든 바닷가 식물원. 미세스 매쿼리 체어에서 보는 오페라하우스와 하버브리지 전망이 최고예요.",
        "queries": ["Royal Botanic Garden Sydney"],
    },
    {
        "slug": "sydney-tower", "category": "landmark", "name": "시드니 타워",
        "en": "Sydney Tower Eye", "place": "시내 핏 스트리트 · 웨스트필드 쇼핑몰 위",
        "desc": "높이 약 309m의 전망 타워. 360도 전망 데크에서 항구와 블루마운틴 방향까지 내다볼 수 있어요.",
        "queries": ["Sydney Tower Eye"],
    },
    {
        "slug": "manly-beach", "category": "landmark", "name": "맨리 비치",
        "en": "Manly Beach", "place": "서큘러 키에서 페리로 약 30분",
        "desc": "페리를 타고 가는 해변 마을. 상점이 늘어선 코르소 거리를 지나면 바로 서핑 해변이 나와요.",
        "queries": ["Manly Beach Sydney"],
    },

    # ── 맛집 · 카페 ────────────────────────────────────────────────────────
    {
        "slug": "harrys-cafe-de-wheels", "category": "eat", "name": "해리스 카페 드 휠스",
        "en": "Harry's Cafe de Wheels", "place": "울루물루 · 울루물루 부두(피어) 앞",
        "desc": "1938년부터 이어온 미트파이 노점. 파이 위에 으깬 감자·완두콩·그레이비를 얹은 '타이거 파이'가 대표 메뉴예요.",
        "queries": ["Harry's Cafe de Wheels", "Harrys Cafe de Wheels Woolloomooloo"],
    },
    {
        "slug": "sydney-fish-market", "category": "eat", "name": "시드니 피시 마켓",
        "en": "Sydney Fish Market", "place": "피르몬트 · 블랙웨틀 베이",
        "desc": "남반구 최대 규모로 알려진 수산시장. 굴·연어·새우를 바로 사서 바닷가 테이블에서 먹을 수 있어요.",
        "queries": ["Sydney Fish Market Pyrmont", "Sydney Fish Market"],
    },
    {
        "slug": "doyles-watsons-bay", "category": "eat", "name": "도일스 왓슨스 베이",
        "en": "Doyles on the Beach", "place": "왓슨스 베이 · 서큘러 키에서 페리 약 25분",
        "desc": "1885년부터 이어온 가족 운영 해산물 식당. 바닷가 테이블에서 피시 앤 칩스와 시드니 스카이라인을 같이 즐겨요.",
        "queries": ["Doyles Watsons Bay restaurant", "Watsons Bay Sydney Doyles"],
    },
    {
        "slug": "opera-bar", "category": "eat", "name": "오페라 바",
        "en": "Opera Bar", "place": "오페라하우스 앞 선착장 · 서큘러 키 쪽",
        "desc": "하버브리지와 오페라하우스를 눈앞에 두고 맥주를 마시는 야외 바. 해 질 녘 라이브 음악이 분위기를 더해요.",
        "queries": ["Opera Bar Sydney", "Sydney Opera House lower concourse bar"],
    },
    {
        "slug": "chinatown-dixon", "category": "eat", "name": "차이나타운 딕슨 스트리트",
        "en": "Chinatown, Dixon Street", "place": "헤이마켓 · 센트럴역에서 도보 10분",
        "desc": "중식·한식·동남아 음식점이 빽빽한 먹자골목. 늦게까지 여는 가게가 많아 저녁 식사와 디저트 코스로 좋아요.",
        "queries": ["Chinatown Sydney Dixon Street", "Dixon Street Haymarket Sydney"],
    },

    # ── 대표 메뉴 ──────────────────────────────────────────────────────────
    {
        "slug": "meat-pie", "category": "menu", "name": "미트파이",
        "en": "Australian meat pie", "place": "베이커리 · 편의점 · 축구장 어디서나",
        "desc": "다진 소고기와 진한 그레이비가 든 손바닥만 한 파이. 케첩을 뿌려 한 손으로 먹는 호주의 국민 간식이에요.",
        "queries": ["Aussie meat pie", "Meat pie Australia"],
    },
    {
        "slug": "lamington", "category": "menu", "name": "라밍턴",
        "en": "Lamington", "place": "동네 베이커리 · 학교 바자회의 단골",
        "desc": "네모난 스펀지케이크에 초콜릿을 입히고 코코넛 가루를 묻힌 호주 대표 디저트예요. 안에 잼과 크림을 넣기도 해요.",
        "queries": ["Lamingtons", "Lamington cake"],
    },
    {
        "slug": "pavlova", "category": "menu", "name": "파블로바",
        "en": "Pavlova", "place": "크리스마스·여름 파티 단골 디저트",
        "desc": "겉은 바삭하고 속은 부드러운 머랭 위에 생크림과 제철 과일을 올린 디저트. 원조가 호주인지 뉴질랜드인지 논쟁이 이어져요.",
        "queries": ["Pavlova dessert", "Pavlova garnished with cream and strawberries"],
    },
    {
        "slug": "flat-white", "category": "menu", "name": "플랫 화이트",
        "en": "Flat white", "place": "시드니 어느 카페에서나",
        "desc": "에스프레소에 얇고 부드러운 우유 거품을 부은 커피. 라떼보다 진하고 카푸치노보다 거품이 적어요.",
        "queries": ["Flat white coffee with pretty feather pattern", "Flat white coffee"],
    },
    {
        "slug": "fish-and-chips", "category": "menu", "name": "피시 앤 칩스",
        "en": "Fish and chips", "place": "항구·해변 가게 · 포장해서 바다 앞에서",
        "desc": "튀긴 흰살 생선과 두툼한 감자튀김. 레몬을 짜고 갈매기를 조심하며 먹는 시드니 해변의 소울푸드예요.",
        "queries": ["Fish and chips Sydney", "Fish and chips takeaway"],
    },
    {
        "slug": "avocado-toast", "category": "menu", "name": "아보카도 토스트",
        "en": "Avocado toast", "place": "브런치 카페 · 서리 힐스, 본다이",
        "desc": "구운 사워도우 위에 으깬 아보카도와 페타 치즈, 수란을 올린 브런치 메뉴. 시드니 카페 문화의 상징이에요.",
        "queries": ["Avocado toast", "Smashed avocado on toast"],
    },
    {
        "slug": "chicken-parma", "category": "menu", "name": "치킨 파르마",
        "en": "Chicken parmigiana", "place": "동네 펍 · 항상 있는 펍 그럽 메뉴",
        "desc": "튀긴 닭가슴살 위에 토마토소스와 치즈를 녹여 올린 펍 대표 메뉴. 감자튀김, 샐러드와 함께 큼직하게 나와요.",
        "queries": ["Chicken parmigiana", "Chicken parmigiana pub meal Australia"],
    },
    {
        "slug": "oysters", "category": "menu", "name": "시드니 록 오이스터",
        "en": "Sydney rock oysters", "place": "피시 마켓 · 해안 레스토랑",
        "desc": "시드니 연안이 원산지인 굴. 레몬 한 방울이나 미뇨넷 소스를 곁들여 날것으로 먹는 게 정석이에요.",
        "queries": ["Sydney rock oysters served on ice", "Oysters on ice lemon"],
    },

    # ── 기념품 ─────────────────────────────────────────────────────────────
    {
        "slug": "tim-tam", "category": "souvenir", "name": "팀탐",
        "en": "Tim Tam", "place": "슈퍼마켓 콜스·울워스 · 공항 면세점",
        "desc": "초콜릿 비스킷 두 장 사이에 크림을 넣고 초콜릿을 입힌 과자. 양 끝을 물어 뜨거운 음료를 빨아 먹는 '팀탐 슬램'이 유명해요.",
        "queries": ["Tim Tams", "Tim Tam biscuit"],
    },
    {
        "slug": "vegemite", "category": "souvenir", "name": "베지마이트",
        "en": "Vegemite", "place": "슈퍼마켓 · 기념품 가게",
        "desc": "맥아 효모로 만든 짭짤하고 진한 스프레드. 토스트에 아주 얇게 발라 먹는 것이 호주식이라 선물용으로 인기예요.",
        "queries": ["Vegemite on toast", "Vegemite jar"],
    },
    {
        "slug": "koala-plush", "category": "souvenir", "name": "코알라 인형",
        "en": "Koala soft toy", "place": "더 록스 · 서큘러 키 기념품 가게",
        "desc": "시드니 기념품 가게 1순위 인형. 코알라와 캥거루 인형은 크기별로 있어 선물 고르기 좋아요.",
        "queries": ["Koala soft toy", "Koala plush toys souvenir shop"],
    },
    {
        "slug": "boomerang", "category": "souvenir", "name": "부메랑",
        "en": "Boomerang", "place": "기념품 가게 · 마켓 · 박물관 숍",
        "desc": "원주민 문화에서 시작된 던지는 도구. 기념품은 원주민풍 무늬를 그려 넣어 장식용으로 많이 팔아요.",
        "queries": ["Boomerang souvenir", "Boomerangs painted"],
    },
    {
        "slug": "akubra-hat", "category": "souvenir", "name": "아쿠브라 모자",
        "en": "Akubra hat", "place": "시내 모자 가게 · 기념품 가게",
        "desc": "토끼 털 펠트로 만든 호주 카우보이 스타일 모자. 챙이 넓어 강한 햇빛을 막아 주는 아웃백 대표 아이템이에요.",
        "queries": ["Akubra hat", "Akubra slouch hat"],
    },
    {
        "slug": "ugg-boots", "category": "souvenir", "name": "어그 부츠",
        "en": "Ugg boots", "place": "시내 · 록스 · 공항 쇼핑몰",
        "desc": "양털을 안쪽에 덧댄 따뜻한 부츠. 호주와 뉴질랜드의 서퍼들이 신던 것에서 시작된 대표 쇼핑 품목이에요.",
        "queries": ["Ugg boots", "Ugg boots sheepskin"],
    },
    {
        "slug": "snow-globe", "category": "souvenir", "name": "스노우 글로브",
        "en": "Souvenir snow globe", "place": "오페라하우스 기념품 숍 · 공항",
        "desc": "오페라하우스와 하버브리지를 작게 담은 기념품. 흔들면 눈 대신 반짝이가 흩날려요.",
        "queries": ["Sydney souvenir snow globe", "Snow globe souvenir"],
    },
    {
        "slug": "didgeridoo", "category": "souvenir", "name": "디저리두",
        "en": "Didgeridoo", "place": "더 록스 마켓 · 원주민 예술 갤러리",
        "desc": "원주민의 전통 관악기. 속이 빈 나무에 입술을 떨어 연주하고, 점 무늬 그림이 있는 디저리두가 기념품으로 인기예요.",
        "queries": ["Didgeridoo", "Didgeridoo painted"],
    },
]

SUBJECT_BY_SLUG = {s["slug"]: s for s in SUBJECTS}
