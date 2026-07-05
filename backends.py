# -*- coding: utf-8 -*-
"""
backends.py — '검색 백엔드'를 갈아끼울 수 있게(pluggable) 분리한 부분.

③ Searcher 에이전트는 '어떻게 검색하는지'는 모르고, backend.search(...) 만 호출한다.

지원 백엔드:
  - mock   : 키 없이 가짜 매물 생성 (흐름 확인용)
  - gemini : Google 검색 그라운딩으로 실제 매물 검색 (Gemini API 키)
  - openai : 웹검색 도구로 실제 매물 검색 (OpenAI/GPT API 키)

키는 화면에서 입력해 전달하거나(api_key 인자), 환경변수로 줄 수 있다.
의존성 없이 표준 urllib 만 사용 → pip 설치 불필요.
"""
from __future__ import annotations
import os
import json
import random
import re
from typing import List
from urllib import request as urlrequest, error as urlerror

from models import QueryPlan, RawListing, Spec


# 국가별 대표 B2B 판매 사이트 (실제로 팔레트 가격을 조회할 수 있는 곳)
COUNTRY_SITES = {
    "China":   ["alibaba.com", "made-in-china.com", "1688.com", "globalsources.com", "dhgate.com"],
    "India":   ["indiamart.com", "tradeindia.com", "exportersindia.com", "alibaba.com"],
    "Vietnam": ["alibaba.com", "made-in-china.com", "globalsources.com"],
    "Indonesia": ["alibaba.com", "globalsources.com", "made-in-china.com"],
    "Thailand":  ["alibaba.com", "globalsources.com", "made-in-china.com"],
    "_default": ["alibaba.com", "globalsources.com", "made-in-china.com"],
}

# 사이트별 '검색 URL 템플릿' — {q} 자리에 URL 인코딩된 검색어가 들어간다.
SITE_SEARCH = {
    "alibaba.com":        "https://www.alibaba.com/trade/search?SearchText={q}",
    "made-in-china.com":  "https://www.made-in-china.com/multi-search/{q}/F1/1.html",
    "1688.com":           "https://s.1688.com/selloffer/offer_search.htm?keywords={q}",
    "globalsources.com":  "https://www.globalsources.com/searchList/products?query={q}",
    "dhgate.com":         "https://www.dhgate.com/wholesale/search.do?searchkey={q}",
    "indiamart.com":      "https://dir.indiamart.com/search.mp?ss={q}",
    "tradeindia.com":     "https://www.tradeindia.com/search.html?keyword={q}",
    "exportersindia.com": "https://www.exportersindia.com/search.php?term={q}",
}

# alibaba 공급국가 필터 (해당 국가 매물만 보기)
ALIBABA_COUNTRY = {"China": "CN", "India": "IN", "Vietnam": "VN",
                   "Indonesia": "ID", "Thailand": "TH", "Malaysia": "MY"}


def build_search_links(sites, query: str, country: str) -> List[dict]:
    """각 사이트에서 사용자 조건으로 바로 검색되는 실제 링크를 만든다.

    sites: [{"site": "alibaba.com", "tmpl"?: "...{q}..."}, ...] 또는 ["alibaba.com", ...]
    템플릿 우선순위: 항목 tmpl > 내장 SITE_SEARCH > Google 사이트 검색(site:도메인)
    """
    from urllib.parse import quote
    q = quote(query)
    links = []
    for s in sites:
        domain = s["site"] if isinstance(s, dict) else s
        tmpl = (s.get("tmpl") if isinstance(s, dict) else "") or SITE_SEARCH.get(domain)
        if tmpl:
            url = tmpl.format(q=q)
            if domain == "alibaba.com" and country in ALIBABA_COUNTRY:
                url += f"&country={ALIBABA_COUNTRY[country]}"  # 해당 국가 공급자만
        else:
            # 알 수 없는 사이트 → 구글 사이트 검색으로 대체 (어떤 사이트든 동작)
            url = f"https://www.google.com/search?q={q}+site:{domain}"
        links.append({"site": domain, "url": url})
    return links


