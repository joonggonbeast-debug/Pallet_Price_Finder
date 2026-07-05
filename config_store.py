# -*- coding: utf-8 -*-
"""
config_store.py — 품목(탭)과 국가별 검색 사이트 설정을 config.json 에 저장/관리.

UI에서 추가/삭제한 내용이 여기에 영구 저장된다.
사이트 항목 형식: {"site": "alibaba.com", "tmpl": "<검색URL 템플릿, {q} 포함>"}
  - tmpl 이 비어 있으면 backends.SITE_SEARCH 의 기본 템플릿을 쓰고,
    그것도 없으면 Google 사이트 검색(site:도메인)으로 대체된다.
"""
from __future__ import annotations
import os
import json
import threading

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
_LOCK = threading.Lock()

# 기본 설정 — 실제로 가격을 조회할 수 있는 사이트들
DEFAULT_CONFIG = {
    "items": [
        {"id": "pallet",   "label": "팔레트", "keyword": "pallet",
         "materials": ["wood", "plastic"], "long": 1200, "short": 1000},
        {"id": "box",      "label": "박스", "keyword": "carton box",
         "materials": ["corrugated", "cardboard"], "long": 600, "short": 400},
        {"id": "vinylbag", "label": "비닐백", "keyword": "poly bag",
         "materials": ["LDPE", "HDPE", "PE"], "long": 500, "short": 350},
    ],
    "sites": {
        "China": [
            {"site": "alibaba.com"}, {"site": "made-in-china.com"},
            {"site": "1688.com"}, {"site": "globalsources.com"}, {"site": "dhgate.com"},
        ],
        "India": [
            {"site": "indiamart.com"}, {"site": "tradeindia.com"},
            {"site": "exportersindia.com"}, {"site": "alibaba.com"},
        ],
        "Vietnam": [
            {"site": "alibaba.com"}, {"site": "made-in-china.com"},
            {"site": "globalsources.com"},
        ],
    },
}


def load_config() -> dict:
    with _LOCK:
        if not os.path.exists(_CONFIG_PATH):
            _save(DEFAULT_CONFIG)
            return json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            with open(_CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
            cfg.setdefault("items", DEFAULT_CONFIG["items"])
            cfg.setdefault("sites", DEFAULT_CONFIG["sites"])
            return cfg
        except (json.JSONDecodeError, OSError):
            return json.loads(json.dumps(DEFAULT_CONFIG))


def _save(cfg: dict) -> None:
    with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def save_config(cfg: dict) -> dict:
    with _LOCK:
        _save(cfg)
        return cfg


def get_sites(country: str) -> list:
    cfg = load_config()
    return cfg["sites"].get(country, [])


# ---- 사이트 추가/삭제 ----
def add_site(country: str, site: str, tmpl: str = "") -> dict:
    country = (country or "").strip()
    site = (site or "").strip().lower().replace("https://", "").replace("http://", "").strip("/")
    if not country or not site:
        raise ValueError("국가와 사이트 도메인을 입력하세요.")
    cfg = load_config()
    arr = cfg["sites"].setdefault(country, [])
    if any(s.get("site") == site for s in arr):
        raise ValueError(f"이미 등록된 사이트입니다: {site}")
    entry = {"site": site}
    if tmpl.strip():
        entry["tmpl"] = tmpl.strip()
    arr.append(entry)
    return save_config(cfg)


def delete_site(country: str, site: str) -> dict:
    cfg = load_config()
    arr = cfg["sites"].get(country, [])
    cfg["sites"][country] = [s for s in arr if s.get("site") != site]
    return save_config(cfg)


# ---- 품목(탭) 추가/삭제 ----
def add_item(item: dict) -> dict:
    iid = (item.get("id") or "").strip()
    label = (item.get("label") or "").strip()
    keyword = (item.get("keyword") or "").strip()
    if not iid or not label or not keyword:
        raise ValueError("품목 id/label/keyword 는 필수입니다.")
    cfg = load_config()
    if any(it["id"] == iid for it in cfg["items"]):
        raise ValueError(f"이미 있는 품목 id 입니다: {iid}")
    cfg["items"].append({
        "id": iid, "label": label, "keyword": keyword,
        "materials": item.get("materials") or ["general"],
        "long": int(item.get("long") or 1000),
        "short": int(item.get("short") or 800),
    })
    return save_config(cfg)


def delete_item(iid: str) -> dict:
    cfg = load_config()
    cfg["items"] = [it for it in cfg["items"] if it["id"] != iid]
    return save_config(cfg)
