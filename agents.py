# -*- coding: utf-8 -*-
"""
agents.py — 5개 에이전트. 각자 '자기 일만' 한다.

①SpecAgent → ②QueryPlanner → ③Searcher → ④Validator → ⑤Reporter

하네스 엔지니어링 포인트:
  - 각 에이전트는 좁고 명확한 임무 1개만 수행한다.
  - 입력/출력은 models.py 의 형식(스키마)을 따른다 = 핸드오프.
  - ④Validator 는 '깐깐 모드'(adversarial) — 통과시키지 말고 흠을 찾는다.
"""
from __future__ import annotations
from typing import List, Dict

from models import Spec, QueryPlan, RawListing, Judged
from backends import SearchBackend, COUNTRY_SITES, build_search_links


# 국가별 검색 언어 힌트
COUNTRY_LANG = {"China": "zh", "India": "en", "Vietnam": "vi", "_default": "en"}

# 통화 표기 정규화 (기호/한글/별칭 → 표준 코드). 모르는 값은 그대로 대문자 사용.
CURRENCY_ALIAS = {
    "$": "USD", "US$": "USD", "USD": "USD", "달러": "USD",
    "￥": "CNY", "¥": "CNY", "RMB": "CNY", "CNY": "CNY", "위안": "CNY", "元": "CNY",
    "₩": "KRW", "원": "KRW", "KRW": "KRW",
    "€": "EUR", "EUR": "EUR",
    "₫": "VND", "VND": "VND", "동": "VND",
    "₹": "INR", "INR": "INR", "루피": "INR",
}