# ---------------------------------------------------------------------------
# 공통 헬퍼 (실제 검색 백엔드 2종이 함께 사용)
# ---------------------------------------------------------------------------
def _site_of(url: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1) if m else ""


def build_search_prompt(plan: QueryPlan, spec: Spec) -> str:
    """LLM에게 줄 검색 지시문 (Gemini/OpenAI 공용)."""
    return (
        f"You are a sourcing assistant. Use web search to find REAL, currently-listed "
        f"{spec.material} {spec.keyword} products for sale in {spec.country}.\n"
        f"Target size: {spec.long_mm} x {spec.short_mm} mm "
        f"(acceptable {spec.long_min}-{spec.long_max} x {spec.short_min}-{spec.short_max} mm).\n"
        f"Target unit price: about {spec.target_price} {spec.currency} "
        f"(acceptable {spec.price_min}-{spec.price_max} {spec.currency}).\n"
        f"Prefer these sites: {', '.join(plan.target_sites)}.\n\n"
        "Return ONLY a JSON array (no markdown, no commentary). Each item must have keys:\n"
        '  "name", "price" (number, unit price), "currency", "long_mm" (int), '
        '"short_mm" (int), "source_site", "url".\n'
        "Only include items you actually found via search with a real product URL. "
        "If unsure of a numeric field, make your best estimate from the listing."
    )


def extract_listings(text: str, spec: Spec, sources: List[str] | None = None) -> List[RawListing]:
    """LLM 응답 텍스트에서 JSON 배열을 안전하게 뽑아 RawListing 으로 변환."""
    sources = sources or []
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []

    out: List[RawListing] = []
    for i, it in enumerate(arr):
        if not isinstance(it, dict):
            continue
        try:
            out.append(RawListing(
                name=str(it.get("name", "Unknown")),
                price=float(it.get("price", 0) or 0),
                currency=str(it.get("currency", spec.currency)),
                long_mm=int(float(it.get("long_mm", 0) or 0)),
                short_mm=int(float(it.get("short_mm", 0) or 0)),
                material=spec.material,
                source_site=str(it.get("source_site", "")) or _site_of(str(it.get("url", ""))),
                url=str(it.get("url", "")) or (sources[i] if i < len(sources) else ""),
                country=spec.country,
            ))
        except (TypeError, ValueError):
            continue
    return out


def _http_post_json(url: str, body: dict, headers: dict, label: str) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urlrequest.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    try:
        with urlrequest.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urlerror.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:400]
        raise RuntimeError(f"{label} API 오류 {e.code}: {detail}")
    except Exception as e:
        raise RuntimeError(f"{label} 호출 실패: {e}")


# ---------------------------------------------------------------------------
class SearchBackend:
    """모든 백엔드가 따라야 하는 인터페이스(계약)."""
    name = "base"

    def search(self, plan: QueryPlan, spec: Spec) -> List[RawListing]:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 1) 목업 백엔드 — 키 없이 즉시 실행. spec 주변에 그럴듯한 가짜 매물을 생성한다.
