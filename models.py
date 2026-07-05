# -*- coding: utf-8 -*-
"""
models.py — 에이전트들이 주고받는 데이터 형식(핸드오프 스키마) 정의.

하네스 엔지니어링의 핵심: 에이전트 간 데이터는 '정해진 형식'으로만 흐른다.
이 파일의 dataclass들이 바로 그 '계약(contract)'이다.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional


# ① SpecAgent 의 출력 = 사용자 조건을 정규화하고 허용범위를 계산한 결과
@dataclass
class Spec:
    material: str           # 재료 (예: wood/plastic/corrugated/LDPE ...)
    country: str            # "China" | "India" | "Vietnam" ...
    target_price: float     # 목표 단가
    currency: str           # "USD" | "CNY" ...
    price_tol_pct: float    # 단가 톨러런스(%)
    long_mm: int            # 장변(mm)
    short_mm: int           # 단변(mm)
    size_tol_pct: float     # 사이즈 톨러런스(%)
    item: str = "pallet"    # 품목 id (pallet/box/vinylbag ...)
    keyword: str = "pallet" # 검색 키워드 (영문, 예: pallet / carton box / poly bag)

    # --- 아래는 SpecAgent가 자동 계산하는 허용 범위 ---
    price_min: float = 0.0
    price_max: float = 0.0
    long_min: int = 0
    long_max: int = 0
    short_min: int = 0
    short_max: int = 0

    def compute_ranges(self) -> "Spec":
        self.price_min = round(self.target_price * (1 - self.price_tol_pct / 100), 2)
        self.price_max = round(self.target_price * (1 + self.price_tol_pct / 100), 2)
        self.long_min = round(self.long_mm * (1 - self.size_tol_pct / 100))
        self.long_max = round(self.long_mm * (1 + self.size_tol_pct / 100))
        self.short_min = round(self.short_mm * (1 - self.size_tol_pct / 100))
        self.short_max = round(self.short_mm * (1 + self.size_tol_pct / 100))
        return self


# ② QueryPlanner 의 출력 = 국가/재료별 검색어 묶음
@dataclass
class QueryPlan:
    language: str               # 검색에 쓸 언어 (예: zh / en)
    target_sites: List[str]     # 우선 탐색할 사이트
    queries: List[str]          # 실제 검색어 목록
    # 각 사이트에서 사용자 조건으로 '바로 검색되는' 실제 링크
    # [{"site": "alibaba.com", "url": "https://..."}, ...]
    search_links: List[dict] = field(default_factory=list)


# ③ Searcher 의 출력 한 건 = 수집된 원시 매물 (검증 전)
@dataclass
class RawListing:
    name: str
    price: float
    currency: str
    long_mm: int
    short_mm: int
    material: str
    source_site: str
    url: str
    country: str


# ④ Validator 의 출력 = 검증 결과(통과/탈락 + 사유)
@dataclass
class Judged:
    listing: RawListing
    accepted: bool
    reasons: List[str] = field(default_factory=list)   # 탈락 사유(통과면 비어있음)
