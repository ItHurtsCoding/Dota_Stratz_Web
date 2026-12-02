from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.models.domain import Hero
from web.app import create_app


def test_web_api_end_to_end(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "web_test.db")
    client = TestClient(app)

    # 1. Index HTML, Health & Bootstrap
    assert client.get("/health").status_code == 200
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "DOTA 2 META" in r_idx.text

    r_boot = client.get("/api/bootstrap")
    assert r_boot.status_code == 200
    boot = r_boot.json()
    assert "version" in boot and "game_modes" in boot

    # 2. Roster CRUD (SteamID64 + swap + rename + delete)
    r_add1 = client.post("/api/team/member", json={"steam_id": "76561198258001353", "custom_name": "Богдан", "slot": 1})
    assert r_add1.status_code == 200
    sid1 = r_add1.json()["steam_account_id"]
    assert sid1 == 297735625

    r_add2 = client.post("/api/team/member", json={"steam_id": "419248616", "custom_name": "Артём", "slot": 2})
    assert r_add2.status_code == 200
    sid2 = r_add2.json()["steam_account_id"]

    # Swap Pos 1 -> Pos 2
    assert client.patch(f"/api/team/member/{sid1}/slot", json={"slot": 2, "swap": True}).status_code == 200
    team = client.get("/api/team").json()
    assert team["slots"]["2"]["steam_account_id"] == sid1
    assert team["slots"]["1"]["steam_account_id"] == sid2

    # Rename
    assert client.patch(f"/api/team/member/{sid1}/rename", json={"custom_name": "Богдан Mid"}).status_code == 200
    team2 = client.get("/api/team").json()
    assert team2["slots"]["2"]["custom_name"] == "Богдан Mid"

    # 3. Overview, Meta, Matches, Analytics, Settings
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/meta").status_code == 200
    assert client.get("/api/matches?limit=30").status_code == 200
    r_an = client.get("/api/matches/analytics/team?limit=30")
    assert r_an.status_code == 200
    assert "role_overrides" in r_an.json()
    # Role override persistence
    r_role = client.patch("/api/matches/analytics/role", json={"steam_account_id": sid1, "position": "POSITION_4"})
    assert r_role.status_code == 200
    assert r_role.json()["role_overrides"][str(sid1)] == "POSITION_4"
    assert client.get("/api/settings").status_code == 200

    # 4. Appearance save
    assert client.post("/api/settings/appearance", json={"theme": "oled", "font_preset": "inter"}).status_code == 200
    assert client.get("/api/bootstrap").json()["font_preset"] == "inter"

    # 5. Draft evaluate empty & delete member
    ev = client.post("/api/draft/evaluate", json={"ally_slots": {}, "enemy_hero_ids": []}).json()
    assert ev["empty"] is True
    assert client.delete(f"/api/team/member/{sid2}").status_code == 200


def test_admin_auth_and_token_lock(tmp_path: Path) -> None:
    app = create_app(
        db_path=tmp_path / "web_auth_test.db",
        admin_password="secret-dota-admin",
        lock_token_ui=True,
    )
    client = TestClient(app)

    # Guest can view everything & use Draft Simulator
    boot = client.get("/api/bootstrap").json()
    assert boot["auth"] == {"admin_required": True, "is_admin": False, "token_locked": True}
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/matches/analytics/team").status_code == 200
    assert client.post("/api/draft/evaluate", json={"ally_slots": {}, "enemy_hero_ids": []}).status_code == 200
    assert client.post("/api/settings/appearance", json={"theme": "light", "font_preset": "inter"}).json()["local_only"] is True

    # Guest is blocked from mutations & token edit
    assert client.post("/api/team/member", json={"steam_id": "419248616", "custom_name": "X", "slot": 1}).status_code == 401
    assert client.patch("/api/matches/analytics/role", json={"steam_account_id": 419248616, "position": "POSITION_2"}).status_code == 401
    assert client.post("/api/settings/token", json={"token": "hacked"}).status_code == 403

    # Wrong password rejected, right password succeeds
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    r_ok = client.post("/api/auth/login", json={"password": "secret-dota-admin"})
    assert r_ok.status_code == 200
    hdr = {"X-Admin-Token": r_ok.json()["admin_token"]}

    # Admin can manage roster & roles, while token UI stays locked on server
    assert client.get("/api/bootstrap", headers=hdr).json()["auth"]["is_admin"] is True
    assert client.post("/api/team/member", json={"steam_id": "419248616", "custom_name": "Артём", "slot": 2}, headers=hdr).status_code == 200
    assert client.patch("/api/matches/analytics/role", json={"steam_account_id": 419248616, "position": "POSITION_2"}, headers=hdr).status_code == 200
    assert client.post("/api/settings/token", json={"token": "still-locked"}, headers=hdr).status_code == 403


