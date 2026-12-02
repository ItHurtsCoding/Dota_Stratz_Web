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
