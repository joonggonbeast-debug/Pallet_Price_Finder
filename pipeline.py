# -*- coding: utf-8 -*-
"""
pipeline.py — 지휘자(orchestrator)의 '재사용 가능한' 버전.

CLI(main.py)와 웹서버(server.py)가 똑같이 쓰도록, 5개 에이전트를 순서대로 돌리고
각 단계의 입력/출력을 JSON으로 직렬화한 '실행 추적(trace)'을 돌려준다.

반환 형식:
  {
    "ok": bool,
    "backend": "mock"|"gemini",
    "error": "...",            # 실패 시
    "steps": [                 # 화면 0~? 에 그대로 매핑
       {"n":1,"agent":"SpecAgent","role":"...","think":"...",
        "input":{...},"output":{...},"kind":"spec"}, ...
    ],
    "report": "최종 보고서 텍스트",
  }
"""
from __future__ import annotations
from dataclasses import asdict
from typing import Dict

from backends import get_backend
from agents import SpecAgent, QueryPlanner, Searcher, Validator, Reporter


def run_and_trace(raw_inputs: Dict, backend_name: str = "mock",
                  api_key: str | None = None, model: str | None = None,
                  sites: list | None = None) -> Dict:
    steps = []

    def step(agent, kind, inp, out):
        steps.append({
            "n": len(steps) + 1,
            "agent": agent.name,
            "role": agent.role,
            "think": agent.think,
            "kind": kind,
            "input": inp,
            "output": out,
        })

    try:
        backend = get_backend(backend_name, api_key=api_key, model=model)
    except Exception as e:
        return {"ok": False, "error": str(e), "steps": [], "report": ""}

    try:
        # ① 입력 검증·정규화
        spec_agent = SpecAgent()
        spec = spec_agent.run(raw_inputs)
        step(spec_agent, "spec", {"사용자조건": raw_inputs}, asdict(spec))

        # ② 검색어 설계
        planner = QueryPlanner()
        plan = planner.run(spec, sites)
        step(planner, "plan",
             {"item": spec.item, "keyword": spec.keyword, "material": spec.material,
              "country": spec.country, "size": f"{spec.long_mm}x{spec.short_mm}"},
             asdict(plan))

        # ③ 검색·수집
        searcher = Searcher(backend)
        listings = searcher.run(plan, spec)
        step(searcher, "listings",
             {"queries": plan.queries, "backend": backend.name},
             [asdict(x) for x in listings])

        # ④ 필터·검증
        validator = Validator()
        judged = validator.run(listings, spec)
        step(validator, "judged",
             {"후보수": len(listings),
              "단가범위": [spec.price_min, spec.price_max],
              "장변범위": [spec.long_min, spec.long_max],
              "단변범위": [spec.short_min, spec.short_max]},
             [{"listing": asdict(j.listing), "accepted": j.accepted,
               "reasons": j.reasons} for j in judged])

        # ⑤ 보고서
        reporter = Reporter()
        report = reporter.run(judged, spec)
        accepted = [asdict(j.listing) for j in judged if j.accepted]
        step(reporter, "report",
             {"통과": len(accepted), "전체": len(judged)},
             {"accepted": accepted, "report": report})

        return {"ok": True, "backend": backend.name, "steps": steps, "report": report}

    except Exception as e:
        return {"ok": False, "error": str(e), "backend": backend.name,
                "steps": steps, "report": ""}
