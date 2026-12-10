from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

from src.api.stratz_client import StratzClient, StratzError
from src.api.valve_client import ValveDatafeedClient
from src.config import (
    APP_VERSION,
    ASSETS_DIR,
    BRACKET_OPTIONS,
    GAME_MODES,
    GAME_MODES_BY_CODE,
    HERO_IMAGES_DIR,
    IMAGES_DIR,
    ITEM_IMAGES_DIR,
    AVATAR_IMAGES_DIR,
    POSITION_OPTIONS,
    PROJECT_ROOT,
    STRATZ_API_PORTAL_URL,
    STRATZ_LIMIT_PER_DAY,
    STRATZ_LIMIT_PER_HOUR,
    compute_average_team_rank,
    compute_position_meta_tier,
    format_relative_time,
    format_season_rank,
    get_stratz_token,
    normalize_steam_id32,
    save_stratz_token,
    steam_id32_to_64,
)
from src.database.db import DatabaseManager
from src.services.asset_manager import AssetManager
from src.services.draft_analyzer import (
    RANDOM_DRAFT_MODES,
    DraftSlotInput,
    evaluate_team_draft,
    generate_random_draft,
)
from src.services.draft_ml_model import predict_draft_win_probability
from src.services.draft_recommender import recommend_picks_for_slot
from src.services.match_analyzer import analyze_match_detailed, compute_team_error_analytics
from src.services.stats_hypothesis import resolve_team_lanes, run_team_hypothesis_tests
from src.services.sync_service import (
    BUILD_TIMELINE_EXCLUDE_SLUGS,
    DROPPED_ALWAYS_ITEM_IDS,
    DROPPED_ALWAYS_ITEM_SLUGS,
    SyncService,
)
from src.services.team_hero_ds import evaluate_player_pool_for_team

FRONTEND_DIR = PROJECT_ROOT / "frontend"

ROLE_LABELS: dict[int, str] = {
    1: "Carry",
    2: "Mid",
    3: "Offlane",
    4: "Soft Support",
    5: "Hard Support",
}


def _hero_slug(internal_name: str) -> str:
    s = (internal_name or "").strip().lower()
    return s[len("npc_dota_hero_"):] if s.startswith("npc_dota_hero_") else s


def _item_slug(internal_name: str) -> str:
    s = (internal_name or "").strip().lower()
    return s[len("item_"):] if s.startswith("item_") else s


def hero_icon_url(internal_name: str) -> str:
    slug = _hero_slug(internal_name)
    if not slug:
        return ""
    local = HERO_IMAGES_DIR / f"{slug}.png"
    if local.exists():
        return f"/media/heroes/{slug}.png"
    return f"https://cdn.fastly.steamstatic.com/apps/dota2/images/dota_react/heroes/{slug}.png"


def item_icon_url(internal_name: str) -> str:
    slug = _item_slug(internal_name)
    if not slug:
        return ""
    local = ITEM_IMAGES_DIR / f"{slug}.png"
    if local.exists():
        return f"/media/items/{slug}.png"
    return f"https://cdn.fastly.steamstatic.com/apps/dota2/images/dota_react/items/{slug}.png"


def _find_cached_avatar(steam_account_id: int) -> Path | None:
    sid = int(steam_account_id or 0)
    if sid <= 0:
        return None
    dirs = [AVATAR_IMAGES_DIR]
    fallback_dir = IMAGES_DIR / "avatars"
    if fallback_dir != AVATAR_IMAGES_DIR:
        dirs.append(fallback_dir)
    for d in dirs:
        for ext in ("jpg", "png", "jpeg", "webp"):
            p = d / f"{sid}.{ext}"
            if p.exists() and p.stat().st_size > 200:
                return p
    return None


def _normalize_avatar_urls(raw_url: str) -> list[str]:
    u = (raw_url or "").strip()
    if not u:
        return []
    if not u.startswith(("http://", "https://")):
        # STRATZ иногда хранит только Steam avatar hash
        clean = u.removesuffix("_full.jpg").removesuffix(".jpg")
        u = f"https://avatars.steamstatic.com/{clean}_full.jpg"
    urls = [u]
    if "avatars.steamstatic.com" in u:
        urls.append(u.replace("avatars.steamstatic.com", "avatars.fastly.steamstatic.com"))
    elif "avatars.fastly.steamstatic.com" in u:
        urls.append(u.replace("avatars.fastly.steamstatic.com", "avatars.steamstatic.com"))
    return list(dict.fromkeys(urls))


def avatar_icon_url(steam_account_id: int, avatar_url: str = "") -> str:
    sid = int(steam_account_id or 0)
    if sid <= 0:
        return ""
    if _find_cached_avatar(sid) is not None or (avatar_url or "").strip():
        return f"/api/avatar/{sid}"
    return ""


# ------------------------------------------------------------------
# Pydantic Request Models (module-level for FastAPI annotation resolution)
# ------------------------------------------------------------------
class MemberUpsertBody(BaseModel):
    steam_id: str = Field(..., min_length=1)
    custom_name: str = ""
    role_note: str = ""
    slot: int = 1


class MemberSlotBody(BaseModel):
    slot: int = Field(..., ge=0, le=5)
    swap: bool = True


class MemberRenameBody(BaseModel):
    custom_name: str = Field(..., min_length=1)
    role_note: str | None = None


class MemberHeroBody(BaseModel):
    hero_id: int = Field(..., ge=0)


class DraftEvaluateBody(BaseModel):
    game_mode: str = "ALL_PICK_RANKED"
    ally_slots: dict[int, int] = Field(default_factory=dict)   # {1: hero_id, ...}
    enemy_slots: dict[int, int] = Field(default_factory=dict)  # {1: hero_id, ...}
    enemy_hero_ids: list[int] = Field(default_factory=list)


class DraftRandomBody(BaseModel):
    game_mode: str = "ALL_PICK_RANKED"
    mode: str = "best_mixed"
    previous_hero_ids: dict[int, int] = Field(default_factory=dict)
    exclude_hero_ids: list[int] = Field(default_factory=list)
    for_enemies: bool = False


class DraftRecommendBody(BaseModel):
    game_mode: str = "ALL_PICK_RANKED"
    target_slot: int = Field(1, ge=1, le=5)
    ally_slots: dict[int, int] = Field(default_factory=dict)
    enemy_hero_ids: list[int] = Field(default_factory=list)


class SyncMatchesBody(BaseModel):
    target_matches: int = Field(500, ge=10, le=2000)
    team_only: bool = True
    min_team_players: int = Field(2, ge=1, le=5)


class SyncMatchupsBody(BaseModel):
    hero_ids: list[int] = Field(default_factory=list)


class TokenBody(BaseModel):
    token: str = ""


class AppearanceBody(BaseModel):
    theme: str = "dark"
    font_preset: str = "onest"


class AnalyticsRoleBody(BaseModel):
    steam_account_id: int = Field(..., gt=0)
    position: str = Field(..., min_length=1)  # POSITION_1..POSITION_5 | AUTO


class AdminLoginBody(BaseModel):
    password: str = ""