def _num(v) -> float:
    """'12,000', ' 12 ', '$12' 같은 입력도 안전하게 숫자로. (입력 오류 방지)"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    s = "".join(ch for ch in s if ch.isdigit() or ch in ".-")
    if s in ("", ".", "-", "-."):
        raise ValueError(f"숫자를 인식할 수 없습니다: {v!r}")
    return float(s)


def _currency(v) -> str:
    s = str(v or "USD").strip()
    return CURRENCY_ALIAS.get(s, CURRENCY_ALIAS.get(s.upper(), s.upper() or "USD"))


# ① 사용자 조건만 보고 정규화 + 허용범위 계산. (검색/작성은 안 함)
class SpecAgent:
    name, role = "SpecAgent", "입력 검증·정규화 + 허용범위 계산"
    think = "사용자가 준 단가·사이즈와 톨러런스로 '허용 범위'를 미리 계산해 둔다."

    def run(self, raw: Dict) -> Spec:
        material = str(raw.get("material", "")).lower().strip()
        if not material:
            raise ValueError("재료를 선택하세요.")
        keyword = str(raw.get("keyword") or raw.get("item") or "pallet").strip()
        spec = Spec(
            material=material,
            country=str(raw["country"]).strip().title() or "China",
            target_price=_num(raw["target_price"]),
            currency=_currency(raw.get("currency", "USD")),
            price_tol_pct=_num(raw["price_tol_pct"]),
            long_mm=int(_num(raw["long_mm"])),
            short_mm=int(_num(raw["short_mm"])),
            size_tol_pct=_num(raw["size_tol_pct"]),
            item=str(raw.get("item", "pallet")).strip() or "pallet",
            keyword=keyword,
        )
        return spec.compute_ranges()


# ② Spec을 보고 국가/재료에 맞는 검색어를 설계. (검색 실행은 안 함)
class QueryPlanner:
    name, role = "QueryPlanner", "국가·재료별 검색어/대상사이트 설계"
    think = "국가에 맞는 언어와 B2B 사이트를 고르고, 사이즈·재료를 넣은 검색어를 만든다."

    def run(self, spec: Spec, sites: list | None = None) -> QueryPlan:
        lang = COUNTRY_LANG.get(spec.country, COUNTRY_LANG["_default"])
        # sites: config.json 에서 받은 [{"site":..., "tmpl"?:...}]. 없으면 기본 사이트.
        if not sites:
            sites = [{"site": s} for s in COUNTRY_SITES.get(spec.country, COUNTRY_SITES["_default"])]
        site_domains = [s["site"] if isinstance(s, dict) else s for s in sites]
        size = f"{spec.long_mm}x{spec.short_mm}mm"
        kw = f"{spec.material} {spec.keyword}"
        queries = [
            f"{kw} {size} {spec.country} price supplier",
            f"{kw} {spec.long_mm}*{spec.short_mm} wholesale {spec.country}",
            f"buy {kw} {size} factory {spec.country}",
        ]
        # 각 사이트에서 사용자 조건으로 바로 검색되는 실제 링크
        links = build_search_links(sites, f"{kw} {spec.long_mm}x{spec.short_mm}", spec.country)
        return QueryPlan(language=lang, target_sites=site_domains, queries=queries, search_links=links)


# ③ 백엔드를 호출해 후보 매물을 수집. ('어떻게 검색하는지'는 백엔드에 위임)
class Searcher:
    name, role = "Searcher", "검색 백엔드 호출 → 후보 매물 수집"
    think = "검색 방법은 백엔드(mock/gemini)에 맡기고, 결과(가격·URL)만 받아 모은다."

    def __init__(self, backend: SearchBackend):
        self.backend = backend

    def run(self, plan: QueryPlan, spec: Spec) -> List[RawListing]:
        return self.backend.search(plan, spec)


# ④ 단가·사이즈 톨러런스로 필터 + 중복 제거 + 사유 기록. (깐깐 모드)
class Validator:
    name, role = "Validator", "단가·사이즈 톨러런스 검증 + 중복 제거(깐깐)"
    think = "통과시키지 말고 흠을 찾는다: 단가 범위·사이즈 범위·재료·URL 유무를 점검."

    def run(self, listings: List[RawListing], spec: Spec) -> List[Judged]:
        judged: List[Judged] = []
        seen = set()
        for lst in listings:
            reasons: List[str] = []

            key = (lst.name.strip().lower(), lst.url.strip().lower())
            if key in seen:
                reasons.append("중복 매물")
            seen.add(key)

            if not (spec.price_min <= lst.price <= spec.price_max):
                reasons.append(
                    f"단가 범위 밖 ({lst.price} {lst.currency}, 허용 {spec.price_min}~{spec.price_max})"
                )
            if not (spec.long_min <= lst.long_mm <= spec.long_max):
                reasons.append(f"장변 범위 밖 ({lst.long_mm}mm, 허용 {spec.long_min}~{spec.long_max})")
            if not (spec.short_min <= lst.short_mm <= spec.short_max):
                reasons.append(f"단변 범위 밖 ({lst.short_mm}mm, 허용 {spec.short_min}~{spec.short_max})")
            if lst.material != spec.material:
                reasons.append(f"재료 불일치 ({lst.material})")
            if not lst.url:
                reasons.append("출처 URL 없음")

            judged.append(Judged(listing=lst, accepted=(len(reasons) == 0), reasons=reasons))
        return judged


# ⑤ 통과 매물을 표로 정리해 최종 보고서를 만든다.
class Reporter:
    name, role = "Reporter", "최종 보고서(단가·출처) 생성"
    think = "통과 매물을 단가 오름차순으로 정렬해 상품명·단가·사이즈·출처를 표로 만든다."

    def run(self, judged: List[Judged], spec: Spec) -> str:
        accepted = sorted(
            [j.listing for j in judged if j.accepted],
            key=lambda x: x.price,
        )
        rejected = [j for j in judged if not j.accepted]

        lines: List[str] = []
        lines.append("=" * 78)
        lines.append(f" 최종 보고서 — {spec.country} / {spec.material} pallet "
                     f"{spec.long_mm}x{spec.short_mm}mm")
        lines.append(f" 목표 단가 {spec.target_price} {spec.currency} "
                     f"(±{spec.price_tol_pct}% → {spec.price_min}~{spec.price_max}) | "
                     f"사이즈 ±{spec.size_tol_pct}%")
        lines.append("=" * 78)

        if not accepted:
            lines.append(" 조건을 만족하는 매물을 찾지 못했습니다. (톨러런스를 넓혀보세요)")
        else:
            lines.append(f" 조건 충족 매물 {len(accepted)}건:\n")
            for i, x in enumerate(accepted, 1):
                lines.append(f" {i}. {x.name}")
                lines.append(f"     단가 : {x.price} {x.currency}")
                lines.append(f"     사이즈: {x.long_mm} x {x.short_mm} mm")
                lines.append(f"     출처 : {x.source_site}")
                lines.append(f"     URL  : {x.url}")
                lines.append("")

        lines.append("-" * 78)
        lines.append(f" 검토 {len(judged)}건 중 통과 {len(accepted)}건 / 탈락 {len(rejected)}건")
        if rejected:
            lines.append(" [탈락 사유 요약]")
            for j in rejected:
                lines.append(f"   - {j.listing.name[:42]} … : {', '.join(j.reasons)}")
        lines.append("=" * 78)
        return "\n".join(lines)