def test_reserve_roster_and_active_only_sync(tmp_path: Path, monkeypatch) -> None:
    from src.database.db import DatabaseManager
    from src.services.sync_service import SyncService

    db_file = tmp_path / "web_reserve_test.db"
    # Отключаем авто-запрос в сеть во время теста
    monkeypatch.setenv("STRATZ_API_TOKEN", "")
    app = create_app(db_path=db_file)
    client = TestClient(app)

    # Добавляем 5 активных + 2 в запас (всего 7 игроков)
    for slot in range(1, 6):
        r = client.post("/api/team/member", json={"steam_id": str(100000 + slot), "custom_name": f"Игрок{slot}", "slot": slot})
        assert r.status_code == 200
    for idx in (6, 7):
        r = client.post("/api/team/member", json={"steam_id": str(100000 + idx), "custom_name": f"Запас{idx}", "slot": 0})
        assert r.status_code == 200
        assert r.json()["synced_player"] is False

    team = client.get("/api/team").json()
    assert len(team["slots"]) == 5
    assert len(team["reserve"]) == 2
    assert {m["steam_account_id"] for m in team["reserve"]} == {100006, 100007}

    # Проверяем, что SyncService.sync_team запрашивает ТОЛЬКО 5 активных слотов (без запаса!)
    captured_ids: list[int] = []

    class _DummyStratz:
        def fetch_team_players(self, steam_account_ids, game_mode):
            captured_ids.extend(steam_account_ids)
            class _Res:
                data = {"players": []}
                status_code = 200
                duration_ms = 5
                rate_limit_headers = {}
            return _Res()

    svc = SyncService(db=DatabaseManager(db_path=db_file))
    svc._get_stratz_client = lambda: _DummyStratz()  # type: ignore[method-assign]
    rep = svc.sync_team("ALL_PICK_RANKED")
    assert rep.ok is True
    assert set(captured_ids) == {100001, 100002, 100003, 100004, 100005}
    assert 100006 not in captured_ids and 100007 not in captured_ids

    # Переводим Запас6 в POS 1 -> Игрок1 уходит в запас
    r_sw = client.patch("/api/team/member/100006/slot", json={"slot": 1, "swap": True})
    assert r_sw.status_code == 200
    team2 = client.get("/api/team").json()
    assert team2["slots"]["1"]["steam_account_id"] == 100006
    assert {m["steam_account_id"] for m in team2["reserve"]} == {100001, 100007}


def test_draft_offrole_matchup_mechanics(tmp_path: Path) -> None:
    """Off-role grief picks (e.g. Dark Seer Carry + Medusa Support) must make lanes and overall matchup easily winnable."""
    db_file = tmp_path / "draft_offrole.db"
    app = create_app(db_path=db_file)
    from src.database.db import DatabaseManager

    db = DatabaseManager(db_file)
    db.upsert_heroes(
        [
            Hero(hero_id=8, name="juggernaut", display_name="Juggernaut", primary_attr="agi"),
            Hero(hero_id=137, name="primal_beast", display_name="Primal Beast", primary_attr="str"),
            Hero(hero_id=135, name="dawnbreaker", display_name="Dawnbreaker", primary_attr="str"),
            Hero(hero_id=119, name="dark_willow", display_name="Dark Willow", primary_attr="all"),
            Hero(hero_id=87, name="disruptor", display_name="Disruptor", primary_attr="int"),
            Hero(hero_id=55, name="dark_seer", display_name="Dark Seer", primary_attr="all"),
            Hero(hero_id=94, name="medusa", display_name="Medusa", primary_attr="agi"),
            Hero(hero_id=2, name="axe", display_name="Axe", primary_attr="str"),
            Hero(hero_id=105, name="techies", display_name="Techies", primary_attr="all"),
            Hero(hero_id=50, name="dazzle", display_name="Dazzle", primary_attr="all"),
        ]
    )

    client = TestClient(app)
    r = client.post(
        "/api/draft/evaluate",
        json={
            "ally_slots": {"1": 8, "2": 137, "3": 135, "4": 119, "5": 87},
            "enemy_slots": {"1": 55, "2": 2, "3": 105, "4": 50, "5": 94},  # Dark Seer Pos1, Medusa Pos5!
        },
    )
    assert r.status_code == 200
    data = r.json()
    ec = data["evaluation"]["enemy_comparison"]
    assert ec["matchup_score"] >= 80
    assert ec["verdict_label"] == "Лёгкий матчап"
    hard_lane = next(lm for lm in ec["lane_matchups"] if lm["lane_key"] == "hard")
    assert hard_lane["verdict_label"] == "Лёгкая победа"
    assert hard_lane["score"] >= 80
    assert "Dark Seer" in hard_lane["note"] and "Medusa" in hard_lane["note"]
    assert data["prediction"]["win_prob_pct"] >= 65.0