def create_app(
    db_path: Path | None = None,
    admin_password: str | None = None,
    lock_token_ui: bool | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Dota 2 Meta & Team Tracker Web",
        version=APP_VERSION,
        docs_url="/api/docs",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    db = DatabaseManager(db_path=db_path) if db_path is not None else DatabaseManager()
    sync_service = SyncService(db=db)
    assets = AssetManager()

    # Локальный TTL-кэш: срезы меты (6ч) и гайды героев (24ч) с автоочисткой и защитой от дублей запросов
    SLICE_META_TTL_SEC = 6 * 3600
    HERO_GUIDE_TTL_SEC = 24 * 3600
    hero_guide_locks_guard = threading.Lock()
    hero_guide_locks: dict[tuple[int, str], threading.Lock] = {}
    slice_refresh_lock = threading.Lock()
    slice_refresh_running: set[str] = set()
    slice_refresh_last_attempt: dict[str, float] = {}

    def _iso_age_seconds(iso_str: str) -> int | None:
        if not iso_str:
            return None
        try:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0, int(datetime.now(timezone.utc).timestamp() - dt.timestamp()))
        except Exception:
            return None

    def _check_or_refresh_slice(
        kind: str,
        game_mode: str = "ALL_PICK_RANKED",
        bracket: str = "ALL",
        position: str = "ALL",
        rank_tier: str = "IMMORTAL",
    ) -> dict[str, Any]:
        """
        Проверяет TTL (6ч) локального среза меты при переходе на вкладку:
        - Автоматически стирает протухшие (>24ч) кэшированные гайды героев.
        - Если срез устарел (>=6ч) и есть токен STRATZ — тихо запускает 1 фоновое обновление
          (с защитой от повторных вызовов), не блокируя рендер страницы.
        """
        try:
            db.prune_expired_hero_pro_builds(ttl_seconds=HERO_GUIDE_TTL_SEC)
        except Exception:
            pass

        tier_key = (rank_tier or "IMMORTAL").strip().upper()
        if tier_key not in ("IMMORTAL", "DIVINE", "OTHER"):
            tier_key = "IMMORTAL"
        storage_key = game_mode if tier_key == "IMMORTAL" else f"{game_mode}::{tier_key}"
        meta_key = f"last_sync_overview_meta_{storage_key}" if kind == "overview" else "last_sync_meta"
        last_iso = db.get_meta(meta_key, "")
        age_sec = _iso_age_seconds(last_iso)
        is_stale = (age_sec is None) or (age_sec >= SLICE_META_TTL_SEC)
        refresh_key = f"{kind}:{storage_key}:{bracket}:{position}"
        is_refreshing = False

        if is_stale and get_stratz_token() and db.get_heroes():
            now_m = time.monotonic()
            with slice_refresh_lock:
                already = refresh_key in slice_refresh_running
                last_try = slice_refresh_last_attempt.get(refresh_key, 0.0)
                if not already and (now_m - last_try) >= 300.0:
                    slice_refresh_running.add(refresh_key)
                    slice_refresh_last_attempt[refresh_key] = now_m
                    is_refreshing = True

                    def _bg_slice() -> None:
                        try:
                            if kind == "overview":
                                sync_service.sync_overview_role_meta(
                                    game_mode=game_mode, top_builds_per_role=5, rank_tier=tier_key
                                )
                            else:
                                sync_service.sync_meta(
                                    game_mode=game_mode, bracket_id=bracket, position_id=position
                                )
                        except Exception:
                            pass
                        finally:
                            with slice_refresh_lock:
                                slice_refresh_running.discard(refresh_key)

                    threading.Thread(target=_bg_slice, daemon=True, name=f"slice-{kind}").start()
                elif already:
                    is_refreshing = True

        return {
            "updated_label": format_relative_time(last_iso) if last_iso else "ещё не обновлялся",
            "age_seconds": age_sec,
            "ttl_hours": SLICE_META_TTL_SEC // 3600,
            "is_refreshing": is_refreshing,
        }

    # На Hugging Face Spaces (при старте контейнера с пустой БД) автоматически подтягиваем
    # справочники, 7k+ мету, 5 активных игроков и матчи команды в фоне.
    if os.getenv("SPACE_ID") or os.getenv("AUTO_SYNC_ON_EMPTY", "").strip().lower() in ("1", "true", "yes"):
        if not db.get_heroes() and get_stratz_token():
            def _bg_initial_sync() -> None:
                try:
                    sync_service.sync_all(game_mode="ALL_PICK_RANKED", include_constants=True)
                    sync_service.sync_team_matches(target_matches=500, team_only=True, min_team_players=2)
                except Exception:
                    pass

            threading.Thread(target=_bg_initial_sync, daemon=True, name="hf-initial-sync").start()

    # Режим защиты публичного сервера (на локальном ПК без ADMIN_PASSWORD всё открыто)
    effective_admin_pw = (admin_password if admin_password is not None else os.getenv("ADMIN_PASSWORD", "")).strip()
    effective_lock_token = (
        lock_token_ui
        if lock_token_ui is not None
        else (os.getenv("LOCK_TOKEN_UI", "").strip().lower() in ("1", "true", "yes"))
    )

    def _expected_admin_token() -> str:
        return hmac.new(
            effective_admin_pw.encode("utf-8"),
            b"dota-stratz-web-admin-v1",
            hashlib.sha256,
        ).hexdigest()

    def _is_admin(request: Request) -> bool:
        if not effective_admin_pw:
            return True
        supplied = (request.headers.get("X-Admin-Token") or "").strip()
        if not supplied:
            return False
        return hmac.compare_digest(supplied, _expected_admin_token())

    def _require_admin(request: Request) -> None:
        if not _is_admin(request):
            raise HTTPException(
                status_code=401,
                detail="Требуется вход администратора (вкладка «Настройки» → «Режим администратора»).",
            )

    def _auth_payload(request: Request) -> dict[str, bool]:
        return {
            "admin_required": bool(effective_admin_pw),
            "is_admin": _is_admin(request),
            "token_locked": effective_lock_token,
        }

    # Подключаем статику (фронтенд, локальные шрифты, иконки)
    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
    if (ASSETS_DIR / "fonts").exists():
        app.mount("/assets/fonts", StaticFiles(directory=str(ASSETS_DIR / "fonts")), name="fonts")
    if IMAGES_DIR.exists():
        app.mount("/media", StaticFiles(directory=str(IMAGES_DIR)), name="media")

    # ------------------------------------------------------------------
    # Entrypoint HTML & Healthcheck
    # ------------------------------------------------------------------
    @app.get("/health", include_in_schema=False)
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/avatar/{steam_account_id}", include_in_schema=False)
    def api_player_avatar(steam_account_id: int):
        cached = _find_cached_avatar(steam_account_id)
        if cached is not None:
            return FileResponse(str(cached), headers={"Cache-Control": "public, max-age=86400"})

        members = db.get_team_members()
        member = next((m for m in members if m.steam_account_id == steam_account_id), None)
        raw_url = (member.avatar_url if member else "") or db.get_meta(f"profile_avatar_{steam_account_id}", "")
        for url in _normalize_avatar_urls(raw_url):
            try:
                resp = requests.get(
                    url,
                    timeout=8.0,
                    headers={"User-Agent": "Mozilla/5.0 (Dota2MetaTracker)"},
                )
                ctype = (resp.headers.get("content-type") or "").lower()
                if resp.status_code == 200 and len(resp.content) > 200 and (
                    ctype.startswith("image/") or url.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                ):
                    ext = "png" if "png" in ctype else ("webp" if "webp" in ctype else "jpg")
                    try:
                        AVATAR_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
                        (AVATAR_IMAGES_DIR / f"{steam_account_id}.{ext}").write_bytes(resp.content)
                    except OSError:
                        pass
                    media = ctype.split(";")[0] if ctype.startswith("image/") else f"image/{'jpeg' if ext == 'jpg' else ext}"
                    return Response(
                        content=resp.content,
                        media_type=media,
                        headers={"Cache-Control": "public, max-age=86400"},
                    )
            except Exception:
                continue

        # Аккуратный SVG-монограмма-фоллбек, если у аккаунта нет аватарки или Steam CDN временно недоступен
        initial = ((member.custom_name if member else "") or "?").strip()[:1].upper() or "?"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<rect width="64" height="64" rx="12" fill="#1b2636"/>'
            f'<text x="32" y="41" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="26" font-weight="700">{initial}</text>'
            '</svg>'
        )
        return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"})

    @app.get("/", include_in_schema=False)
    def serve_index():
        idx = FRONTEND_DIR / "index.html"
        if idx.exists():
            return FileResponse(str(idx))
        return JSONResponse({"status": "ok", "message": "Dota 2 Meta & Team Tracker API is running."})

    # ------------------------------------------------------------------
    # Bootstrap, Auth & Reference Data
    # ------------------------------------------------------------------
    @app.post("/api/auth/login")
    def api_admin_login(body: AdminLoginBody) -> dict[str, Any]:
        if not effective_admin_pw:
            return {"ok": True, "admin_token": "", "is_admin": True}
        if not hmac.compare_digest(body.password.strip(), effective_admin_pw):
            raise HTTPException(status_code=401, detail="Неверный пароль администратора.")
        return {"ok": True, "admin_token": _expected_admin_token(), "is_admin": True}

    @app.get("/api/bootstrap")
    def api_bootstrap(request: Request) -> dict[str, Any]:
        heroes = db.get_heroes()
        members = db.get_team_members()
        return {
            "version": APP_VERSION,
            "has_token": bool(get_stratz_token()),
            "auth": _auth_payload(request),
            "stratz_portal_url": STRATZ_API_PORTAL_URL,
            "theme": db.get_meta("ui_theme", "dark"),
            "font_preset": db.get_meta("ui_font_preset", "onest"),
            "selected_game_mode": db.get_meta("selected_game_mode", "ALL_PICK_RANKED"),
            "last_sync_meta": format_relative_time(db.get_meta("last_sync_meta", "")),
            "last_sync_matches": format_relative_time(db.get_meta("last_sync_matches", "")),
            "game_modes": [{"code": g.code, "label": g.label} for g in GAME_MODES],
            "brackets": [{"code": b[0], "label": b[1]} for b in BRACKET_OPTIONS],
            "positions": [{"code": p[0], "label": p[1]} for p in POSITION_OPTIONS],
            "random_modes": [{"code": r[0], "label": r[1]} for r in RANDOM_DRAFT_MODES],
            "heroes": [
                {
                    "hero_id": h.hero_id,
                    "name": h.name,
                    "label": h.label,
                    "ru_name": h.ru_name,
                    "primary_attr": h.primary_attr,
                    "icon": hero_icon_url(h.name),
                }
                for h in sorted(heroes, key=lambda x: x.label.lower())
            ],
            "roster": [
                {
                    "steam_account_id": m.steam_account_id,
                    "steam_id64": str(steam_id32_to_64(m.steam_account_id)),
                    "custom_name": m.custom_name,
                    "role_note": m.role_note,
                    "slot": m.slot,
                    "selected_hero_id": m.selected_hero_id,
                    "avatar": avatar_icon_url(m.steam_account_id, m.avatar_url),
                }
                for m in members
            ],
        }

    # ------------------------------------------------------------------
    # 1. Overview Dashboard
    # ------------------------------------------------------------------
    @app.get("/api/overview")
    def api_overview(game_mode: str = "ALL_PICK_RANKED", rank_tier: str = "IMMORTAL") -> dict[str, Any]:
        patch = db.get_latest_patch()
        eff_mode = game_mode or "ALL_PICK_RANKED"
        eff_tier = (rank_tier or "IMMORTAL").strip().upper()
        if eff_tier not in ("IMMORTAL", "DIVINE", "OTHER"):
            eff_tier = "IMMORTAL"
        storage_key = eff_mode if eff_tier == "IMMORTAL" else f"{eff_mode}::{eff_tier}"

        # Если срез для Divine / Все остальные ещё ни разу не загружался — тихо загружаем сразу за 2 запроса (кэш 6ч)
        role_meta_raw = db.get_overview_role_meta(game_mode=storage_key, limit_per_role=8)
        if not any(role_meta_raw.values()) and eff_tier != "IMMORTAL" and get_stratz_token() and db.get_heroes():
            try:
                sync_service.sync_overview_role_meta(
                    game_mode=eff_mode, top_builds_per_role=5, rank_tier=eff_tier
                )
                role_meta_raw = db.get_overview_role_meta(game_mode=storage_key, limit_per_role=8)
            except Exception:
                pass

        slice_cache = _check_or_refresh_slice("overview", game_mode=eff_mode, rank_tier=eff_tier)
        all_matches = db.get_team_matches(game_mode=eff_mode, limit=500)
        five_stack = [m for m in all_matches if len(m.players) >= 5]
        small_party = [m for m in all_matches if 2 <= len(m.players) <= 4]

        five_wins = sum(1 for m in five_stack if m.is_victory)
        five_wr = round(five_wins / len(five_stack) * 100.0, 1) if five_stack else 0.0
        party_wins = sum(1 for m in small_party if m.is_victory)
        party_wr = round(party_wins / len(small_party) * 100.0, 1) if small_party else 0.0
        all_wins = sum(1 for m in all_matches if m.is_victory)
        all_wr = round(all_wins / len(all_matches) * 100.0, 1) if all_matches else 0.0

        stack_stats = {
            "five_matches": len(five_stack),
            "five_wins": five_wins,
            "five_losses": len(five_stack) - five_wins,
            "five_wr": five_wr,
            "party_matches": len(small_party),
            "party_wr": party_wr,
            "total_matches": len(all_matches),
            "total_wr": all_wr,
        }

        last_5stack = None
        if five_stack:
            lm = five_stack[0]
            last_5stack = {
                "match_id": lm.match_id,
                "is_victory": lm.is_victory,
                "duration_seconds": lm.duration_seconds,
                "verdict_tag": lm.verdict_tag,
                "verdict_reason": lm.verdict_reason,
                "avg_imp": lm.avg_imp,
                "start_timestamp": lm.start_timestamp,
                "players": [
                    {
                        "alias_name": p.alias_name,
                        "hero_name": p.hero_name,
                        "icon": hero_icon_url(p.hero_internal_name),
                        "kills": p.kills,
                        "deaths": p.deaths,
                        "assists": p.assists,
                        "imp": p.imp,
                    }
                    for p in lm.players
                ],
            }

        summaries = db.get_team_summaries(game_mode=game_mode)
        active_summaries = [s for s in summaries if 1 <= s.slot <= 5]
        avg_medal, avg_mmr, spread = compute_average_team_rank([s.season_rank for s in active_summaries])

        # Форма команды (общий винрейт команды за последние 10 командных матчей: 2+ своих в стаке, без соло-игр!)
        all_modes_party = db.get_team_matches(party_only=True, game_mode="ALL", limit=200)
        if not all_modes_party:
            all_modes_party = db.get_team_matches(game_mode="ALL", limit=200)

        def _form_slice(lst: list) -> dict[str, Any]:
            sub = lst[:10]
            rw = sum(1 for m in sub if m.is_victory)
            return {
                "recent_matches": len(sub),
                "recent_wins": rw,
                "recent_losses": len(sub) - rw,
                "recent_wr": round(rw / len(sub) * 100.0, 1) if sub else 0.0,
                "streak": ["W" if m.is_victory else "L" for m in sub],
            }

        form_ranked = _form_slice([m for m in all_modes_party if m.game_mode == "ALL_PICK_RANKED"])
        form_other = _form_slice([m for m in all_modes_party if m.game_mode != "ALL_PICK_RANKED"])
        form_all = _form_slice(all_modes_party)
        recent_default = form_ranked if form_ranked["recent_matches"] > 0 else form_all

        if not any(role_meta_raw.values()) and eff_mode != "ALL_PICK_RANKED":
            fallback_key = "ALL_PICK_RANKED" if eff_tier == "IMMORTAL" else f"ALL_PICK_RANKED::{eff_tier}"
            role_meta_raw = db.get_overview_role_meta(game_mode=fallback_key, limit_per_role=8)

        role_meta_out: dict[str, list[dict[str, Any]]] = {}
        for pos_id, entries in role_meta_raw.items():
            role_meta_out[pos_id] = [
                {
                    "hero_id": e.hero_id,
                    "hero_name": e.hero_name,
                    "icon": hero_icon_url(e.hero_internal_name),
                    "match_count": e.match_count,
                    "win_rate": e.win_rate,
                    "rating": e.rating,
                    "tier": e.tier,
                    "build_items": [
                        {
                            "item_name": bi.get("item_name", ""),
                            "avg_minute": bi.get("avg_minute", 0),
                            "icon": item_icon_url(bi.get("item_internal_name", "")),
                        }
                        for bi in (e.build_items or [])
                        if (bi.get("item_internal_name") or "") not in BUILD_TIMELINE_EXCLUDE_SLUGS
                        and int(bi.get("item_id") or 0) not in DROPPED_ALWAYS_ITEM_IDS
                    ][:5],
                }
                for e in entries
            ]

        return {
            "game_mode": game_mode,
            "rank_tier": eff_tier,
            "slice_cache": slice_cache,
            "patch": {
                "version": patch.version if patch else "—",
                "release_timestamp": patch.release_timestamp if patch else 0,
                "heroes_count": len(db.get_heroes()),
            },
            "stack_stats": stack_stats,
            "last_5stack": last_5stack,
            "avg_rank": {"medal": avg_medal, "mmr": avg_mmr, "spread": spread},
            "team_form": {
                "recent_matches": recent_default["recent_matches"],
                "recent_wins": recent_default["recent_wins"],
                "recent_losses": recent_default["recent_losses"],
                "recent_wr": recent_default["recent_wr"],
                "total_matches_db": len(all_matches),
                "streak": recent_default["streak"],
                "ranked": form_ranked,
                "other": form_other,
                "all": form_all,
            },
            "role_meta": role_meta_out,
            "team_summaries": [
                {
                    "slot": s.slot,
                    "role": ROLE_LABELS.get(s.slot, "Запас"),
                    "steam_account_id": s.steam_account_id,
                    "custom_name": s.custom_name or s.persona_name,
                    "persona_name": s.persona_name,
                    "rank": format_season_rank(s.season_rank),
                    "win_rate": s.win_rate,
                    "match_count": s.match_count,
                    "avatar": avatar_icon_url(s.steam_account_id, s.avatar_url),
                    "selected_hero_name": s.selected_hero_name,
                    "selected_hero_icon": hero_icon_url(s.selected_hero_internal_name),
                    "top_hero_name": s.top_hero_name,
                    "top_hero_icon": hero_icon_url(s.top_hero_internal_name),
                }
                for s in summaries
                if 1 <= s.slot <= 5
            ],
        }

    # ------------------------------------------------------------------
    # 2. Meta & Item Builds
    # ------------------------------------------------------------------
    @app.get("/api/meta")
    def api_meta(
        game_mode: str = "ALL_PICK_RANKED",
        bracket: str = "ALL",
        position: str = "ALL",
    ) -> dict[str, Any]:
        slice_cache = _check_or_refresh_slice("meta", game_mode=game_mode, bracket=bracket, position=position)
        rows = db.get_meta_stats(game_mode=game_mode, bracket_id=bracket, position_id=position)
        total_picks = sum(r.match_count for r in rows)
        role_shares: dict[int, dict[str, float]] = {}
        if position != "ALL":
            rm = db.get_overview_role_meta(game_mode=game_mode, limit_per_role=200)
            if not any(rm.values()) and game_mode != "ALL_PICK_RANKED":
                rm = db.get_overview_role_meta(game_mode="ALL_PICK_RANKED", limit_per_role=200)
            hero_tot: dict[int, int] = {}
            hero_pos: dict[int, dict[str, int]] = {}
            for pos_id, entries in rm.items():
                for e in entries:
                    mc = max(0, int(e.match_count or 0))
                    hero_tot[e.hero_id] = hero_tot.get(e.hero_id, 0) + mc
                    hero_pos.setdefault(e.hero_id, {})[pos_id] = mc
            for hid, tot in hero_tot.items():
                if tot > 0:
                    role_shares[hid] = {
                        pid: (cnt / tot) * 100.0 for pid, cnt in hero_pos.get(hid, {}).items()
                    }

        out: list[dict[str, Any]] = []
        for r in rows:
            share = role_shares.get(r.hero_id, {}).get(position) if position != "ALL" else None
            tier, sort_score, is_off_role = compute_position_meta_tier(
                win_rate=r.win_rate,
                match_count=r.match_count,
                total_slice_picks=total_picks,
                win_rate_delta=r.win_rate_delta,
                position_id=position,
                hero_role_share_pct=share,
            )
            out.append(
                {
                    "hero_id": r.hero_id,
                    "hero_name": r.hero_name,
                    "icon": hero_icon_url(r.hero_internal_name),
                    "primary_attr": r.primary_attr,
                    "match_count": r.match_count,
                    "win_rate": r.win_rate,
                    "pick_rate": r.pick_rate,
                    "win_rate_delta": r.win_rate_delta,
                    "tier": tier,
                    "sort_score": round(sort_score, 2),
                    "is_off_role": is_off_role,
                    "role_share_pct": round(share, 1) if share is not None else None,
                }
            )
        out.sort(key=lambda x: x["sort_score"], reverse=True)
        return {
            "game_mode": game_mode,
            "bracket": bracket,
            "position": position,
            "total_heroes": len(out),
            "slice_cache": slice_cache,
            "rows": out,
        }

    BRACKET_LABELS: dict[str, str] = {
        "IMMORTAL": "Immortal 7k+",
        "DIVINE": "Divine",
        "ANCIENT": "Ancient",
        "LEGEND": "Legend",
        "ARCHON": "Archon",
        "CRUSADER": "Crusader",
        "GUARDIAN": "Guardian",
        "HERALD": "Herald",
        "OTHER": "Все остальные (Herald–Ancient)",
        "DIVINE_IMMORTAL": "Divine – Immortal",
        "LEGEND_ANCIENT": "Legend – Ancient",
        "CRUSADER_ARCHON": "Crusader – Archon",
        "HERALD_GUARDIAN": "Herald – Guardian",
        "ALL": "Все ранги",
    }

    def _normalize_guide_bracket(raw_bracket: str) -> str:
        b = (raw_bracket or "IMMORTAL").strip().upper()
        if b in BRACKET_LABELS:
            return b
        return "IMMORTAL"

    def _season_rank_to_bracket(season_rank: int | None) -> str:
        if not season_rank or season_rank < 10:
            return "IMMORTAL"
        tier = int(season_rank) // 10
        return {
            1: "HERALD",
            2: "GUARDIAN",
            3: "CRUSADER",
            4: "ARCHON",
            5: "LEGEND",
            6: "ANCIENT",
            7: "DIVINE",
        }.get(tier, "IMMORTAL")

    @app.get("/api/meta/hero/{hero_id}/builds")
    def api_hero_builds(
        hero_id: int,
        bracket: str = "IMMORTAL",
        position: str = "AUTO",
        game_mode: str = "ALL_PICK_RANKED",
    ) -> dict[str, Any]:
        eff_mode = game_mode or "ALL_PICK_RANKED"
        eff_bracket = _normalize_guide_bracket(bracket)
        bracket_label = BRACKET_LABELS.get(eff_bracket, eff_bracket)

        # 1. Доли и статистика героя по всем 5 позициям с учётом выбранного брекета
        if eff_bracket == "DIVINE":
            rm_key = f"{eff_mode}::DIVINE"
        elif eff_bracket in ("OTHER", "ANCIENT", "LEGEND", "ARCHON", "CRUSADER", "GUARDIAN", "HERALD", "LEGEND_ANCIENT", "CRUSADER_ARCHON", "HERALD_GUARDIAN"):
            rm_key = f"{eff_mode}::OTHER"
        else:
            rm_key = eff_mode

        rm = db.get_overview_role_meta(game_mode=rm_key, limit_per_role=200)
        if not any(rm.values()) and eff_bracket in ("DIVINE", "OTHER") and get_stratz_token() and db.get_heroes():
            try:
                sync_service.sync_overview_role_meta(game_mode=eff_mode, top_builds_per_role=5, rank_tier=eff_bracket)
                rm = db.get_overview_role_meta(game_mode=rm_key, limit_per_role=200)
            except Exception:
                pass
        if not any(rm.values()):
            rm = db.get_overview_role_meta(game_mode=eff_mode, limit_per_role=200)
        if not any(rm.values()) and eff_mode != "ALL_PICK_RANKED":
            rm = db.get_overview_role_meta(game_mode="ALL_PICK_RANKED", limit_per_role=200)

        pos_counts: dict[str, int] = {}
        pos_entry_map: dict[str, Any] = {}
        for pid in ("POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"):
            e = next((x for x in (rm.get(pid) or []) if x.hero_id == hero_id), None)
            if e is not None:
                pos_counts[pid] = max(0, int(e.match_count or 0))
                pos_entry_map[pid] = e

        tot_pos_g = sum(pos_counts.values())
        position_shares: list[dict[str, Any]] = []
        for idx_p, pid in enumerate(("POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"), start=1):
            e = pos_entry_map.get(pid)
            mc = pos_counts.get(pid, 0)
            sh = round((mc / tot_pos_g) * 100.0, 1) if tot_pos_g > 0 else 0.0
            # Если в meta_stats есть точный срез для конкретного ранга (напр. Ancient / Legend / All) — берём WR оттуда
            exact_wr = round(float(e.win_rate), 1) if e is not None else None
            if eff_bracket in ("ANCIENT", "LEGEND", "ARCHON", "CRUSADER", "GUARDIAN", "HERALD", "ALL"):
                m_rows = db.get_meta_stats(game_mode=eff_mode, bracket_id=eff_bracket, position_id=pid)
                mr = next((x for x in m_rows if x.hero_id == hero_id), None)
                if mr is not None and mr.match_count > 0:
                    exact_wr = round(float(mr.win_rate), 1)
            position_shares.append(
                {
                    "slot": idx_p,
                    "position_id": pid,
                    "role_name": ROLE_LABELS[idx_p],
                    "match_count": mc,
                    "share_pct": sh,
                    "win_rate": exact_wr,
                    "tier": str(e.tier) if e is not None else "",
                }
            )

        valid_positions = {"POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"}
        if position in valid_positions:
            eff_pos = position
        elif pos_counts:
            eff_pos = max(pos_counts.items(), key=lambda kv: kv[1])[0]
        else:
            eff_pos = "POSITION_1"

        # 2. Локальный TTL-кэш (24ч) с ключом по точному брекету -> если нет или старая версия (<3), тихо парсим за 1 запрос STRATZ!
        pro_build, raw_payload, age_sec = db.get_hero_pro_build_bundle(
            hero_id=hero_id,
            bracket_basic=eff_bracket,
            position_id=eff_pos,
            ttl_seconds=HERO_GUIDE_TTL_SEC,
        )
        auto_fetched = False
        needs_fetch = (pro_build is None) or (int(raw_payload.get("guide_v") or 0) < 3)
        if needs_fetch and get_stratz_token() and db.get_heroes():
            lock_key = (int(hero_id), f"{eff_bracket}:{eff_pos}")
            with hero_guide_locks_guard:
                lk = hero_guide_locks.setdefault(lock_key, threading.Lock())
            with lk:
                pro_build, raw_payload, age_sec = db.get_hero_pro_build_bundle(
                    hero_id=hero_id,
                    bracket_basic=eff_bracket,
                    position_id=eff_pos,
                    ttl_seconds=HERO_GUIDE_TTL_SEC,
                )
                if (pro_build is None) or (int(raw_payload.get("guide_v") or 0) < 3):
                    try:
                        rep = sync_service.sync_hero_pro_build(
                            hero_id=hero_id,
                            bracket_basic=eff_bracket,
                            position_id=eff_pos,
                        )
                        if rep.ok:
                            auto_fetched = True
                            pro_build, raw_payload, age_sec = db.get_hero_pro_build_bundle(
                                hero_id=hero_id,
                                bracket_basic=eff_bracket,
                                position_id=eff_pos,
                                ttl_seconds=HERO_GUIDE_TTL_SEC,
                            )
                    except Exception:
                        pass

        # 3. Стадии предметов (Early / Core / Late) из кэша сборок со строгим фильтром ценности (без капель и стартовой мелочи)
        rows = db.get_hero_item_builds(hero_id=hero_id, bracket_id=eff_bracket, position_id=eff_pos, limit=40)
        if not rows:
            rows = db.get_hero_item_builds(hero_id=hero_id, bracket_id="DIVINE_IMMORTAL", position_id=eff_pos, limit=40)
        if not rows:
            rows = db.get_hero_item_builds(hero_id=hero_id, bracket_id="ALL", position_id="ALL", limit=40)

        stages: dict[str, list[dict[str, Any]]] = {"early": [], "core": [], "late": []}
        for it in rows:
            if it.item_id in DROPPED_ALWAYS_ITEM_IDS or (it.item_internal_name or "") in BUILD_TIMELINE_EXCLUDE_SLUGS:
                continue
            m = float(it.avg_minute or 0.0)
            st = "early" if m < 15.0 else ("core" if m <= 28.0 else "late")
            stages[st].append(
                {
                    "item_id": it.item_id,
                    "item_name": it.item_name,
                    "icon": item_icon_url(it.item_internal_name),
                    "avg_minute": round(it.avg_minute, 1),
                    "win_rate": it.win_rate,
                    "match_count": it.match_count,
                }
            )

        pro_dict = None
        if pro_build:
            sorted_talents = sorted(pro_build.talents, key=lambda t: int(t.level), reverse=True)
            pro_dict = {
                "position_id": pro_build.position_id,
                "bracket_key": eff_bracket,
                "bracket_label": bracket_label,
                "match_count": pro_build.match_count,
                "win_rate": pro_build.win_rate,
                "starting_items": [
                    {
                        "item_name": x.item_name,
                        "icon": item_icon_url(x.item_internal_name),
                        "win_rate": x.win_rate,
                    }
                    for x in pro_build.starting_items
                    if x.item_id not in DROPPED_ALWAYS_ITEM_IDS and (x.item_internal_name or "") not in DROPPED_ALWAYS_ITEM_SLUGS
                ][:7],
                "core_items": [
                    {
                        "item_name": x.item_name,
                        "icon": item_icon_url(x.item_internal_name),
                        "avg_minute": round(x.avg_minute),
                        "win_rate": x.win_rate,
                        "match_count": x.match_count,
                    }
                    for x in pro_build.core_items
                    if x.item_id not in DROPPED_ALWAYS_ITEM_IDS and (x.item_internal_name or "") not in BUILD_TIMELINE_EXCLUDE_SLUGS
                ][:9],
                "situational_items": [
                    {
                        "item_name": x.item_name,
                        "icon": item_icon_url(x.item_internal_name),
                        "avg_minute": round(x.avg_minute),
                        "win_rate": x.win_rate,
                        "match_count": x.match_count,
                    }
                    for x in pro_build.situational_items
                    if x.item_id not in DROPPED_ALWAYS_ITEM_IDS and (x.item_internal_name or "") not in BUILD_TIMELINE_EXCLUDE_SLUGS
                ][:8],
                "skill_order": [
                    {
                        "level": sk.level,
                        "ability_id": sk.ability_id,
                        "ability_name": sk.ability_name,
                        "ability_slug": sk.ability_slug,
                        "icon": f"https://cdn.fastly.steamstatic.com/apps/dota2/images/dota_react/abilities/{sk.ability_slug}.png" if sk.ability_slug else "",
                    }
                    for sk in pro_build.skill_order[:10]
                ],
                "talents": [
                    {
                        "level": t.level,
                        "left": {"name": t.left.label, "pick_rate": t.left.pick_pct, "win_rate": t.left.win_rate},
                        "right": {"name": t.right.label, "pick_rate": t.right.pick_pct, "win_rate": t.right.win_rate},
                    }
                    for t in sorted_talents
                ],
            }

        pro_examples_out = []
        for ex in raw_payload.get("pro_examples") or []:
            pro_examples_out.append(
                {
                    "match_id": ex.get("match_id", 0),
                    "player_name": ex.get("player_name", "Immortal"),
                    "is_pro": bool(ex.get("is_pro")),
                    "pro_team": ex.get("pro_team", ""),
                    "rank": format_season_rank(ex.get("actual_rank")),
                    "position_id": ex.get("position_id", ""),
                    "is_victory": bool(ex.get("is_victory")),
                    "duration_seconds": int(ex.get("duration_seconds") or 0),
                    "kills": int(ex.get("kills") or 0),
                    "deaths": int(ex.get("deaths") or 0),
                    "assists": int(ex.get("assists") or 0),
                    "last_hits": int(ex.get("last_hits") or 0),
                    "gpm": int(ex.get("gpm") or 0),
                    "xpm": int(ex.get("xpm") or 0),
                    "networth": int(ex.get("networth") or 0),
                    "hero_damage": int(ex.get("hero_damage") or 0),
                    "imp": int(ex.get("imp") or 0),
                    "items": [
                        {
                            "item_name": it.get("item_name", ""),
                            "icon": item_icon_url(it.get("item_internal_name", "")),
                        }
                        for it in (ex.get("items") or [])
                    ],
                    "stratz_url": f"https://stratz.com/matches/{ex.get('match_id', 0)}",
                }
            )

        def _enrich_mu(lst: list[dict]) -> list[dict]:
            return [
                {
                    "hero_id": x.get("hero_id", 0),
                    "hero_name": x.get("hero_name", ""),
                    "icon": hero_icon_url(x.get("hero_internal_name", "")),
                    "synergy": x.get("synergy", 0.0),
                    "match_count": x.get("match_count", 0),
                }
                for x in (lst or [])
            ]

        matchups_out = {
            "good_against": _enrich_mu(raw_payload.get("good_against") or []),
            "bad_against": _enrich_mu(raw_payload.get("bad_against") or []),
            "best_with": _enrich_mu(raw_payload.get("best_with") or []),
        }

        if age_sec is None:
            age_lbl = "нет кэша"
        elif age_sec < 60:
            age_lbl = "только что"
        elif age_sec < 3600:
            age_lbl = f"{age_sec // 60} мин назад"
        else:
            age_lbl = f"{age_sec // 3600} ч назад"

        return {
            "hero_id": hero_id,
            "bracket_key": eff_bracket,
            "bracket_label": bracket_label,
            "position_id": eff_pos,
            "position_shares": position_shares,
            "stages": stages,
            "pro_build": pro_dict,
            "pro_examples": pro_examples_out,
            "matchups": matchups_out,
            "cache_info": {
                "cached": (pro_build is not None) and (not auto_fetched),
                "auto_fetched": auto_fetched,
                "age_seconds": age_sec,
                "age_label": age_lbl,
                "ttl_hours": HERO_GUIDE_TTL_SEC // 3600,
            },
        }

    # ------------------------------------------------------------------
    # 3. Team Roster & Player Hero Synergy Analysis
    # ------------------------------------------------------------------
    @app.get("/api/team")
    def api_team(game_mode: str = "ALL_PICK_RANKED") -> dict[str, Any]:
        summaries = db.get_team_summaries(game_mode=game_mode)
        slots: dict[int, dict[str, Any] | None] = {s: None for s in range(1, 6)}
        reserve: list[dict[str, Any]] = []
        for s in summaries:
            payload = {
                "steam_account_id": s.steam_account_id,
                "steam_id64": str(steam_id32_to_64(s.steam_account_id)),
                "custom_name": s.custom_name or s.persona_name,
                "persona_name": s.persona_name,
                "role_note": s.role_note,
                "slot": s.slot,
                "role": ROLE_LABELS.get(s.slot, "Запас"),
                "rank": format_season_rank(s.season_rank),
                "season_rank": s.season_rank,
                "rank_bracket": _season_rank_to_bracket(s.season_rank),
                "match_count": s.match_count,
                "win_rate": s.win_rate,
                "avatar": avatar_icon_url(s.steam_account_id, s.avatar_url),
                "selected_hero_id": s.selected_hero_id,
                "selected_hero_name": s.selected_hero_name,
                "selected_hero_icon": hero_icon_url(s.selected_hero_internal_name),
                "selected_hero_wr": s.selected_hero_wr,
                "selected_hero_matches": s.selected_hero_matches,
                "top_hero_name": s.top_hero_name,
                "top_hero_icon": hero_icon_url(s.top_hero_internal_name),
            }
            if 1 <= s.slot <= 5 and slots[s.slot] is None:
                slots[s.slot] = payload
            else:
                reserve.append(payload)
        return {"game_mode": game_mode, "slots": slots, "reserve": reserve}

    @app.get("/api/team/player/{steam_id}/pool")
    def api_player_pool(steam_id: int, game_mode: str = "ALL_PICK_RANKED") -> dict[str, Any]:
        summaries = db.get_team_summaries(game_mode=game_mode)
        player = next((s for s in summaries if s.steam_account_id == steam_id), None)
        if player is None:
            raise HTTPException(status_code=404, detail="Игрок не найден в составе команды.")
        stats = db.get_player_hero_stats(steam_id, game_mode, limit=120)
        teammate_picks = [
            (s.custom_name or s.persona_name or str(s.steam_account_id), s.selected_hero_id, s.selected_hero_name)
            for s in summaries
            if s.steam_account_id != steam_id and 1 <= s.slot <= 5 and s.selected_hero_id > 0
        ]
        insights = evaluate_player_pool_for_team(
            db=db,
            player=player,
            pool=stats,
            teammate_picks=teammate_picks,
            game_mode=game_mode,
        )
        rows = []
        for hs in stats:
            ins = insights.get(hs.hero_id)
            rows.append(
                {
                    "hero_id": hs.hero_id,
                    "hero_name": hs.hero_name,
                    "icon": hero_icon_url(hs.hero_internal_name),
                    "match_count": hs.match_count,
                    "win_count": hs.win_count,
                    "win_rate": hs.win_rate,
                    "meta_win_rate": ins.meta_wr if ins is not None else hs.meta_win_rate,
                    "meta_tier": ins.meta_tier if ins else "",
                    "role_fit": ins.role_fit if ins is not None else True,
                    "role_share_pct": ins.role_share_pct if ins else None,
                    "main_role_name": ins.main_role_name if ins else "",
                    "is_picked": hs.hero_id == player.selected_hero_id,
                    "experience_label": ins.experience_label if ins else "",
                    "bayes_wr": ins.bayes_wr if ins else hs.win_rate,
                    "team_games": ins.team_games if ins else 0,
                    "team_wr": ins.team_wr if ins else None,
                    "synergy_short": ins.synergy_short if ins else "—",
                    "synergy_score": ins.synergy_score if ins else 0.0,
                    "score": ins.ds_score if ins else 50,
                    "verdict_label": ins.verdict_label if ins else "—",
                    "verdict_color": ins.verdict_color if ins else "#94a3b8",
                    "meta_label": ins.meta_label if ins else "",
                    "highlights": ins.highlights if ins else [],
                }
            )
        return {
            "steam_account_id": steam_id,
            "player_name": player.custom_name or player.persona_name,
            "slot": player.slot,
            "position_id": f"POSITION_{player.slot}" if 1 <= player.slot <= 5 else "ALL",
            "role_name": ROLE_LABELS.get(player.slot, "Запас"),
            "selected_hero_id": player.selected_hero_id,
            "rows": rows,
        }

    def _maybe_autosync_active_player(steam_account_id: int, slot: int, game_mode: str = "ALL_PICK_RANKED") -> bool:
        """
        Подгружает статистику игрока из STRATZ только когда он попадает в активный состав (POS 1–5)
        и у него ещё нет кэшированных данных в локальной БД. Для запаса (slot=0) ничего не грузит.
        """
        if not (1 <= int(slot) <= 5) or not get_stratz_token():
            return False
        existing = db.get_player_hero_stats(steam_account_id, game_mode=game_mode, limit=1)
        if existing:
            return False
        try:
            rep = sync_service.sync_team(game_mode=game_mode, steam_account_ids=[steam_account_id])
            return bool(rep.ok and rep.team_players_updated > 0)
        except Exception:
            return False

    @app.post("/api/team/member")
    def api_upsert_member(body: MemberUpsertBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        try:
            sid32 = normalize_steam_id32(body.steam_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        slot = body.slot if 0 <= body.slot <= 5 else 0
        name = body.custom_name.strip() or f"Игрок {sid32}"
        role_note = body.role_note.strip() or (f"POS {slot} · {ROLE_LABELS[slot]}" if 1 <= slot <= 5 else "Запас")
        db.add_or_update_team_member(
            sid32,
            name,
            role_note,
            slot=slot,
            allow_reserve=(slot == 0),
            swap_if_occupied=True,
        )
        synced = _maybe_autosync_active_player(sid32, slot)
        return {
            "ok": True,
            "steam_account_id": sid32,
            "steam_id64": str(steam_id32_to_64(sid32)),
            "slot": slot,
            "synced_player": synced,
        }

    @app.patch("/api/team/member/{steam_id}/slot")
    def api_set_member_slot(steam_id: int, body: MemberSlotBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        db.set_team_member_slot(steam_id, body.slot, swap=body.swap)
        synced = _maybe_autosync_active_player(steam_id, body.slot)
        return {"ok": True, "slot": body.slot, "synced_player": synced}

    @app.patch("/api/team/member/{steam_id}/rename")
    def api_rename_member(steam_id: int, body: MemberRenameBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        db.rename_team_member(steam_id, body.custom_name, body.role_note)
        return {"ok": True}

    @app.patch("/api/team/member/{steam_id}/hero")
    def api_set_member_hero(steam_id: int, body: MemberHeroBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        db.set_team_member_hero(steam_id, body.hero_id)
        return {"ok": True}

    @app.delete("/api/team/member/{steam_id}")
    def api_delete_member(steam_id: int, request: Request) -> dict[str, Any]:
        _require_admin(request)
        db.remove_team_member(steam_id)
        return {"ok": True}

    # ------------------------------------------------------------------
    # 4. Matches & Role-Calibrated Team Error Analytics
    # ------------------------------------------------------------------
    def _query_filtered_matches(scope: str, steam_id: int, game_mode: str, limit: int):
        return db.get_team_matches(
            steam_account_id=steam_id if (scope == "PLAYER" and steam_id > 0) else None,
            party_only=(scope == "PARTY"),
            min_team_players=5 if scope == "STACK5" else (2 if scope == "PARTY" else 1),
            game_mode=game_mode or "ALL",
            limit=max(1, min(2000, int(limit))),
        )

    @app.get("/api/matches")
    def api_matches(
        scope: str = "ALL",
        steam_id: int = 0,
        game_mode: str = "ALL_PICK_RANKED",
        limit: int = 2000,
    ) -> dict[str, Any]:
        matches = _query_filtered_matches(scope, steam_id, game_mode, limit)
        total_in_db = db.count_team_matches()
        wins = sum(1 for m in matches if m.is_victory)
        party_cnt = sum(1 for m in matches if len(m.players) >= 2)
        return {
            "shown": len(matches),
            "total_in_db": total_in_db,
            "wins": wins,
            "win_rate": round(wins / len(matches) * 100.0, 1) if matches else 0.0,
            "party_count": party_cnt,
            "last_sync": format_relative_time(db.get_meta("last_sync_matches", "")),
            "matches": [
                {
                    "match_id": m.match_id,
                    "is_victory": m.is_victory,
                    "team_is_radiant": m.team_is_radiant,
                    "start_timestamp": m.start_timestamp,
                    "duration_seconds": m.duration_seconds,
                    "game_mode": m.game_mode,
                    "actual_rank": format_season_rank(m.actual_rank),
                    "verdict_tag": m.verdict_tag,
                    "verdict_reason": m.verdict_reason,
                    "draft_wr_pct": m.draft_wr_pct,
                    "avg_imp": m.avg_imp,
                    "lanes": {
                        "easy": resolve_team_lanes(m)[0],
                        "mid": resolve_team_lanes(m)[1],
                        "hard": resolve_team_lanes(m)[2],
                        "top": m.top_lane,
                        "bot": m.bot_lane,
                    },
                    "stack_size": len(m.players),
                    "who_played": ", ".join(p.alias_name for p in m.players),
                }
                for m in matches
            ],
        }

    def _load_analytics_role_overrides() -> tuple[dict[int, str], dict[str, str]]:
        """
        Возвращает:
          - effective_for_calc: {steam_account_id: "POSITION_1".."POSITION_5"} (для compute_team_error_analytics)
          - ui_selected: {str(steam_account_id): "POSITION_1".."POSITION_5" | "AUTO"} (для выпадашек в UI)
        По умолчанию для игроков основного ростера (slot 1..5) используется их слот в команде,
        чтобы не возникало дублей ролей из-за старых пабликов; пользователь может переключить любую роль или выбрать AUTO.
        """
        raw = db.get_meta("analytics_role_overrides", "")
        saved: dict[str, str] = {}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    saved = {str(k): str(v) for k, v in parsed.items()}
            except Exception:
                saved = {}

        valid_pos = {f"POSITION_{i}" for i in range(1, 6)}
        effective: dict[int, str] = {}
        ui_selected: dict[str, str] = {}

        for m in db.get_team_members():
            sid_s = str(m.steam_account_id)
            if sid_s in saved:
                choice = saved[sid_s]
            elif 1 <= m.slot <= 5:
                choice = f"POSITION_{m.slot}"
            else:
                choice = "AUTO"
            ui_selected[sid_s] = choice if (choice in valid_pos or choice == "AUTO") else "AUTO"
            if choice in valid_pos:
                effective[m.steam_account_id] = choice

        # Учитываем также явные переопределения для игроков вне текущего ростера
        for sid_s, choice in saved.items():
            if sid_s not in ui_selected:
                ui_selected[sid_s] = choice if (choice in valid_pos or choice == "AUTO") else "AUTO"
                if choice in valid_pos and sid_s.isdigit():
                    effective[int(sid_s)] = choice

        return effective, ui_selected

    def _build_matches_charts(matches: list) -> dict[str, Any]:
        # Хронологически: от самых старых к самым новым
        chrono = sorted(matches, key=lambda x: (x.start_timestamp or 0, x.match_id))
        n = len(chrono)
        win_sz = 10 if n >= 25 else (5 if n >= 8 else max(1, min(3, n)))
        rolling: list[dict[str, Any]] = []
        if n > 0:
            win_flags = [1 if m.is_victory else 0 for m in chrono]
            prefix = [0]
            for f in win_flags:
                prefix.append(prefix[-1] + f)
            for i in range(n):
                start = max(0, i - win_sz + 1)
                cnt = i - start + 1
                w_cnt = prefix[i + 1] - prefix[start]
                rolling.append(
                    {
                        "idx": i + 1,
                        "match_id": chrono[i].match_id,
                        "wr": round(w_cnt / cnt * 100.0, 1),
                        "wins": w_cnt,
                        "window": cnt,
                        "is_victory": chrono[i].is_victory,
                        "ts": chrono[i].start_timestamp,
                    }
                )
            # Если точек > 120, равномерно прореживаем, сохраняя первую и последнюю
            if len(rolling) > 120:
                step = (len(rolling) - 1) / 119.0
                rolling = [rolling[int(round(j * step))] for j in range(120)]

        # Винрейт по длительности матчей
        bucket_defs = [
            ("< 25м", 0, 25 * 60),
            ("25–35м", 25 * 60, 35 * 60),
            ("35–45м", 35 * 60, 45 * 60),
            ("45–55м", 45 * 60, 55 * 60),
            ("55м+", 55 * 60, 10**9),
        ]
        duration_buckets: list[dict[str, Any]] = []
        for lbl, lo, hi in bucket_defs:
            sub = [m for m in matches if lo <= (m.duration_seconds or 0) < hi]
            w_sub = sum(1 for m in sub if m.is_victory)
            duration_buckets.append(
                {
                    "label": lbl,
                    "games": len(sub),
                    "wins": w_sub,
                    "wr": round(w_sub / len(sub) * 100.0, 1) if sub else 0.0,
                }
            )

        # Radiant vs Dire
        rad = [m for m in matches if m.team_is_radiant]
        dire = [m for m in matches if not m.team_is_radiant]
        rad_w = sum(1 for m in rad if m.is_victory)
        dire_w = sum(1 for m in dire if m.is_victory)
        side_split = {
            "radiant_games": len(rad),
            "radiant_wins": rad_w,
            "radiant_wr": round(rad_w / len(rad) * 100.0, 1) if rad else 0.0,
            "dire_games": len(dire),
            "dire_wins": dire_w,
            "dire_wr": round(dire_w / len(dire) * 100.0, 1) if dire else 0.0,
        }

        # Сводные командные метрики
        durs = [m.duration_seconds for m in matches if (m.duration_seconds or 0) > 0]
        durs_w = [m.duration_seconds for m in matches if m.is_victory and (m.duration_seconds or 0) > 0]
        durs_l = [m.duration_seconds for m in matches if (not m.is_victory) and (m.duration_seconds or 0) > 0]
        nw10_w = [m.nw_lead_10m for m in matches if m.is_victory and m.nw_lead_10m is not None]
        nw10_l = [m.nw_lead_10m for m in matches if (not m.is_victory) and m.nw_lead_10m is not None]

        our_k_list: list[int] = []
        en_k_list: list[int] = []
        hero_agg: dict[int, dict[str, Any]] = {}
        for m in matches:
            all_p = m.all_players if m.all_players else m.players
            allies_m = [p for p in all_p if p.is_radiant == m.team_is_radiant]
            enemies_m = [p for p in all_p if p.is_radiant != m.team_is_radiant]
            if allies_m:
                our_k_list.append(sum(p.kills for p in allies_m))
            if enemies_m:
                en_k_list.append(sum(p.kills for p in enemies_m))
            for p in m.players:
                ha = hero_agg.setdefault(
                    p.hero_id,
                    {
                        "hero_id": p.hero_id,
                        "hero_name": p.hero_name,
                        "icon": hero_icon_url(p.hero_internal_name),
                        "games": 0,
                        "wins": 0,
                        "imp_sum": 0.0,
                        "k": 0,
                        "d": 0,
                        "a": 0,
                    },
                )
                ha["games"] += 1
                ha["wins"] += 1 if m.is_victory else 0
                ha["imp_sum"] += p.imp
                ha["k"] += p.kills
                ha["d"] += p.deaths
                ha["a"] += p.assists

        top_heroes = sorted(hero_agg.values(), key=lambda x: (x["games"], x["wins"]), reverse=True)[:8]
        top_heroes_out = [
            {
                "hero_id": h["hero_id"],
                "hero_name": h["hero_name"],
                "icon": h["icon"],
                "games": h["games"],
                "wins": h["wins"],
                "wr": round(h["wins"] / h["games"] * 100.0, 1),
                "avg_imp": round(h["imp_sum"] / h["games"], 1),
                "kda": round((h["k"] + h["a"]) / max(1, h["d"]), 2),
            }
            for h in top_heroes
        ]

        summary_extra = {
            "avg_dur_sec": int(round(sum(durs) / len(durs))) if durs else 0,
            "avg_dur_win_sec": int(round(sum(durs_w) / len(durs_w))) if durs_w else 0,
            "avg_dur_loss_sec": int(round(sum(durs_l) / len(durs_l))) if durs_l else 0,
            "longest_sec": max(durs) if durs else 0,
            "shortest_sec": min(durs) if durs else 0,
            "avg_nw10_win": int(round(sum(nw10_w) / len(nw10_w))) if nw10_w else None,
            "avg_nw10_loss": int(round(sum(nw10_l) / len(nw10_l))) if nw10_l else None,
            "avg_our_kills": round(sum(our_k_list) / len(our_k_list), 1) if our_k_list else 0.0,
            "avg_enemy_kills": round(sum(en_k_list) / len(en_k_list), 1) if en_k_list else 0.0,
            "avg_imp": round(sum(m.avg_imp for m in matches) / len(matches), 1) if matches else 0.0,
        }

        return {
            "window_size": win_sz,
            "rolling_wr": rolling,
            "duration_buckets": duration_buckets,
            "side_split": side_split,
            "summary_extra": summary_extra,
            "top_heroes": top_heroes_out,
        }

    @app.get("/api/matches/analytics/team")
    def api_matches_analytics(
        scope: str = "ALL",
        steam_id: int = 0,
        game_mode: str = "ALL_PICK_RANKED",
        limit: int = 2000,
    ) -> dict[str, Any]:
        matches = _query_filtered_matches(scope, steam_id, game_mode, limit)
        effective_roles, ui_roles = _load_analytics_role_overrides()
        an = compute_team_error_analytics(matches, role_overrides=effective_roles)
        hyp = run_team_hypothesis_tests(matches)
        return {
            "analytics": dataclasses.asdict(an),
            "factors": dataclasses.asdict(hyp),
            "charts": _build_matches_charts(matches),
            "role_overrides": ui_roles,
        }

    @app.patch("/api/matches/analytics/role")
    def api_matches_set_role(body: AnalyticsRoleBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        valid = {"AUTO", "POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"}
        pos = body.position.strip().upper()
        if pos not in valid:
            raise HTTPException(status_code=400, detail="Некорректная роль.")
        raw = db.get_meta("analytics_role_overrides", "")
        saved: dict[str, str] = {}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    saved = {str(k): str(v) for k, v in parsed.items()}
            except Exception:
                saved = {}
        saved[str(body.steam_account_id)] = pos
        db.set_meta("analytics_role_overrides", json.dumps(saved, ensure_ascii=False))
        _, ui_roles = _load_analytics_role_overrides()
        return {"ok": True, "steam_account_id": body.steam_account_id, "position": pos, "role_overrides": ui_roles}

    @app.get("/api/matches/{match_id}")
    def api_match_detail(match_id: int) -> dict[str, Any]:
        all_m = db.get_team_matches(limit=2000)
        m = next((x for x in all_m if x.match_id == match_id), None)
        if m is None:
            raise HTTPException(status_code=404, detail="Матч не найден в локальной БД.")
        deep = db.get_match_deep_stats(match_id)
        rep = analyze_match_detailed(m, deep_stats=deep)
        all_p = m.all_players if m.all_players else m.players
        allies = [p for p in all_p if p.is_radiant == m.team_is_radiant]
        enemies = [p for p in all_p if p.is_radiant != m.team_is_radiant]

        def _ser_player(p) -> dict[str, Any]:
            return {
                "steam_account_id": p.steam_account_id,
                "alias_name": p.alias_name,
                "persona_name": p.persona_name,
                "is_our_stack": p.is_our_stack,
                "hero_id": p.hero_id,
                "hero_name": p.hero_name,
                "hero_icon": hero_icon_url(p.hero_internal_name),
                "position": p.position,
                "rank": format_season_rank(p.season_rank),
                "imp": p.imp,
                "award": p.award,
                "kills": p.kills,
                "deaths": p.deaths,
                "assists": p.assists,
                "last_hits": p.last_hits,
                "denies": p.denies,
                "networth": p.networth,
                "gpm": p.gpm,
                "xpm": p.xpm,
                "hero_damage": p.hero_damage,
                "tower_damage": p.tower_damage,
                "items": [
                    {"name": iname, "icon": item_icon_url(iname)}
                    for iname in p.item_internal_names
                    if iname
                ],
            }

        easy_l, mid_l, hard_l = resolve_team_lanes(m)
        peak_nw, peak_min = (0, 0)
        trough_nw, trough_min = (0, 0)
        if m.nw_leads:
            peak_min, peak_nw = max(enumerate(m.nw_leads), key=lambda x: x[1])
            trough_min, trough_nw = min(enumerate(m.nw_leads), key=lambda x: x[1])

        team_totals = {
            "our_kills": sum(p.kills for p in allies),
            "enemy_kills": sum(p.kills for p in enemies),
            "our_nw": sum(p.networth for p in allies),
            "enemy_nw": sum(p.networth for p in enemies),
            "our_hdmg": sum(p.hero_damage for p in allies),
            "enemy_hdmg": sum(p.hero_damage for p in enemies),
            "our_tdmg": sum(p.tower_damage for p in allies),
            "enemy_tdmg": sum(p.tower_damage for p in enemies),
            "our_avg_gpm": int(round(sum(p.gpm for p in allies) / max(1, len(allies)))),
            "enemy_avg_gpm": int(round(sum(p.gpm for p in enemies) / max(1, len(enemies)))),
            "our_avg_xpm": int(round(sum(p.xpm for p in allies) / max(1, len(allies)))),
            "enemy_avg_xpm": int(round(sum(p.xpm for p in enemies) / max(1, len(enemies)))),
            "peak_nw": peak_nw,
            "peak_min": peak_min,
            "trough_nw": trough_nw,
            "trough_min": trough_min,
        }

        return {
            "match_id": m.match_id,
            "is_victory": m.is_victory,
            "team_is_radiant": m.team_is_radiant,
            "start_timestamp": m.start_timestamp,
            "duration_seconds": m.duration_seconds,
            "game_mode": m.game_mode,
            "actual_rank": format_season_rank(m.actual_rank),
            "draft_wr_pct": m.draft_wr_pct,
            "nw_leads": m.nw_leads,
            "xp_leads": m.xp_leads,
            "win_rates": m.win_rates,
            "our_kills_by_min": m.our_kills_by_min,
            "enemy_kills_by_min": m.enemy_kills_by_min,
            "events": m.events,
            "lanes": {"easy": easy_l, "mid": mid_l, "hard": hard_l},
            "team_totals": team_totals,
            "allies": [_ser_player(p) for p in allies],
            "enemies": [_ser_player(p) for p in enemies],
            "report": dataclasses.asdict(rep),
        }

    # ------------------------------------------------------------------
    # 5. Draft Simulator 9000 (Evaluate + Random + Recommend + P(Win))
    # ------------------------------------------------------------------
    @app.post("/api/draft/evaluate")
    def api_draft_evaluate(body: DraftEvaluateBody) -> dict[str, Any]:
        heroes_by_id = {h.hero_id: h for h in db.get_heroes()}
        summaries = db.get_team_summaries(game_mode=body.game_mode)
        by_slot = {s.slot: s for s in summaries if 1 <= s.slot <= 5}

        slot_inputs: list[DraftSlotInput] = []
        for slot in range(1, 6):
            hid = int(body.ally_slots.get(slot) or body.ally_slots.get(str(slot)) or 0)
            hero = heroes_by_id.get(hid)
            if hero is None:
                continue
            member = by_slot.get(slot)
            slot_inputs.append(
                DraftSlotInput(
                    slot=slot,
                    role_name=ROLE_LABELS[slot],
                    steam_account_id=member.steam_account_id if member else 0,
                    player_name=(member.custom_name or member.persona_name) if member else f"Игрок {slot}",
                    hero=hero,
                )
            )

        if not slot_inputs:
            return {"empty": True}

        enemy_slot_map = {
            slot: int(body.enemy_slots.get(slot) or body.enemy_slots.get(str(slot)) or 0)
            for slot in range(1, 6)
            if int(body.enemy_slots.get(slot) or body.enemy_slots.get(str(slot)) or 0) > 0
        }
        enemy_ids = list(enemy_slot_map.values()) if enemy_slot_map else [int(x) for x in body.enemy_hero_ids if int(x) > 0]
        ev = evaluate_team_draft(
            db=db,
            slots=slot_inputs,
            game_mode=body.game_mode,
            bracket_basic="DIVINE_IMMORTAL",
            enemy_hero_ids=enemy_ids,
            enemy_slots=enemy_slot_map or None,
        )
        ml_pred = None
        if len(slot_inputs) >= 5:
            ml_pred = predict_draft_win_probability(
                db=db,
                slots=slot_inputs,
                evaluation=ev,
                game_mode=body.game_mode,
                enemy_hero_ids=enemy_ids,
            )

        ev_dict = dataclasses.asdict(ev)
        # Добавляем URL иконок героев в pick_reports, good_against и enemy_picks
        for sp in ev_dict.get("pick_reports", []):
            h = heroes_by_id.get(sp["hero_id"])
            sp["hero_icon"] = hero_icon_url(h.name) if h else ""
            for cnt in sp.get("good_against", []):
                cnt["hero_icon"] = hero_icon_url(cnt.get("hero_internal_name", ""))
        if ev_dict.get("enemy_comparison"):
            for ep in ev_dict["enemy_comparison"].get("enemy_picks", []):
                h = heroes_by_id.get(ep["hero_id"])
                ep["hero_icon"] = hero_icon_url(h.name) if h else ""

        return {
            "empty": False,
            "evaluation": ev_dict,
            "prediction": dataclasses.asdict(ml_pred) if ml_pred else None,
        }

    @app.post("/api/draft/random")
    def api_draft_random(body: DraftRandomBody) -> dict[str, Any]:
        summaries = db.get_team_summaries(game_mode=body.game_mode)
        slot_accounts = {} if body.for_enemies else {s.slot: s.steam_account_id for s in summaries if 1 <= s.slot <= 5}
        prev = {int(k): int(v) for k, v in body.previous_hero_ids.items()}
        picked = generate_random_draft(
            db=db,
            slot_account_ids=slot_accounts,
            mode="meta_near" if body.for_enemies else body.mode,
            game_mode=body.game_mode,
            previous_hero_ids=prev,
            exclude_hero_ids={int(x) for x in body.exclude_hero_ids if int(x) > 0},
        )
        return {"picked": {str(k): int(v) for k, v in picked.items()}}

    @app.post("/api/draft/recommend")
    def api_draft_recommend(body: DraftRecommendBody) -> dict[str, Any]:
        summaries = db.get_team_summaries(game_mode=body.game_mode)
        by_slot = {s.slot: s for s in summaries if 1 <= s.slot <= 5}
        member = by_slot.get(body.target_slot)
        ally_map = {int(k): int(v) for k, v in body.ally_slots.items() if int(v) > 0}
        rep = recommend_picks_for_slot(
            db=db,
            target_slot=body.target_slot,
            target_account_id=member.steam_account_id if member else 0,
            target_player_name=(member.custom_name or member.persona_name) if member else f"Игрок {body.target_slot}",
            ally_slots=ally_map,
            enemy_hero_ids=[int(x) for x in body.enemy_hero_ids if int(x) > 0],
            game_mode=body.game_mode,
            top_k=5,
        )
        d = dataclasses.asdict(rep)
        for rec in d.get("recommendations", []):
            rec["hero_icon"] = hero_icon_url(rec.get("hero_internal_name", ""))
        return d

    # ------------------------------------------------------------------
    # 5.5. Individual Player Profile & Progress (by SteamID64 / Steam32)
    # ------------------------------------------------------------------
    PROFILE_CACHE_TTL_SEC = 15 * 60

    @app.get("/api/profile")
    def api_player_profile(
        steam_id: str = Query(..., min_length=3),
        game_mode: str = "ALL_PICK_RANKED",
        refresh: bool = False,
    ) -> dict[str, Any]:
        try:
            sid = normalize_steam_id32(steam_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        eff_mode = game_mode or "ALL_PICK_RANKED"
        cache_key = f"profile_cache_{sid}_{eff_mode}"
        now_ts = time.time()
        raw_player: dict[str, Any] | None = None
        cached_age: int | None = None
        from_cache = False

        if not refresh:
            raw_cached = db.get_meta(cache_key, "")
            if raw_cached:
                try:
                    blob = json.loads(raw_cached)
                    age = int(now_ts - float(blob.get("fetched_at") or 0))
                    if age < PROFILE_CACHE_TTL_SEC and isinstance(blob.get("player"), dict):
                        raw_player = blob["player"]
                        cached_age = max(0, age)
                        from_cache = True
                except Exception:
                    raw_player = None

        if raw_player is None:
            token = get_stratz_token()
            if not token:
                raise HTTPException(
                    status_code=400,
                    detail="Для загрузки профиля нужен STRATZ API ключ (укажите его во вкладке «Настройки»).",
                )
            stratz = StratzClient(token=token)
            try:
                res = stratz.fetch_player_profile_bundle(
                    steam_account_id=sid,
                    game_mode=eff_mode,
                    matches_take=30,
                    heroes_take=40,
                )
                db.log_api_call("STRATZ", f"player.profile({sid},{eff_mode})", res.status_code, res.duration_ms, cost_units=1)
                sync_service._save_rate_limit_headers(res.rate_limit_headers)
            except StratzError as exc:
                db.log_api_call("STRATZ", f"player.profile({sid},{eff_mode})", 0, 0, cost_units=1, error_message=str(exc))
                raise HTTPException(status_code=502, detail=str(exc))
            except Exception as exc:
                db.log_api_call("STRATZ", f"player.profile({sid},{eff_mode})", 0, 0, cost_units=1, error_message=str(exc))
                raise HTTPException(status_code=502, detail=f"Ошибка запроса STRATZ: {exc}")

            raw_player = (res.data or {}).get("player")
            if not raw_player or not raw_player.get("steamAccount"):
                raise HTTPException(
                    status_code=404,
                    detail=f"Игрок Steam32={sid} (Steam64={steam_id32_to_64(sid)}) не найден в STRATZ.",
                )
            try:
                db.set_meta(cache_key, json.dumps({"fetched_at": now_ts, "player": raw_player}, ensure_ascii=False))
            except Exception:
                pass
            cached_age = 0

        acc = raw_player.get("steamAccount") or {}
        avatar_raw = str(acc.get("avatar") or "")
        if avatar_raw:
            try:
                db.set_meta(f"profile_avatar_{sid}", avatar_raw)
            except Exception:
                pass

        season_rank = acc.get("seasonRank")
        rank_int = int(season_rank) if season_rank is not None else None
        rank_label = format_season_rank(rank_int)
        rank_bracket = _season_rank_to_bracket(rank_int)
        _avg_m, mmr_est, _sp = compute_average_team_rank([rank_int] if rank_int else [])

        heroes_by_id = {h.hero_id: h for h in db.get_heroes()}
        items_by_id = {it.item_id: it for it in db.get_items(include_recipes=False)}

        # Топ герои в выбранном режиме
        raw_hp = raw_player.get("heroesPerformance") or []
        top_heroes: list[dict[str, Any]] = []
        mode_matches = 0
        mode_wins = 0
        for hr in raw_hp:
            hid = int(hr.get("heroId") or 0)
            mc = int(hr.get("matchCount") or 0)
            wc = int(hr.get("winCount") or 0)
            if hid <= 0 or mc <= 0:
                continue
            mode_matches += mc
            mode_wins += wc
            h_obj = heroes_by_id.get(hid)
            top_heroes.append(
                {
                    "hero_id": hid,
                    "hero_name": h_obj.label if h_obj else f"Hero #{hid}",
                    "icon": hero_icon_url(h_obj.name) if h_obj else "",
                    "match_count": mc,
                    "win_count": wc,
                    "win_rate": round((wc / mc) * 100.0, 1),
                    "kda": round(float(hr.get("kDA") or 0.0), 2),
                    "avg_kills": round(float(hr.get("avgKills") or 0.0), 1),
                    "avg_deaths": round(float(hr.get("avgDeaths") or 0.0), 1),
                    "avg_assists": round(float(hr.get("avgAssists") or 0.0), 1),
                    "imp": round(float(hr.get("imp") or 0.0), 1),
                    "gpm": int(round(float(hr.get("goldPerMinute") or 0.0))),
                    "xpm": int(round(float(hr.get("experiencePerMinute") or 0.0))),
                    "last_played": int(hr.get("lastPlayedDateTime") or 0),
                }
            )
        top_heroes.sort(key=lambda x: (x["match_count"], x["win_rate"]), reverse=True)

        total_matches = int(raw_player.get("matchCount") or 0)
        total_wins = int(raw_player.get("winCount") or 0)
        total_wr = round((total_wins / total_matches) * 100.0, 1) if total_matches > 0 else 0.0
        mode_wr = round((mode_wins / mode_matches) * 100.0, 1) if mode_matches > 0 else total_wr

        # Последние 30 матчей + расчёт прогресса
        raw_matches = raw_player.get("matches") or []
        recent_matches: list[dict[str, Any]] = []
        pos_agg: dict[str, dict[str, float]] = {}

        for m in raw_matches:
            mid = int(m.get("id") or 0)
            pls = m.get("players") or []
            pl = next((p for p in pls if int(p.get("steamAccountId") or 0) == sid), pls[0] if pls else None)
            if not mid or not pl:
                continue
            hid = int(pl.get("heroId") or 0)
            h_obj = heroes_by_id.get(hid)
            k = int(pl.get("kills") or 0)
            d = int(pl.get("deaths") or 0)
            a = int(pl.get("assists") or 0)
            kda_v = round((k + a) / max(1, d), 2)
            gpm = int(pl.get("goldPerMinute") or 0)
            xpm = int(pl.get("experiencePerMinute") or 0)
            imp = int(pl.get("imp") or 0)
            is_vic = bool(pl.get("isVictory"))
            pos = str(pl.get("position") or "")
            if pos in ("POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"):
                pa = pos_agg.setdefault(pos, {"m": 0.0, "w": 0.0, "imp": 0.0, "gpm": 0.0})
                pa["m"] += 1
                pa["w"] += 1 if is_vic else 0
                pa["imp"] += imp
                pa["gpm"] += gpm

            it_list = []
            for slot_i in range(6):
                iid = int(pl.get(f"item{slot_i}Id") or 0)
                if iid <= 0 or iid in DROPPED_ALWAYS_ITEM_IDS:
                    continue
                it_o = items_by_id.get(iid)
                if it_o and it_o.name not in DROPPED_ALWAYS_ITEM_SLUGS:
                    it_list.append({"item_name": it_o.label, "icon": item_icon_url(it_o.name)})

            recent_matches.append(
                {
                    "match_id": mid,
                    "start_timestamp": int(m.get("startDateTime") or 0),
                    "duration_seconds": int(m.get("durationSeconds") or 0),
                    "rank": format_season_rank(m.get("actualRank")),
                    "hero_id": hid,
                    "hero_name": h_obj.label if h_obj else f"Hero #{hid}",
                    "hero_icon": hero_icon_url(h_obj.name) if h_obj else "",
                    "position": pos,
                    "is_victory": is_vic,
                    "kills": k,
                    "deaths": d,
                    "assists": a,
                    "kda": kda_v,
                    "last_hits": int(pl.get("numLastHits") or 0),
                    "denies": int(pl.get("numDenies") or 0),
                    "gpm": gpm,
                    "xpm": xpm,
                    "networth": int(pl.get("networth") or 0),
                    "hero_damage": int(pl.get("heroDamage") or 0),
                    "tower_damage": int(pl.get("towerDamage") or 0),
                    "imp": imp,
                    "items": it_list,
                    "stratz_url": f"https://stratz.com/matches/{mid}",
                }
            )

        rec_n = len(recent_matches)
        rec_w = sum(1 for x in recent_matches if x["is_victory"])
        rec_wr = round((rec_w / rec_n) * 100.0, 1) if rec_n else 0.0
        last10 = recent_matches[:10]
        prev10 = recent_matches[10:20]
        last10_wr = round(sum(1 for x in last10 if x["is_victory"]) / len(last10) * 100.0, 1) if last10 else 0.0
        prev10_wr = round(sum(1 for x in prev10 if x["is_victory"]) / len(prev10) * 100.0, 1) if prev10 else None
        wr_trend = round(last10_wr - (prev10_wr if prev10_wr is not None else mode_wr), 1) if last10 else 0.0

        cur_streak_type = "W" if (recent_matches and recent_matches[0]["is_victory"]) else "L"
        cur_streak_cnt = 0
        for x in recent_matches:
            if ("W" if x["is_victory"] else "L") == cur_streak_type:
                cur_streak_cnt += 1
            else:
                break

        # Хронологическая серия для графика прогресса (от старых к новым)
        chrono = list(reversed(recent_matches))
        chart_points: list[dict[str, Any]] = []
        win_flags = [1 if x["is_victory"] else 0 for x in chrono]
        win_sz = 5 if len(chrono) >= 8 else max(1, len(chrono))
        for idx_c, xm in enumerate(chrono):
            lo = max(0, idx_c - win_sz + 1)
            seg = win_flags[lo : idx_c + 1]
            r_wr = round(sum(seg) / len(seg) * 100.0, 1)
            chart_points.append(
                {
                    "idx": idx_c + 1,
                    "match_id": xm["match_id"],
                    "hero_name": xm["hero_name"],
                    "is_victory": xm["is_victory"],
                    "rolling_wr": r_wr,
                    "imp": xm["imp"],
                    "gpm": xm["gpm"],
                    "kda": xm["kda"],
                    "ts": xm["start_timestamp"],
                }
            )

        positions_out = []
        for slot_i, pid in enumerate(("POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"), start=1):
            pa = pos_agg.get(pid) or {"m": 0.0, "w": 0.0, "imp": 0.0, "gpm": 0.0}
            cnt = int(pa["m"])
            positions_out.append(
                {
                    "slot": slot_i,
                    "position_id": pid,
                    "role_name": ROLE_LABELS[slot_i],
                    "matches": cnt,
                    "wins": int(pa["w"]),
                    "win_rate": round(pa["w"] / cnt * 100.0, 1) if cnt else 0.0,
                    "avg_imp": round(pa["imp"] / cnt, 1) if cnt else 0.0,
                    "avg_gpm": int(round(pa["gpm"] / cnt)) if cnt else 0,
                }
            )
        best_pos = max(positions_out, key=lambda p: (p["matches"], p["win_rate"])) if any(p["matches"] > 0 for p in positions_out) else None

        progress = {
            "recent_matches": rec_n,
            "recent_wins": rec_w,
            "recent_losses": rec_n - rec_w,
            "recent_wr": rec_wr,
            "last10_wr": last10_wr,
            "prev10_wr": prev10_wr,
            "wr_trend": wr_trend,
            "streak": ["W" if x["is_victory"] else "L" for x in last10],
            "current_streak_type": cur_streak_type if recent_matches else "",
            "current_streak_count": cur_streak_cnt,
            "avg_kills": round(sum(x["kills"] for x in recent_matches) / rec_n, 1) if rec_n else 0.0,
            "avg_deaths": round(sum(x["deaths"] for x in recent_matches) / rec_n, 1) if rec_n else 0.0,
            "avg_assists": round(sum(x["assists"] for x in recent_matches) / rec_n, 1) if rec_n else 0.0,
            "avg_kda": round(sum(x["kda"] for x in recent_matches) / rec_n, 2) if rec_n else 0.0,
            "avg_imp": round(sum(x["imp"] for x in recent_matches) / rec_n, 1) if rec_n else 0.0,
            "avg_gpm": int(round(sum(x["gpm"] for x in recent_matches) / rec_n)) if rec_n else 0,
            "avg_xpm": int(round(sum(x["xpm"] for x in recent_matches) / rec_n)) if rec_n else 0,
            "avg_hero_damage": int(round(sum(x["hero_damage"] for x in recent_matches) / rec_n)) if rec_n else 0,
            "avg_tower_damage": int(round(sum(x["tower_damage"] for x in recent_matches) / rec_n)) if rec_n else 0,
            "avg_lh": int(round(sum(x["last_hits"] for x in recent_matches) / rec_n)) if rec_n else 0,
            "best_role": best_pos["role_name"] if best_pos else "—",
            "best_role_wr": best_pos["win_rate"] if best_pos else 0.0,
            "best_role_matches": best_pos["matches"] if best_pos else 0,
        }

        if cached_age is None or cached_age < 60:
            cache_lbl = "только что"
        else:
            cache_lbl = f"{cached_age // 60} мин назад"

        return {
            "game_mode": eff_mode,
            "player": {
                "steam_account_id": sid,
                "steam_id64": str(steam_id32_to_64(sid)),
                "persona_name": str(acc.get("name") or f"Player #{sid}"),
                "pro_name": str(((acc.get("proSteamAccount") or {}).get("name")) or ""),
                "avatar": avatar_icon_url(sid, avatar_raw),
                "rank": rank_label,
                "season_rank": rank_int,
                "rank_bracket": rank_bracket,
                "mmr_est": mmr_est,
                "is_anonymous": bool(acc.get("isAnonymous")),
                "total_matches": total_matches,
                "total_wins": total_wins,
                "total_wr": total_wr,
                "mode_matches": mode_matches,
                "mode_wins": mode_wins,
                "mode_wr": mode_wr,
                "stratz_url": f"https://stratz.com/players/{sid}",
            },
            "progress": progress,
            "chart_points": chart_points,
            "positions": positions_out,
            "top_heroes": top_heroes[:30],
            "recent_matches": recent_matches,
            "cache_info": {
                "cached": from_cache,
                "age_label": cache_lbl,
                "ttl_minutes": PROFILE_CACHE_TTL_SEC // 60,
            },
        }

    # ------------------------------------------------------------------
    # 6. Settings & STRATZ Sync Actions
    # ------------------------------------------------------------------
    @app.get("/api/settings")
    def api_settings(request: Request) -> dict[str, Any]:
        usage = db.get_api_usage_summary()
        lim_h = int(db.get_meta("stratz_x-ratelimit-limit-hour") or STRATZ_LIMIT_PER_HOUR)
        rem_h = int(db.get_meta("stratz_x-ratelimit-remaining-hour") or max(0, lim_h - usage.stratz_last_hour))
        lim_d = int(db.get_meta("stratz_x-ratelimit-limit-day") or STRATZ_LIMIT_PER_DAY)
        rem_d = int(db.get_meta("stratz_x-ratelimit-remaining-day") or max(0, lim_d - usage.stratz_today))
        h_cnt, i_cnt = assets.count_cached_icons()
        return {
            "has_token": bool(get_stratz_token()),
            "auth": _auth_payload(request),
            "theme": db.get_meta("ui_theme", "dark"),
            "font_preset": db.get_meta("ui_font_preset", "onest"),
            "limits": {
                "hour_limit": lim_h,
                "hour_remaining": rem_h,
                "hour_used": usage.stratz_last_hour,
                "day_limit": lim_d,
                "day_remaining": rem_d,
                "day_used": usage.stratz_today,
                "stratz_total": usage.stratz_total,
                "valve_today": usage.valve_today,
                "last_error": usage.last_error,
            },
            "icons": {"heroes": h_cnt, "items": i_cnt},
            "recent_logs": db.get_recent_api_logs(limit=10),
        }

    @app.post("/api/settings/token")
    def api_save_token(body: TokenBody, request: Request) -> dict[str, Any]:
        if effective_lock_token:
            raise HTTPException(
                status_code=403,
                detail="Смена STRATZ API ключа через сайт отключена — токен защищён на сервере.",
            )
        _require_admin(request)
        save_stratz_token(body.token)
        return {"ok": True, "has_token": bool(get_stratz_token())}

    @app.post("/api/settings/appearance")
    def api_save_appearance(body: AppearanceBody, request: Request) -> dict[str, Any]:
        if _is_admin(request):
            db.set_meta("ui_theme", body.theme)
            db.set_meta("ui_font_preset", body.font_preset)
            return {"ok": True, "local_only": False}
        return {"ok": True, "local_only": True}

    @app.post("/api/settings/check-connection")
    def api_check_connection(request: Request) -> dict[str, Any]:
        _require_admin(request)
        results: list[str] = []
        try:
            t0 = time.perf_counter()
            _, st, ms = ValveDatafeedClient(timeout=8.0).fetch_patches("english")
            results.append(f"Valve Datafeed: OK (HTTP {st}, {ms or int((time.perf_counter() - t0) * 1000)} мс)")
        except Exception as exc:
            results.append(f"Valve Datafeed: Ошибка ({exc})")
        token = get_stratz_token()
        if not token:
            results.append("STRATZ API: токен не задан")
        else:
            try:
                res = StratzClient(token=token, timeout=10.0).execute_query("{ __typename }")
                results.append(f"STRATZ GraphQL: OK (HTTP {res.status_code}, {res.duration_ms} мс)")
            except Exception as exc:
                results.append(f"STRATZ GraphQL: Ошибка ({exc})")
        return {"ok": True, "summary": " · ".join(results)}

    @app.post("/api/sync/matches")
    def api_sync_matches(body: SyncMatchesBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_team_matches(
            target_matches=body.target_matches,
            team_only=body.team_only,
            min_team_players=body.min_team_players,
            game_mode=None,
        )
        return dataclasses.asdict(rep)

    @app.post("/api/sync/team")
    def api_sync_team(request: Request, game_mode: str = "ALL_PICK_RANKED") -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_team(game_mode=game_mode)
        return dataclasses.asdict(rep)

    @app.post("/api/sync/meta")
    def api_sync_meta(
        request: Request,
        game_mode: str = "ALL_PICK_RANKED",
        bracket: str = "ALL",
        position: str = "ALL",
    ) -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_meta(game_mode=game_mode, bracket_id=bracket, position_id=position)
        return dataclasses.asdict(rep)

    @app.post("/api/sync/overview-meta")
    def api_sync_overview_meta(
        request: Request,
        game_mode: str = "ALL_PICK_RANKED",
        rank_tier: str = "IMMORTAL",
    ) -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_overview_role_meta(
            game_mode=game_mode, top_builds_per_role=5, rank_tier=rank_tier
        )
        return dataclasses.asdict(rep)

    @app.post("/api/sync/matchups")
    def api_sync_matchups(body: SyncMatchupsBody, request: Request) -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_draft_matchups(hero_ids=body.hero_ids, bracket_basic="DIVINE_IMMORTAL")
        return dataclasses.asdict(rep)

    @app.post("/api/sync/all")
    def api_sync_all(request: Request, game_mode: str = "ALL_PICK_RANKED") -> dict[str, Any]:
        _require_admin(request)
        rep = sync_service.sync_all(game_mode=game_mode, include_constants=True)
        return dataclasses.asdict(rep)

    return app


app = create_app()