#    일부러 톨러런스를 벗어나는 매물도 섞어서 ④ Validator 가 할 일이 생기게 한다.
# ---------------------------------------------------------------------------
class MockBackend(SearchBackend):
    name = "mock"

    def search(self, plan: QueryPlan, spec: Spec) -> List[RawListing]:
        sites = plan.target_sites or COUNTRY_SITES.get(spec.country, COUNTRY_SITES["_default"])
        rnd = random.Random(hash((spec.material, spec.keyword, spec.country, int(spec.target_price))) & 0xFFFFFFFF)
        recipes = [
            (1.00, 1.00, 1.00), (0.92, 1.00, 1.00), (1.08, 1.00, 1.00), (0.70, 1.00, 1.00),
            (1.35, 1.00, 1.00), (1.00, 1.12, 1.00), (1.00, 1.00, 0.85), (1.02, 1.03, 0.98),
        ]
        suppliers = ["Shengda", "Greenpine", "EuroPack", "Anhui Co", "Huasu", "JoinTech", "DuraPak", "Saigon"]
        kw = spec.keyword.title()
        out: List[RawListing] = []
        for i, (pf, lf, sf) in enumerate(recipes):
            price = round(spec.target_price * pf * rnd.uniform(0.97, 1.03), 2)
            long_mm = int(round(spec.long_mm * lf / 10) * 10)
            short_mm = int(round(spec.short_mm * sf / 10) * 10)
            site = sites[i % len(sites)]
            supplier = suppliers[i % len(suppliers)]
            slug = f"{spec.material}-{spec.keyword.replace(' ', '-')}-{long_mm}x{short_mm}"
            out.append(RawListing(
                name=f"{supplier} {spec.material.title()} {kw} {long_mm}x{short_mm}mm",
                price=price, currency=spec.currency, long_mm=long_mm, short_mm=short_mm,
                material=spec.material, source_site=site,
                url=f"https://www.{site}/product/{slug}-{1000+i}.html", country=spec.country,
            ))
        return out


# ---------------------------------------------------------------------------
# 2) 제미나이 백엔드 — Google 검색 그라운딩으로 '실제' 매물을 찾는다.
# ---------------------------------------------------------------------------
class GeminiBackend(SearchBackend):
    name = "gemini"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("GEMINI_MODEL", "") or "gemini-2.5-flash").strip()
        if not self.api_key:
            raise RuntimeError("Gemini API 키가 없습니다. 화면에 키를 입력하거나 mock 을 쓰세요.")

    def search(self, plan: QueryPlan, spec: Spec) -> List[RawListing]:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model}:generateContent?key={self.api_key}")
        body = {
            "contents": [{"parts": [{"text": build_search_prompt(plan, spec)}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2},
        }
        payload = _http_post_json(url, body, {}, "Gemini")
        cand = (payload.get("candidates") or [{}])[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts)
        sources = []
        for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks") or []:
            uri = (ch.get("web") or {}).get("uri")
            if uri:
                sources.append(uri)
        return extract_listings(text, spec, sources)


# ---------------------------------------------------------------------------
# 3) OpenAI(GPT) 백엔드 — 웹검색 도구로 '실제' 매물을 찾는다. (Responses API)
# ---------------------------------------------------------------------------
class OpenAIBackend(SearchBackend):
    name = "openai"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = (api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("OPENAI_MODEL", "") or "gpt-4o").strip()
        if not self.api_key:
            raise RuntimeError("OpenAI API 키가 없습니다. 화면에 키를 입력하거나 mock 을 쓰세요.")

    def search(self, plan: QueryPlan, spec: Spec) -> List[RawListing]:
        url = "https://api.openai.com/v1/responses"
        body = {
            "model": self.model,
            "tools": [{"type": "web_search_preview"}],
            "input": build_search_prompt(plan, spec),
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = _http_post_json(url, body, headers, "OpenAI")
        text = _openai_text(payload)
        return extract_listings(text, spec)


def _openai_text(payload: dict) -> str:
    """Responses API 응답에서 출력 텍스트를 모두 모은다."""
    # 편의 필드
    if isinstance(payload.get("output_text"), str) and payload["output_text"]:
        return payload["output_text"]
    chunks = []
    for item in payload.get("output", []) or []:
        for c in item.get("content", []) or []:
            if c.get("type") in ("output_text", "text") and c.get("text"):
                chunks.append(c["text"])
    return "".join(chunks)


# 백엔드 선택 헬퍼
def get_backend(name: str, api_key: str | None = None, model: str | None = None) -> SearchBackend:
    name = (name or "mock").lower()
    if name == "mock":
        return MockBackend()
    if name == "gemini":
        return GeminiBackend(api_key=api_key, model=model)
    if name in ("openai", "gpt"):
        return OpenAIBackend(api_key=api_key, model=model)
    raise ValueError(f"알 수 없는 백엔드: {name} (mock | gemini | openai)")
