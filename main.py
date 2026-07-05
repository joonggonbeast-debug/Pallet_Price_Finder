# -*- coding: utf-8 -*-
"""
main.py — 지휘자(orchestrator). 5개 에이전트를 순서대로 호출하고,
          각 단계의 입력→출력(핸드오프)을 화면에 보여준다.

실행:
    python main.py                 # 대화형 입력, 목업 백엔드
    python main.py --backend gemini    # 실제 웹검색(제미나이) — GEMINI_API_KEY 필요

하네스 엔지니어링 포인트:
  - 이 파일이 '메인 루프(지휘자)'. 에이전트는 일만 하고, 순서/흐름은 여기서 통제한다.
  - 각 에이전트 사이에서 '앞의 출력 = 뒤의 입력'이 흐르는 걸 눈으로 확인하라.
"""
from __future__ import annotations
import sys
import io
import argparse
from dataclasses import asdict

# Windows 콘솔에서 한글/UTF-8 안전 출력
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass

from models import Spec, QueryPlan, RawListing, Judged
from backends import get_backend
from agents import SpecAgent, QueryPlanner, Searcher, Validator, Reporter


# ----------------------- 화면 출력 헬퍼 (핸드오프 시각화) -----------------------
def banner(step: int, agent) -> None:
    print()
    print("┌" + "─" * 76)
    print(f"│ [{step}] {agent.name}  —  {agent.role}")
    print(f"│ 💭 {agent.think}")
    print("└" + "─" * 76)


def show(label: str, value) -> None:
    print(f"  {label}:")
    text = _fmt(value)
    for line in text.splitlines():
        print(f"     {line}")


def _fmt(value) -> str:
    if isinstance(value, Spec):
        d = asdict(value)
        return "\n".join(f"{k} = {v}" for k, v in d.items())
    if isinstance(value, QueryPlan):
        d = asdict(value)
        return "\n".join(f"{k} = {v}" for k, v in d.items())
    if isinstance(value, list) and value and isinstance(value[0], RawListing):
        return "\n".join(f"- {x.name} | {x.price} {x.currency} | "
                         f"{x.long_mm}x{x.short_mm} | {x.source_site}" for x in value)
    if isinstance(value, list) and value and isinstance(value[0], Judged):
        out = []
        for j in value:
            mark = "통과" if j.accepted else "탈락"
            tail = "" if j.accepted else f" ({', '.join(j.reasons)})"
            out.append(f"[{mark}] {j.listing.name[:40]}{tail}")
        return "\n".join(out)
    return str(value)


# ----------------------- 사용자 입력 -----------------------
def collect_inputs(args) -> dict:
    if args.material:   # 인자로 다 줬으면 비대화형
        return dict(
            material=args.material, country=args.country,
            target_price=args.price, currency=args.currency, price_tol_pct=args.price_tol,
            long_mm=args.long_mm, short_mm=args.short_mm, size_tol_pct=args.size_tol,
        )
    print("=== 팔레트 현지가격 탐색 (입력) ===")
    material = ""
    while material not in ("wood", "plastic"):
        material = input("1) 재료 [wood/plastic]: ").strip().lower()
    country = input("2) 국가 [China/India/Vietnam ...]: ").strip() or "China"
    target_price = float(input("3) 목표 단가(숫자): ").strip())
    currency = (input("   통화 [USD/CNY ...] (기본 USD): ").strip() or "USD").upper()
    price_tol = float(input("4) 단가 톨러런스 %: ").strip())
    long_mm = int(input("5) 장변(mm): ").strip())
    short_mm = int(input("6) 단변(mm): ").strip())
    size_tol = float(input("7) 사이즈 톨러런스 %: ").strip())
    return dict(
        material=material, country=country, target_price=target_price, currency=currency,
        price_tol_pct=price_tol, long_mm=long_mm, short_mm=short_mm, size_tol_pct=size_tol,
    )


# ----------------------- 지휘자: 순차 파이프라인 -----------------------
def run_pipeline(raw_inputs: dict, backend_name: str) -> None:
    backend = get_backend(backend_name)
    print(f"\n▶ 검색 백엔드: {backend.name}")

    spec_agent = SpecAgent()
    planner = QueryPlanner()
    searcher = Searcher(backend)
    validator = Validator()
    reporter = Reporter()

    # ① 입력 검증·정규화
    banner(1, spec_agent)
    show("입력(사용자 조건)", raw_inputs)
    spec = spec_agent.run(raw_inputs)
    show("출력(정규화 Spec)", spec)

    # ② 검색어 설계
    banner(2, planner)
    show("입력(Spec)", f"{spec.material} / {spec.country} / {spec.long_mm}x{spec.short_mm}")
    plan = planner.run(spec)
    show("출력(QueryPlan)", plan)

    # ③ 검색·수집
    banner(3, searcher)
    show("입력(검색어)", "\n".join(plan.queries))
    listings = searcher.run(plan, spec)
    show(f"출력(후보 {len(listings)}건)", listings)

    # ④ 필터·검증
    banner(4, validator)
    show("입력(후보 + 허용범위)",
         f"후보 {len(listings)}건 / 단가 {spec.price_min}~{spec.price_max} / "
         f"장변 {spec.long_min}~{spec.long_max} / 단변 {spec.short_min}~{spec.short_max}")
    judged = validator.run(listings, spec)
    show("출력(판정)", judged)

    # ⑤ 보고서
    banner(5, reporter)
    show("입력(판정 결과)", f"통과 {sum(j.accepted for j in judged)}건 포함 {len(judged)}건")
    report = reporter.run(judged, spec)
    print()
    print(report)


def main():
    ap = argparse.ArgumentParser(description="중국/인도/베트남 팔레트 현지가격 탐색 (5-에이전트 하네스)")
    ap.add_argument("--backend", default="mock", choices=["mock", "gemini"],
                    help="검색 백엔드 (기본 mock)")
    # 비대화형 실행용 옵션 (안 주면 대화형 입력)
    ap.add_argument("--material", choices=["wood", "plastic"])
    ap.add_argument("--country", default="China")
    ap.add_argument("--price", type=float)
    ap.add_argument("--currency", default="USD")
    ap.add_argument("--price-tol", dest="price_tol", type=float, default=15)
    ap.add_argument("--long-mm", dest="long_mm", type=int)
    ap.add_argument("--short-mm", dest="short_mm", type=int)
    ap.add_argument("--size-tol", dest="size_tol", type=float, default=5)
    args = ap.parse_args()

    raw_inputs = collect_inputs(args)
    run_pipeline(raw_inputs, args.backend)


if __name__ == "__main__":
    main()
