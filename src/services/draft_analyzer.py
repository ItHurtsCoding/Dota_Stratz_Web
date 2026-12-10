from __future__ import annotations

import random
from dataclasses import dataclass, field

from src.database.db import DatabaseManager
from src.models.domain import Hero, PlayerHeroStat
from src.services.hero_profiles import (
    BKB_PIERCE_CONTROL_IDS,
    GREEDY_CORE_HERO_IDS,
    INITIATOR_HERO_IDS,
    MAGIC_BURST_HERO_IDS,
    MINUS_ARMOR_ROSHAN_IDS,
    PHYSICAL_DPS_HERO_IDS,
    RANGED_HERO_IDS,
    STAGE_SLOT_WEIGHTS,
    STAGE_SPECS,
    SUSTAIN_HEAL_HERO_IDS,
    WAVE_CLEAR_HERO_IDS,
    get_hero_push_tier,
    get_hero_roshan_tier,
    get_hero_stage_curve,
)

# Компактные кураторские наборы тегов Dota 2 для оценки баланса драфта (0 затрат API)
FRONTLINE_HERO_IDS: set[int] = {
    2, 7, 14, 16, 18, 19, 28, 29, 38, 42, 49, 51, 54, 55, 57, 59, 60, 69, 71, 73,
    77, 78, 81, 83, 85, 96, 97, 98, 99, 100, 102, 103, 104, 107, 108, 120, 129, 135, 136, 137,
}
CONTROL_HERO_IDS: set[int] = {
    2, 3, 5, 7, 13, 14, 16, 18, 19, 20, 23, 25, 26, 27, 28, 29, 31, 33, 37,
    38, 41, 42, 49, 50, 51, 52, 55, 57, 60, 64, 68, 69, 71, 74, 75, 78, 79, 81,
    83, 84, 86, 87, 88, 90, 96, 97, 100, 101, 103, 104, 105, 107, 108, 110,
    112, 114, 119, 120, 121, 126, 128, 129, 131, 135, 136, 137, 138, 145,
}
PUSH_HERO_IDS: set[int] = {
    6, 8, 10, 11, 12, 15, 18, 19, 25, 27, 33, 38, 42, 43, 45, 46, 47, 48, 49,
    52, 53, 54, 56, 61, 63, 64, 66, 70, 72, 76, 77, 80, 81, 82, 89, 92, 95,
    109, 114, 138,
}
SAVE_TEAMFIGHT_HERO_IDS: set[int] = {
    3, 5, 7, 16, 20, 29, 30, 31, 33, 37, 50, 55, 57, 66, 68, 79, 83, 84,
    85, 86, 87, 90, 91, 97, 102, 110, 111, 112, 119, 121, 128, 129, 131, 135,
}

POS_RU_LABEL: dict[str, str] = {
    "POSITION_1": "Carry (Pos 1)",
    "POSITION_2": "Mid (Pos 2)",
    "POSITION_3": "Offlane (Pos 3)",
    "POSITION_4": "Soft Support (Pos 4)",
    "POSITION_5": "Hard Support (Pos 5)",
}

POS_SHORT_RU: dict[str, str] = {
    "POSITION_1": "Carry",
    "POSITION_2": "Mid",
    "POSITION_3": "Offlane",
    "POSITION_4": "Soft Support",
    "POSITION_5": "Hard Support",
}

RANDOM_DRAFT_MODES: tuple[tuple[str, str], ...] = (
    ("best_mixed", "Наши лучшие + Мета"),
    ("our_best", "Наши лучшие герои"),
    ("meta", "Мета 7k+"),
)

# Резервные основные роли (если БД еще не содержит все 127 героев в overview_role_meta)
FALLBACK_MAIN_POS: dict[int, set[str]] = {
    1: {"POSITION_1"},              # Anti-Mage
    2: {"POSITION_3"},              # Axe
    5: {"POSITION_5", "POSITION_4"},  # Crystal Maiden
    6: {"POSITION_1"},              # Drow Ranger
    8: {"POSITION_1"},              # Juggernaut
    12: {"POSITION_1"},             # Phantom Lancer
    41: {"POSITION_1"},             # Faceless Void
    44: {"POSITION_1"},             # Phantom Assassin
    50: {"POSITION_5", "POSITION_4"},  # Dazzle
    55: {"POSITION_3"},             # Dark Seer
    70: {"POSITION_1"},             # Ursa
    93: {"POSITION_1"},             # Slark
    94: {"POSITION_1"},             # Medusa
    109: {"POSITION_1"},            # Terrorblade
    129: {"POSITION_3"},            # Mars
}


@dataclass
class DraftSlotInput:
    slot: int               # 1..5
    role_name: str          # Керри / Мидер / Оффлейн / Саппорт
    steam_account_id: int
    player_name: str
    hero: Hero


@dataclass
class DraftCounterTarget:
    hero_id: int
    hero_name: str
    hero_internal_name: str
    synergy: float          # Положительный перевес нашего героя против этого врага


@dataclass
class DraftPickReport:
    slot: int
    role_name: str
    player_name: str
    hero_id: int
    hero_name: str
    hero_internal_name: str
    personal_matches: int
    personal_wr: float | None
    personal_imp: float | None
    personal_tier: str = "bad"        # good (100+) | okay (75..99) | normal (35..74) | bad (<35)
    role_fit_status: str = "good"     # good (>=10%) | terrible (<10%) | unknown
    role_share_pct: float | None = None
    main_role_name: str = ""
    meta_wr: float | None = None
    meta_tier: str = ""
    meta_rating: int | None = None
    good_against: list[DraftCounterTarget] = field(default_factory=list)
    has_matchup_data: bool = False


@dataclass
class DraftStageStat:
    code: str            # "laning" | "early" | "mid" | "late" | "end"
    label: str           # "Laning" | "Early game" | "Mid game" | "Late game" | "End game"
    time_range: str      # "0–10м" | "10–20м" | "20–35м" | "35–50м" | "50м+"
    score: int           # 0..100
    status: str          # "strong" (>=74) | "ok" (62..73) | "caution" (относительная просадка) | "weak" (<62)
    is_dip: bool = False
    is_peak: bool = False
    weak_heroes: list[str] = field(default_factory=list)


@dataclass
class EnemyPickReport:
    slot: int
    role_name: str
    hero_id: int
    hero_name: str
    hero_internal_name: str
    role_fit_status: str = "good"     # good (>=10%) | terrible (<10%) | unknown
    role_share_pct: float | None = None
    main_role_name: str = ""
    meta_wr: float | None = None
    meta_tier: str = ""
    vs_our_avg: float | None = None   # > 0 => герой врага опасен против нашего пика; < 0 => мы его контрим


@dataclass
class LaneMatchupReport:
    lane_key: str                     # easy | mid | hard
    lane_label: str
    our_heroes: list[str] = field(default_factory=list)
    enemy_heroes: list[str] = field(default_factory=list)
    avg_vs_pct: float | None = None
    laning_delta: int = 0
    score: int = 50                   # 0..100 (50 = ровно, >56 = наш перевес, >=70 = лёгкая победа, <44 = перевес врага)
    verdict_label: str = "Ровная линия"
    verdict_level: str = "normal"     # good | normal | bad
    note: str = ""                    # Пояснение (например, почему линия халявная из-за офф-рола)


@dataclass
class EnemyDraftComparison:
    enemy_names: list[str]
    verdict_label: str              # Перевес в матчапе / Ровный матчап / Тяжёлый матчап
    verdict_level: str              # good | normal | bad
    matchup_score: int              # 0..100
    avg_vs_pct: float | None        # Средний перевес наших героев против врагов (%)
    covered_pairs: int
    total_pairs: int
    best_matchups: list[str] = field(default_factory=list)   # Напр. "Ursa > Axe (+2.9%)"
    worst_matchups: list[str] = field(default_factory=list)  # Напр. "Puck < Silencer (-3.2%)"
    stage_deltas: list[tuple[str, int, int, int]] = field(default_factory=list)  # (label, our, enemy, delta)
    tactical_summary: str = ""
    # Позиционный разбор драфта врагов (роли, синергии, антисинергии, линии, Рошан)
    enemy_picks: list[EnemyPickReport] = field(default_factory=list)
    enemy_draft_score: int = 50
    enemy_draft_label: str = "Нормальный"
    enemy_draft_level: str = "normal"
    enemy_role_fit_score: int = 75
    enemy_synergy_score: int = 55
    enemy_meta_score: int = 50
    enemy_roshan_score: int = 50
    enemy_roshan_label: str = ""
    enemy_synergies: list[str] = field(default_factory=list)
    enemy_antisynergies: list[str] = field(default_factory=list)
    enemy_strengths: list[str] = field(default_factory=list)
    enemy_weaknesses: list[str] = field(default_factory=list)
    lane_matchups: list[LaneMatchupReport] = field(default_factory=list)
    good_against_enemy: list[str] = field(default_factory=list)
    bad_against_enemy: list[str] = field(default_factory=list)


@dataclass
class DraftEvaluation:
    score: int              # 0..100
    verdict_label: str      # ХОРОШИЙ ДРАФТ / НОРМАЛЬНЫЙ ДРАФТ / ПЛОХОЙ ДРАФТ
    verdict_level: str      # good | normal | bad
    summary: str            # Краткое 1–2 предложения объяснения
    players_score: int      # 0..100 (личные пулы команды — жестко: <50 плохо, 50-150 норм, 150+ хорошо)
    role_fit_score: int     # 0..100 (соответствие героев выбранным позициям 1–5)
    synergy_score: int      # 0..100 (синергия 5 героев + баланс композиции)
    meta_score: int         # 0..100 (текущая мета патча — меньший вес)
    pros: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cons: list[str] = field(default_factory=list)
    meta_notes: list[str] = field(default_factory=list)
    our_synergies: list[str] = field(default_factory=list)
    our_antisynergies: list[str] = field(default_factory=list)
    stage_stats: list[DraftStageStat] = field(default_factory=list)
    stage_summary: str = ""
    roshan_score: int = 0              # 0..100 — потенциал убийства Рошана
    roshan_label: str = ""             # Очень быстрый / Хороший / Средний / Слабый
    roshan_level: str = "medium"       # strong | good | medium | weak
    roshan_heroes: list[str] = field(default_factory=list)
    pure_draft_score: int = 0          # 0..100 — оценка чистого драфта БЕЗ учёта личного опыта игроков
    pure_draft_label: str = ""         # Хороший / Нормальный / Плохой
    pure_draft_level: str = "normal"   # good | normal | bad
    pure_draft_summary: str = ""       # Краткая выжимка для ненавязчивого уголка
    enemy_comparison: EnemyDraftComparison | None = None
    pick_reports: list[DraftPickReport] = field(default_factory=list)
    missing_matchup_heroes: list[int] = field(default_factory=list)


def evaluate_team_draft(
    db: DatabaseManager,
    slots: list[DraftSlotInput],
    game_mode: str = "ALL_PICK_RANKED",
    bracket_basic: str = "DIVINE_IMMORTAL",
    enemy_hero_ids: list[int] | None = None,
    enemy_slots: dict[int, int] | None = None,
) -> DraftEvaluation:
    """
    Оценивает выбранный драфт из 5 героев команды:
    - В БОЛЬШЕЙ мере (85%):
      1) Жёсткая проверка личного пула игроков (35%): <50 игр — плохо, 50–150 — нормально, 150+ — хорошо;
      2) Соответствие героев выбранным позициям 1–5 (25%): сразу выявляет плохие пики не на роль (например Dark Seer Pos 5);
      3) Внутренняя синергия 5 героев (STRATZ with) + баланс композиции (25%).
    - В МЕНЬШЕЙ мере (15%): сила героев в текущей Immortal мете.
    Также подбирает 3–5 вражеских героев, против которых хорош каждый из наших героев (без объяснений).
    """
    heroes_by_id = {h.hero_id: h for h in db.get_heroes()}
    picked_ids = [s.hero.hero_id for s in slots]
    picked_set = set(picked_ids)

    # Позиционная привязка врагов: {1..5: hero_id}
    enemy_slot_map: dict[int, int] = {}
    if enemy_slots:
        for sl in range(1, 6):
            eh = int(enemy_slots.get(sl) or enemy_slots.get(str(sl)) or 0)
            if eh > 0 and eh in heroes_by_id:
                enemy_slot_map[sl] = eh
    if not enemy_slot_map and enemy_hero_ids:
        sl_i = 1
        for raw_h in enemy_hero_ids:
            eh = int(raw_h or 0)
            if eh > 0 and eh in heroes_by_id and sl_i <= 5:
                enemy_slot_map[sl_i] = eh
                sl_i += 1
    clean_enemies = list(dict.fromkeys(enemy_slot_map.values()))

    # 1. Подгружаем кэшированные синергии/контрпики (with/vs) для наших и вражеских героев
    all_mu_ids = list(dict.fromkeys(picked_ids + clean_enemies))
    matchups = db.get_hero_matchups(all_mu_ids, bracket_basic=bracket_basic)
    missing_mu = [hid for hid in all_mu_ids if hid not in matchups]

    # 2. Подгружаем полную Immortal-мету по ролям (все 127 героев × 5 позиций -> точное распределение ролей!)
    role_meta = db.get_overview_role_meta(game_mode=game_mode, limit_per_role=140)
    if not any(role_meta.values()) and game_mode != "ALL_PICK_RANKED":
        role_meta = db.get_overview_role_meta(game_mode="ALL_PICK_RANKED", limit_per_role=140)

    role_meta_lookup: dict[tuple[int, str], object] = {}
    hero_pos_counts: dict[int, dict[str, int]] = {}
    for pos_id, entries in role_meta.items():
        for e in entries:
            role_meta_lookup[(e.hero_id, pos_id)] = e
            hero_pos_counts.setdefault(e.hero_id, {})[pos_id] = int(e.match_count)

    gen_meta = {m.hero_id: m for m in db.get_meta_stats(game_mode=game_mode, bracket_id="ALL", position_id="ALL")}
    if not gen_meta and game_mode != "ALL_PICK_RANKED":
        gen_meta = {m.hero_id: m for m in db.get_meta_stats(game_mode="ALL_PICK_RANKED", bracket_id="ALL", position_id="ALL")}

    # 3. Оценка каждого слота: личный пул (жёсткий) + соответствие позиции + мета + контрпики
    pros: list[str] = []
    warnings: list[str] = []
    cons: list[str] = []
    meta_notes: list[str] = []
    pick_reports: list[DraftPickReport] = []

    personal_points: list[float] = []
    role_fit_points: list[float] = []
    meta_points: list[float] = []

    signature_hits: list[str] = []   # 150+ игр
    weak_pool_risks: list[str] = []  # <50 игр
    low_wr_risks: list[str] = []     # 50+ игр, но низкий WR
    terrible_role_msgs: list[str] = []
    strong_meta_heroes: list[str] = []
    weak_meta_heroes: list[str] = []
    terrible_role_count = 0
    extreme_offrole_count = 0        # <3% или WR на роли <38% (например Shadow Shaman Pos 1, Dark Seer Pos 1)
    core_grief_count = 0             # Явный офф-рол именно на Carry (Pos 1) или Mid (Pos 2)

    for s in slots:
        hid = s.hero.hero_id
        pos_id = f"POSITION_{s.slot}"
        pos_ru = POS_RU_LABEL.get(pos_id, s.role_name)

        # --- A. Личная статистика игрока (смягчённая шкала: <35 плохо / 35–75 норм / 75–100 окей / 100+ хорошо) ---
        p_stat: PlayerHeroStat | None = None
        if s.steam_account_id > 0:
            p_pool = db.get_player_hero_stats(s.steam_account_id, game_mode=game_mode, limit=200)
            p_stat = next((x for x in p_pool if x.hero_id == hid), None)
            if p_stat is None and game_mode != "ALL_PICK_RANKED":
                p_pool_fb = db.get_player_hero_stats(s.steam_account_id, game_mode="ALL_PICK_RANKED", limit=200)
                p_stat = next((x for x in p_pool_fb if x.hero_id == hid), None)

        p_matches = p_stat.match_count if p_stat else 0
        p_wr = p_stat.win_rate if (p_stat and p_stat.match_count > 0) else None
        p_imp = p_stat.imp if (p_stat and p_stat.match_count > 0) else None

        if p_matches >= 100 and p_wr is not None:
            p_tier = "good"
            # 100+ игр = ХОРОШО (зелёный)
            pts = 86.0 + (p_wr - 50.0) * 1.4 + max(-6.0, min(8.0, (p_imp or 0.0) * 0.45))
            pts = max(68.0, min(100.0, pts))
            if p_wr >= 49.0:
                signature_hits.append(f"{s.player_name} на {s.hero.label} ({p_matches} игр, WR {p_wr:.0f}%)")
            else:
                low_wr_risks.append(f"{s.player_name} на {s.hero.label} ({p_matches} игр, но низкий WR {p_wr:.0f}%)")
        elif p_matches >= 75 and p_wr is not None:
            p_tier = "okay"
            # 75–100 игр = ОКЕЙ (оранжевый)
            pts = 74.0 + (p_wr - 50.0) * 1.3 + max(-6.0, min(7.0, (p_imp or 0.0) * 0.40))
            pts = max(60.0, min(88.0, pts))
            if p_wr < 45.0:
                low_wr_risks.append(f"{s.player_name} на {s.hero.label} (WR {p_wr:.0f}% за {p_matches} игр)")
        elif p_matches >= 35 and p_wr is not None:
            p_tier = "normal"
            # 35–75 игр = НОРМ (жёлтый)
            pts = 62.0 + (p_wr - 50.0) * 1.2 + max(-6.0, min(7.0, (p_imp or 0.0) * 0.35))
            pts = max(48.0, min(76.0, pts))
            if p_wr < 44.0:
                low_wr_risks.append(f"{s.player_name} на {s.hero.label} (WR {p_wr:.0f}% за {p_matches} игр)")
        else:
            p_tier = "bad"
            # <35 игр = ПЛОХО (красный)
            if p_matches == 0:
                pts = 14.0
                weak_pool_risks.append(f"{s.player_name} на {s.hero.label} (0 игр — нет опыта)")
            else:
                wr_adj = ((p_wr or 50.0) - 50.0) * 0.35
                pts = 22.0 + (p_matches / 35.0) * 28.0 + wr_adj
                pts = max(16.0, min(52.0, pts))
                weak_pool_risks.append(f"{s.player_name} на {s.hero.label} (мало опыта: {p_matches} игр из 35+)")
        personal_points.append(pts)

        # --- B. Асимметричная проверка соответствия позиции:
        #     Профильная роль = нормальный базовый уровень (78–80, без искусственной накрутки до 100),
        #     Ужасный офф-рол (<3% или WR <38%, напр. Shadow Shaman Carry) = жёсткий нещадный штраф! ---
        pos_dist = hero_pos_counts.get(hid) or {}
        tot_hero_games = sum(pos_dist.values())
        role_fit_status = "unknown"
        role_share_pct: float | None = None
        main_role_short = ""

        if tot_hero_games >= 100:
            slot_games = pos_dist.get(pos_id, 0)
            role_share_pct = round((slot_games / tot_hero_games) * 100.0, 1)
            best_pos_id, best_pos_games = max(pos_dist.items(), key=lambda kv: kv[1])
            best_pos_pct = round((best_pos_games / tot_hero_games) * 100.0, 0)
            main_role_short = POS_SHORT_RU.get(best_pos_id, best_pos_id)
            main_role_full = POS_RU_LABEL.get(best_pos_id, best_pos_id)
            rm_chk = role_meta_lookup.get((hid, pos_id))
            pos_wr_chk = float(getattr(rm_chk, "win_rate", 50.0)) if rm_chk else None

            if role_share_pct < 10.0:
                role_fit_status = "terrible"
                terrible_role_count += 1
                is_ext = (role_share_pct < 3.0) or (pos_wr_chk is not None and pos_wr_chk < 38.0)
                if is_ext:
                    extreme_offrole_count += 1
                    if s.slot in (1, 2):
                        core_grief_count += 1
                    role_fit_points.append(0.0)
                    severity_word = "Ужасный выбор на позицию"
                else:
                    role_fit_points.append(14.0)
                    severity_word = "Плохой выбор на позицию"
                terrible_role_msgs.append(
                    f"{severity_word}: {s.hero.label} на {pos_ru} — всего {role_share_pct:.1f}% игр "
                    f"на этой роли (основная роль героя: {main_role_full}, {best_pos_pct:.0f}% игр)."
                )
            else:
                role_fit_status = "good"
                # Хорошая профильная роль — это норма (78..80), а не бесплатный +20 бонус!
                role_fit_points.append(80.0 if role_share_pct >= 20.0 else 76.0)
        elif hid in FALLBACK_MAIN_POS:
            allowed = FALLBACK_MAIN_POS[hid]
            first_pos = sorted(allowed)[0]
            main_role_short = POS_SHORT_RU.get(first_pos, first_pos)
            if pos_id not in allowed:
                role_fit_status = "terrible"
                terrible_role_count += 1
                extreme_offrole_count += 1
                if s.slot in (1, 2):
                    core_grief_count += 1
                role_fit_points.append(0.0)
                terrible_role_msgs.append(
                    f"Ужасный выбор на позицию: {s.hero.label} не подходит на {pos_ru} "
                    f"(основная роль героя: {POS_RU_LABEL.get(first_pos, main_role_short)})."
                )
            else:
                role_fit_status = "good"
                role_fit_points.append(80.0)
        else:
            role_fit_points.append(74.0)

        # --- C. Сила героя в текущей мете (второстепенный вес!) ---
        rm = role_meta_lookup.get((hid, pos_id))
        gm = gen_meta.get(hid)
        m_wr: float | None = None
        m_tier = ""
        m_rating: int | None = None
        if rm is not None and role_fit_status != "terrible":
            m_wr = float(getattr(rm, "win_rate", 50.0))
            m_tier = str(getattr(rm, "tier", ""))
            m_rating = int(getattr(rm, "rating", 50))
            m_pts = float(m_rating)
            if m_tier in ("S", "A") or m_wr >= 52.5:
                strong_meta_heroes.append(f"{s.hero.label} ({m_tier or 'топ'}, {m_wr:.1f}%)")
            elif m_wr < 47.5:
                weak_meta_heroes.append(f"{s.hero.label} ({m_wr:.1f}%)")
        elif role_fit_status == "terrible":
            m_wr = float(getattr(rm, "win_rate", 45.0)) if rm is not None else None
            m_pts = 15.0
        elif gm is not None:
            m_wr = float(gm.win_rate)
            m_pts = max(15.0, min(95.0, 52.0 + (m_wr - 50.0) * 6.5))
            if m_wr >= 52.5:
                strong_meta_heroes.append(f"{s.hero.label} ({m_wr:.1f}%)")
            elif m_wr < 47.5:
                weak_meta_heroes.append(f"{s.hero.label} ({m_wr:.1f}%)")
        else:
            m_pts = 50.0
        meta_points.append(m_pts)

        # --- D. Против каких 3–5 вражеских героев хорош данный герой (STRATZ vs) ---
        mu = matchups.get(hid)
        good_vs: list[DraftCounterTarget] = []
        if mu and mu.get("vs"):
            raw_vs = [x for x in mu["vs"] if x.get("hero_id") not in picked_set]
            filtered = [x for x in raw_vs if int(x.get("match_count") or 0) >= 150]
            if len(filtered) < 5:
                filtered = [x for x in raw_vs if int(x.get("match_count") or 0) >= 40] or raw_vs
            filtered.sort(key=lambda x: float(x.get("synergy") or 0.0), reverse=True)
            for item in filtered[:5]:
                ehid = int(item["hero_id"])
                eh = heroes_by_id.get(ehid)
                good_vs.append(
                    DraftCounterTarget(
                        hero_id=ehid,
                        hero_name=eh.label if eh else f"Hero #{ehid}",
                        hero_internal_name=eh.name if eh else "",
                        synergy=float(item.get("synergy") or 0.0),
                    )
                )

        pick_reports.append(
            DraftPickReport(
                slot=s.slot,
                role_name=s.role_name,
                player_name=s.player_name,
                hero_id=hid,
                hero_name=s.hero.label,
                hero_internal_name=s.hero.name,
                personal_matches=p_matches,
                personal_wr=p_wr,
                personal_imp=p_imp,
                personal_tier=p_tier,
                role_fit_status=role_fit_status,
                role_share_pct=role_share_pct,
                main_role_name=main_role_short,
                meta_wr=m_wr,
                meta_tier=m_tier,
                meta_rating=m_rating,
                good_against=good_vs,
                has_matchup_data=bool(mu),
            )
        )

    players_score = int(round(sum(personal_points) / max(1, len(personal_points))))
    role_fit_score = int(round(sum(role_fit_points) / max(1, len(role_fit_points))))
    meta_score = int(round(sum(meta_points) / max(1, len(meta_points))))

    # 4. Внутренняя синергия 5 героев (STRATZ with)
    pair_synergies: list[tuple[str, str, float]] = []
    for i in range(len(slots)):
        for j in range(i + 1, len(slots)):
            h1 = slots[i].hero
            h2 = slots[j].hero
            syn_vals: list[float] = []
            mu1 = matchups.get(h1.hero_id)
            if mu1:
                rec = next((x for x in mu1.get("with") or [] if x.get("hero_id") == h2.hero_id), None)
                if rec and int(rec.get("match_count") or 0) >= 50:
                    syn_vals.append(float(rec.get("synergy") or 0.0))
            mu2 = matchups.get(h2.hero_id)
            if mu2:
                rec = next((x for x in mu2.get("with") or [] if x.get("hero_id") == h1.hero_id), None)
                if rec and int(rec.get("match_count") or 0) >= 50:
                    syn_vals.append(float(rec.get("synergy") or 0.0))
            if syn_vals:
                avg_s = round(sum(syn_vals) / len(syn_vals), 2)
                pair_synergies.append((h1.label, h2.label, avg_s))

    if pair_synergies:
        # Учитываем только положительную синергию (антисинергия не штрафует оценку)
        pos_syns = [x[2] for x in pair_synergies if x[2] > 0.0]
        pos_avg = (sum(pos_syns) / len(pair_synergies)) if pos_syns else 0.0
        strong_bonus = 6.0 * sum(1 for x in pair_synergies if x[2] > 3.5)
        pair_score = max(54.0, min(100.0, 56.0 + pos_avg * 14.0 + strong_bonus))
    else:
        pair_score = 54.0

    # 5. Баланс композиции (фронлайн, контроль, пуш, тимфайт, атрибуты, дубликаты)
    comp_score = 55.0
    if len(picked_set) < len(picked_ids):
        comp_score -= 35.0
        cons.append("В драфте выбраны одинаковые герои — проверьте 5 слотов.")

    n_front = sum(1 for h in picked_ids if h in FRONTLINE_HERO_IDS)
    n_ctrl = sum(1 for h in picked_ids if h in CONTROL_HERO_IDS)
    n_save = sum(1 for h in picked_ids if h in SAVE_TEAMFIGHT_HERO_IDS)

    elite_push_names = [s.hero.label for s in slots if get_hero_push_tier(s.hero.hero_id) == 2]
    decent_push_names = [s.hero.label for s in slots if get_hero_push_tier(s.hero.hero_id) == 1]
    total_push_power = len(elite_push_names) * 2 + len(decent_push_names)

    if n_ctrl >= 3:
        comp_score += 14.0
        pros.append(f"Отличный контроль в драфте ({n_ctrl} героев со станами/дизейблами) — легко ловить и фокусить цели.")
    elif n_ctrl == 2:
        comp_score += 6.0
    else:
        comp_score -= 16.0
        cons.append(f"Критически мало контроля ({n_ctrl} из 5 героев) — мобильные коры врага смогут безнаказанно кайтить.")

    if n_front >= 1:
        comp_score += 10.0
    else:
        comp_score -= 14.0
        cons.append("Нет выраженного фронтлайна/инициатора — команде будет тяжело начинать драки и принимать урон.")

    # 3-уровневый расчёт Tower Damage: зелёный (сильный), жёлтый (хороший, но не идеальный — напр. PA), красный (0 пуша)
    if total_push_power >= 3:
        comp_score += 11.0
        p_names = ", ".join((elite_push_names + decent_push_names)[:3])
        pros.append(f"Хороший потенциал давления на вышки и объекты ({p_names}) — проще заходить на хайграунд.")
    elif total_push_power in (1, 2):
        comp_score += 5.0 if total_push_power == 2 else 2.0
        if elite_push_names:
            warnings.append(
                f"Средний Tower Damage ({', '.join(elite_push_names)}): пуш хороший, но завязан на одного героя — "
                "при заходе на хайграунд важно его защищать."
            )
        else:
            warnings.append(
                f"Средний Tower Damage ({', '.join(decent_push_names)}): урон по вышкам хороший, но не идеальный — "
                "для уверенного захода на хайграунд пригодится Аегис или перевес."
            )
    else:
        comp_score -= 11.0
        cons.append("Слабый урон по вышкам — в драфте нет героев для давления на строения, тяжело заходить на хайграунд.")

    if n_save >= 2:
        comp_score += 8.0
        pros.append(f"Сильный тимфайт и сейв-потенциал ({n_save} героя поддержки/аое).")

    attrs = [s.hero.primary_attr for s in slots if s.hero.primary_attr]
    if attrs:
        max_attr_cnt = max(attrs.count(a) for a in set(attrs))
        if max_attr_cnt >= 4:
            comp_score -= 8.0
            cons.append("Перекос по основному атрибуту (4+ героя одного типа) — сопернику проще собраться в контр-артефакты.")

    comp_score = max(10.0, min(100.0, comp_score))
    synergy_score = int(round(pair_score * 0.62 + comp_score * 0.38))

    # 5.2. Потенциал убийства Рошана (Roshan Potential: элитные сольники, физ DPS, минус-броня)
    roshan_tiers = [(get_hero_roshan_tier(s.hero.hero_id), s.hero.label, s.hero.hero_id) for s in slots]
    roshan_pts = sum(t for t, _nm, _hid in roshan_tiers)
    has_elite_rosh = any(t == 3 for t, _nm, _hid in roshan_tiers)
    has_minus_armor = any(hid in MINUS_ARMOR_ROSHAN_IDS for _t, _nm, hid in roshan_tiers)
    has_phys_rosh = any(t >= 2 for t, _nm, _hid in roshan_tiers)
    roshan_raw = 20 + 11 * roshan_pts + (8 if has_elite_rosh else 0) + (6 if (has_minus_armor and has_phys_rosh) else 0)
    roshan_score = max(15, min(98, int(round(roshan_raw))))
    roshan_heroes = [nm for t, nm, _hid in sorted(roshan_tiers, key=lambda x: x[0], reverse=True) if t >= 2][:3]
    if not roshan_heroes:
        roshan_heroes = [nm for t, nm, _hid in roshan_tiers if t == 1][:2]

    if roshan_score >= 78:
        roshan_label = "Очень быстрый"
        roshan_level = "strong"
        pros.append(
            f"Очень быстрый Рошан ({roshan_score}/100"
            + (f": {', '.join(roshan_heroes)}" if roshan_heroes else "")
            + ") — можно забирать раннего Аегиса."
        )
    elif roshan_score >= 65:
        roshan_label = "Хороший"
        roshan_level = "good"
    elif roshan_score >= 48:
        roshan_label = "Средний"
        roshan_level = "medium"
    else:
        roshan_label = "Слабый"
        roshan_level = "weak"
        warnings.append(
            f"Медленный Рошан ({roshan_score}/100) — мало физ. урона и минус-брони, забирать Аегиса будет долго."
        )

    # 5.5. Кривая силы драфта по 5 стадиям игры (Laning, Early game, Mid game, Late game, End game)
    def _calc_offrole_profile(
        role_status: str,
        role_share: float | None,
        meta_wr: float | None,
        slot_num: int,
    ) -> tuple[int, tuple[float, float, float, float, float], float]:
        """
        Оценивает степень офф-рола героя на конкретной позиции 1–5:
          - severity = 2 ("явный бред / grief"): доля < 3% или WR на этой роли < 38% (напр. Dark Seer Carry, Medusa Sup)
          - severity = 1 ("плохой офф-рол"): 3% <= доля < 10%
          - severity = 0 ("профильная роль"): доля >= 10%
        Возвращает: (severity, stage_drops_5, lane_penalty).
        """
        if role_status != "terrible":
            return 0, (0.0, 0.0, 0.0, 0.0, 0.0), 0.0
        is_grief = (
            (role_share is None)
            or (role_share < 3.0)
            or (meta_wr is not None and meta_wr < 38.0)
        )
        if is_grief:
            core_extra = (4.0, 4.0, 8.0, 10.0, 10.0) if slot_num in (1, 2) else (0.0, 0.0, 2.0, 2.0, 2.0)
            drops = (
                34.0 + core_extra[0],
                32.0 + core_extra[1],
                28.0 + core_extra[2],
                28.0 + core_extra[3],
                28.0 + core_extra[4],
            )
            lane_pen = 38.0 if (meta_wr is not None and meta_wr < 38.0) else 34.0
            return 2, drops, lane_pen
        drops = (22.0, 20.0, 16.0, 14.0, 14.0)
        return 1, drops, 22.0

    rep_by_slot_map = {r.slot: r for r in pick_reports}
    our_offrole_info: dict[int, tuple[int, tuple[float, float, float, float, float], float]] = {}
    for s in slots:
        rep_s = rep_by_slot_map.get(s.slot)
        if rep_s is not None:
            our_offrole_info[s.slot] = _calc_offrole_profile(
                rep_s.role_fit_status, rep_s.role_share_pct, rep_s.meta_wr, s.slot
            )
        else:
            our_offrole_info[s.slot] = (0, (0.0, 0.0, 0.0, 0.0, 0.0), 0.0)

    stage_stats: list[DraftStageStat] = []
    raw_stage_scores: list[int] = []
    for idx, (st_code, st_label, st_time) in enumerate(STAGE_SPECS):
        slot_w_map = STAGE_SLOT_WEIGHTS[idx]
        weighted_sum = 0.0
        weight_total = 0.0
        weak_list: list[tuple[int, str]] = []
        for s in slots:
            curve = get_hero_stage_curve(s.hero.hero_id)
            val = float(curve[idx])
            _sev, drops, _lpen = our_offrole_info.get(s.slot, (0, (0.0,) * 5, 0.0))
            if drops[idx] > 0.0:
                val = max(14.0, val - drops[idx])
            w = slot_w_map.get(s.slot, 0.20)
            weighted_sum += val * w
            weight_total += w
            if val <= 58.0:
                weak_list.append((int(round(val)), s.hero.label))
        st_score = int(round(weighted_sum / max(0.01, weight_total)))
        st_score = max(15, min(98, st_score))
        raw_stage_scores.append(st_score)
        weak_list.sort(key=lambda x: x[0])
        stage_stats.append(
            DraftStageStat(
                code=st_code,
                label=st_label,
                time_range=st_time,
                score=st_score,
                status="strong" if st_score >= 74 else ("ok" if st_score >= 62 else "weak"),
                is_dip=st_score < 62,
                weak_heroes=[name for _v, name in weak_list[:3]],
            )
        )

    if stage_stats:
        max_st = max(st.score for st in stage_stats)
        min_st = min(st.score for st in stage_stats)
        for st in stage_stats:
            if st.score == max_st and st.score >= 70:
                st.is_peak = True
        # Если явных провалов <62 нет, но самая слабая стадия заметно ниже пика (>=12 пунктов) — помечаем жёлтым
        if not any(st.is_dip for st in stage_stats) and (max_st - min_st) >= 12:
            for st in stage_stats:
                if st.score == min_st:
                    st.status = "caution"

        dips = [st for st in stage_stats if st.is_dip]
        cautions = [st for st in stage_stats if st.status == "caution"]
        peaks = [st for st in stage_stats if st.is_peak]

        peak_txt = " · ".join(f"{st.label} ({st.score})" for st in peaks[:2])
        if dips:
            dip_txt = ", ".join(f"{st.label} ({st.score})" for st in dips)
            stage_summary = (
                (f"Пик силы: {peak_txt}  |  " if peak_txt else "")
                + f"Проседает: {dip_txt}."
            )
            for st in dips:
                wh = f" ({', '.join(st.weak_heroes)})" if st.weak_heroes else ""
                if st.score < 58:
                    cons.append(f"Драфт проседает в {st.label} ({st.score}/100){wh}.")
                else:
                    warnings.append(f"Небольшая просадка в {st.label} ({st.score}/100){wh}.")
        elif cautions:
            c_txt = ", ".join(f"{st.label} ({st.score})" for st in cautions)
            stage_summary = (
                (f"Пик силы: {peak_txt}  |  " if peak_txt else "")
                + f"Слабее остальных: {c_txt}."
            )
            for st in cautions:
                wh = f" ({', '.join(st.weak_heroes)})" if st.weak_heroes else ""
                warnings.append(f"Самая уязвимая стадия — {st.label} ({st.score}/100){wh}.")
        else:
            stage_summary = (
                (f"Пик силы: {peak_txt}  |  " if peak_txt else "")
                + "Ровный темп по всем 5 стадиям — без критических просадок."
            )
    else:
        stage_summary = ""

    # 6. Формируем расширенные человекочитаемые выводы (пул, мета, роли, BKB-контроль, урон, инициация, сустейн, отпуш, темп, синергии)
    if signature_hits:
        pros.insert(0, "Высокий опыт на героях: " + "; ".join(signature_hits[:3]) + ".")

    if len(strong_meta_heroes) >= 2 or (meta_score >= 66 and strong_meta_heroes):
        pros.append(
            f"Сильный мета-пик ({meta_score}/100): "
            + ", ".join(strong_meta_heroes[:4])
            + " стабильно держат высокий винрейт в текущем патче."
        )
    elif len(weak_meta_heroes) >= 2 or (meta_score < 48 and weak_meta_heroes):
        warnings.append(
            f"Просадка по текущей мете ({meta_score}/100): "
            + ", ".join(weak_meta_heroes[:3])
            + " сейчас имеют низкий винрейт — потребуется сильное исполнение."
        )

    # Инициация и фронтлайн
    init_names = [s.hero.label for s in slots if s.hero.hero_id in INITIATOR_HERO_IDS]
    front_names = [s.hero.label for s in slots if s.hero.hero_id in FRONTLINE_HERO_IDS]
    if init_names and front_names:
        combo_init = list(dict.fromkeys(init_names + front_names))[:3]
        pros.append(
            f"Надёжная инициация и фронтлайн ({', '.join(combo_init)}) — есть кому открывать драку и принимать первый фокус."
        )
    elif n_front >= 1 and not init_names and len(slots) >= 4:
        warnings.append(
            "Нет чистого инициатора с быстрым входом — команде может быть тяжело начинать драки без Blink Dagger и смоков."
        )

    # Контроль сквозь BKB (Debuff Immunity)
    bkb_pierce_names = [s.hero.label for s in slots if s.hero.hero_id in BKB_PIERCE_CONTROL_IDS]
    if bkb_pierce_names:
        pros.append(
            f"Есть контроль сквозь BKB ({', '.join(bkb_pierce_names[:3])}) — можно останавливать вражеских коров даже под БКБ."
        )
    elif len(slots) >= 4:
        warnings.append(
            "Нет контроля сквозь BKB — вражеские коры под БКБ смогут свободно драться (нужны сейв, кайт или выманивание БКБ)."
        )

    # Баланс типов урона (физический / магический)
    phys_names = [s.hero.label for s in slots if s.hero.hero_id in PHYSICAL_DPS_HERO_IDS]
    magic_names = [s.hero.label for s in slots if s.hero.hero_id in MAGIC_BURST_HERO_IDS]
    if len(phys_names) >= 1 and len(magic_names) >= 2 or (len(phys_names) >= 2 and len(magic_names) >= 1):
        pros.append(
            f"Сбалансированный урон (физ: {', '.join(phys_names[:2])} · маг: {', '.join(magic_names[:2])}) — "
            "врагам придётся тратиться и на броню, и на маг-резист/BKB."
        )
    elif len(slots) >= 4 and len(phys_names) == 0:
        cons.append(
            "Почти весь урон магический — вражеские BKB и Pipe сильно обесценят драфт после 20-й минуты."
        )
    elif len(slots) >= 4 and len(magic_names) == 0:
        warnings.append(
            "Драфт завязан почти только на физический урон — сопернику выгодно собирать броню, Crimson Guard и Ghost Scepter."
        )

    # Баланс дальности атаки (Melee vs Ranged; Troll Warlord [95] гибрид, не штрафуем как чистого melee)
    n_ranged = sum(1 for s in slots if s.hero.hero_id in RANGED_HERO_IDS)
    n_pure_melee = sum(1 for s in slots if s.hero.hero_id not in RANGED_HERO_IDS and s.hero.hero_id != 95)
    if len(slots) >= 5 and n_pure_melee >= 4:
        warnings.append(
            f"Перевес героев ближнего боя ({n_pure_melee} melee) — уязвимость к AOE-прокастам и кайтингу при заходе на хайграунд."
        )
    elif len(slots) >= 5 and n_ranged >= 4 and n_front == 0:
        warnings.append(
            f"Хрупкий драфт дальнего боя ({n_ranged} ranged без плотного фронтлайна) — тяжело принимать прыжки в заднюю линию."
        )

    # Отпуш линий и защита хайграунда (Wave Clear)
    wave_clear_names = [s.hero.label for s in slots if s.hero.hero_id in WAVE_CLEAR_HERO_IDS]
    if len(wave_clear_names) >= 2:
        pros.append(
            f"Уверенный отпуш линий и защита хайграунда ({', '.join(wave_clear_names[:3])}) — врагам будет сложно быстро сломать базу."
        )
    elif len(slots) >= 4 and len(wave_clear_names) == 0:
        warnings.append(
            "Слабый отпуш пачек крипов — при отставании будет тяжело сдерживать пуш и защищать хайграунд."
        )

    # Сустейн / лечение / сейв в затяжных драках
    sustain_names = [s.hero.label for s in slots if s.hero.hero_id in SUSTAIN_HEAL_HERO_IDS]
    if sustain_names:
        pros.append(
            f"Хороший сустейн и выживаемость ({', '.join(sustain_names[:3])}) — команда дольше живёт в затяжных файтах и быстрее восстанавливается."
        )

    # Жадность и распределение фарма среди 3 коров (POS 1–3)
    core_slots = [s for s in slots if s.slot in (1, 2, 3)]
    greedy_cores = [s.hero.label for s in core_slots if s.hero.hero_id in GREEDY_CORE_HERO_IDS]
    if len(greedy_cores) >= 3:
        warnings.append(
            f"Жадный пик коров ({', '.join(greedy_cores)}) — всем троим нужно много фарма, на карте может не хватить пространства до 20-й минуты."
        )
    elif len(core_slots) >= 3 and len(greedy_cores) <= 1 and stage_stats:
        early_mid_avg = (stage_stats[1].score + stage_stats[2].score) / 2.0
        if early_mid_avg >= 72.0:
            pros.append(
                "Грамотное распределение фарма — активные мидер и оффлейнер создают темп и пространство под керри."
            )

    # Окно победы и темп игры по 5 стадиям
    if stage_stats and len(stage_stats) >= 5:
        lan_sc, ear_sc, mid_sc, lat_sc, end_sc = [st.score for st in stage_stats[:5]]
        max_em = max(ear_sc, mid_sc)
        min_le = min(lat_sc, end_sc)
        if lat_sc >= 75 and lan_sc >= 64:
            pros.append(
                f"Сильный лейт-потенциал (Late {lat_sc}/100 · End {end_sc}/100) — комфортно играть от фарма и скейла в позднюю стадию."
            )
        elif max_em >= 74 and (max_em - min_le) >= 9:
            warnings.append(
                f"Темповый драфт (пик в Early/Mid {max_em}/100, спад к лейту {min_le}/100): важно забирать Рошана и вышки до 35-й минуты."
            )
        elif min(st.score for st in stage_stats) >= 66 and (max(st.score for st in stage_stats) - min(st.score for st in stage_stats)) < 12:
            pros.append(
                "Ровный темп на всех 5 стадиях игры (от линий до лейта без просадок) — гибкий пик под любой сценарий."
            )

    if role_fit_score >= 76 and terrible_role_count == 0 and len(slots) >= 5:
        pros.append("Все 5 героев стоят на своих профильных позициях — нет просадок по ролям.")

    our_synergies = [
        f"{a} + {b} ({val:+.1f}%)"
        for a, b, val in sorted([x for x in pair_synergies if x[2] >= 1.5], key=lambda x: x[2], reverse=True)[:5]
    ]
    our_antisynergies = [
        f"{a} + {b} ({val:+.1f}%)"
        for a, b, val in sorted([x for x in pair_synergies if x[2] <= -1.5], key=lambda x: x[2])[:4]
    ]
    if pair_synergies:
        best_pairs = sorted([x for x in pair_synergies if x[2] >= 2.0], key=lambda x: x[2], reverse=True)[:3]
        if best_pairs:
            p_txt = ", ".join(f"{a} + {b} ({val:+.1f}%)" for a, b, val in best_pairs)
            pros.append(f"Сильные парные связки STRATZ: {p_txt}.")
        bad_pairs = sorted([x for x in pair_synergies if x[2] <= -2.0], key=lambda x: x[2])[:2]
        if bad_pairs:
            bp_txt = ", ".join(f"{a} + {b} ({val:+.1f}%)" for a, b, val in bad_pairs)
            warnings.append(f"Заметная антисинергия внутри драфта: {bp_txt} — герои частично мешают друг другу.")

    # Самые жёсткие проблемы поднимаем в самый верх списка рисков
    top_risks: list[str] = []
    top_risks.extend(terrible_role_msgs)
    if weak_pool_risks:
        top_risks.append("Недостаточно опыта на героях: " + "; ".join(weak_pool_risks[:3]) + ".")
    if low_wr_risks:
        top_risks.append("Низкий личный WR на опытном герое: " + "; ".join(low_wr_risks[:2]) + ".")
    cons = top_risks + cons

    if strong_meta_heroes:
        meta_notes.append("В текущей Immortal мете сильны: " + ", ".join(strong_meta_heroes[:4]) + ".")
    if weak_meta_heroes:
        meta_notes.append("Проседают в текущей мете: " + ", ".join(weak_meta_heroes[:3]) + ".")
    if not meta_notes:
        meta_notes.append("По текущей мете пик нейтральный.")

    # 6.5. Прямое противостояние «Наш драфт vs Пик врага» + позиционная оценка драфта врагов
    enemy_comparison: EnemyDraftComparison | None = None
    enemy_score_adj = 0.0
    if enemy_slot_map:
        enemy_slot_items = sorted(enemy_slot_map.items())  # [(slot, hid), ...]
        enemy_names = [heroes_by_id[eid].label for _sl, eid in enemy_slot_items]

        def _direct_vs(ally_hid: int, enemy_hid: int) -> float | None:
            vals: list[float] = []
            mu_a = matchups.get(ally_hid)
            if mu_a:
                rec1 = next((x for x in mu_a.get("vs") or [] if x.get("hero_id") == enemy_hid), None)
                if rec1 and int(rec1.get("match_count") or 0) >= 40:
                    vals.append(float(rec1.get("synergy") or 0.0))
            mu_e = matchups.get(enemy_hid)
            if mu_e:
                rec2 = next((x for x in mu_e.get("vs") or [] if x.get("hero_id") == ally_hid), None)
                if rec2 and int(rec2.get("match_count") or 0) >= 40:
                    vals.append(-float(rec2.get("synergy") or 0.0))
            return round(sum(vals) / len(vals), 2) if vals else None

        def _direct_with(hid_a: int, hid_b: int) -> float | None:
            vals: list[float] = []
            mu_a = matchups.get(hid_a)
            if mu_a:
                rec1 = next((x for x in mu_a.get("with") or [] if x.get("hero_id") == hid_b), None)
                if rec1 and int(rec1.get("match_count") or 0) >= 50:
                    vals.append(float(rec1.get("synergy") or 0.0))
            mu_b = matchups.get(hid_b)
            if mu_b:
                rec2 = next((x for x in mu_b.get("with") or [] if x.get("hero_id") == hid_a), None)
                if rec2 and int(rec2.get("match_count") or 0) >= 50:
                    vals.append(float(rec2.get("synergy") or 0.0))
            return round(sum(vals) / len(vals), 2) if vals else None

        # A. Сначала вычисляем позиционную валидность каждого врага (чтобы все матчапы и линии учитывали офф-рол!)
        enemy_picks: list[EnemyPickReport] = []
        en_role_pts: list[float] = []
        en_meta_pts: list[float] = []
        en_terrible_roles = 0
        en_grief_roles = 0
        en_offrole_msgs: list[str] = []
        en_offrole_info: dict[int, tuple[int, tuple[float, float, float, float, float], float]] = {}
        en_pick_by_slot: dict[int, EnemyPickReport] = {}
        en_sev_by_hid: dict[int, int] = {}

        for eslot, ehid in enemy_slot_items:
            eh = heroes_by_id[ehid]
            epos_id = f"POSITION_{eslot}"
            erole_short = POS_SHORT_RU.get(epos_id, f"Pos {eslot}")
            epos_counts = hero_pos_counts.get(ehid)
            etot_g = sum(epos_counts.values()) if epos_counts else 0
            erole_status = "unknown"
            eshare: float | None = None
            emain_short = erole_short

            if etot_g >= 50 and epos_counts:
                eslot_g = epos_counts.get(epos_id, 0)
                eshare = round((eslot_g / etot_g) * 100.0, 1)
                emain_pos = max(epos_counts.items(), key=lambda kv: kv[1])[0]
                emain_short = POS_SHORT_RU.get(emain_pos, emain_pos)
                if eshare < 10.0:
                    erole_status = "terrible"
                    en_terrible_roles += 1
                    en_role_pts.append(12.0 if eshare >= 3.0 else 4.0)
                    en_offrole_msgs.append(f"{eh.label} не на своей роли ({erole_short}, доля {eshare:.1f}%, мейн {emain_short})")
                elif eshare >= 35.0:
                    erole_status = "good"
                    en_role_pts.append(96.0)
                else:
                    erole_status = "good"
                    en_role_pts.append(80.0)
            elif ehid in FALLBACK_MAIN_POS:
                allowed = FALLBACK_MAIN_POS[ehid]
                first_p = sorted(allowed)[0]
                emain_short = POS_SHORT_RU.get(first_p, first_p)
                if epos_id not in allowed:
                    erole_status = "terrible"
                    en_terrible_roles += 1
                    en_role_pts.append(6.0)
                    en_offrole_msgs.append(f"{eh.label} не на своей роли ({erole_short}, мейн {emain_short})")
                else:
                    erole_status = "good"
                    en_role_pts.append(88.0)
            else:
                en_role_pts.append(72.0)

            erm = role_meta_lookup.get((ehid, epos_id))
            egm = gen_meta.get(ehid)
            em_wr: float | None = None
            em_tier = ""
            if erm is not None and erole_status != "terrible":
                em_wr = float(getattr(erm, "win_rate", 50.0))
                em_tier = str(getattr(erm, "tier", ""))
                en_meta_pts.append(float(getattr(erm, "rating", 50)))
            elif erole_status == "terrible":
                raw_erm_wr = float(getattr(erm, "win_rate", 35.0)) if erm is not None else 34.0
                # На выборке в 0.1% игр случайный WR может быть 50%, поэтому реальная оценка офф-рола ограничена сверху
                em_wr = min(raw_erm_wr, 36.0) if (eshare is None or eshare < 3.0) else min(raw_erm_wr, 43.0)
                en_meta_pts.append(14.0 if (eshare is None or eshare < 3.0) else 22.0)
            elif egm is not None:
                em_wr = float(egm.win_rate)
                en_meta_pts.append(max(15.0, min(95.0, 52.0 + (em_wr - 50.0) * 6.5)))
            else:
                en_meta_pts.append(50.0)

            e_off = _calc_offrole_profile(erole_status, eshare, em_wr, eslot)
            en_offrole_info[eslot] = e_off
            en_sev_by_hid[ehid] = e_off[0]
            if e_off[0] >= 2:
                en_grief_roles += 1

            ep_rep = EnemyPickReport(
                slot=eslot,
                role_name=erole_short,
                hero_id=ehid,
                hero_name=eh.label,
                hero_internal_name=eh.name,
                role_fit_status=erole_status,
                role_share_pct=eshare,
                main_role_name=emain_short,
                meta_wr=round(em_wr, 1) if em_wr is not None else None,
                meta_tier=em_tier,
                vs_our_avg=None,
            )
            enemy_picks.append(ep_rep)
            en_pick_by_slot[eslot] = ep_rep

        our_sev_by_hid = {s.hero.hero_id: our_offrole_info.get(s.slot, (0, (0.0,) * 5, 0.0))[0] for s in slots}
        our_grief_roles = sum(1 for v in our_offrole_info.values() if v[0] >= 2)
        our_bad_roles = sum(1 for v in our_offrole_info.values() if v[0] == 1)
        en_bad_roles = sum(1 for v in en_offrole_info.values() if v[0] == 1)

        def _role_adjusted_vs(ally_hid: int, enemy_hid: int, raw_dv: float | None) -> float | None:
            """
            Корректирует глобальный STRATZ vs с учётом реальных позиций:
            офф-рол враг (напр. Dark Seer Carry или Medusa Sup) не работает как контрпик,
            а становится лёгкой целью для наших профильных героев (и наоборот).
            """
            o_sev = our_sev_by_hid.get(ally_hid, 0)
            e_sev = en_sev_by_hid.get(enemy_hid, 0)
            if raw_dv is None and o_sev == 0 and e_sev == 0:
                return None
            val = float(raw_dv) if raw_dv is not None else 0.0
            if e_sev >= 2 and o_sev == 0:
                val = max(1.8, val + 2.6)
            elif e_sev == 1 and o_sev == 0:
                val = max(0.4, (val * 0.45 if val < 0 else val) + 1.1)
            elif o_sev >= 2 and e_sev == 0:
                val = min(-1.8, val - 2.6)
            elif o_sev == 1 and e_sev == 0:
                val = min(-0.4, (val * 0.45 if val > 0 else val) - 1.1)
            return round(val, 2)

        # B. Все пары Наш герой vs Враг (с защитой от ложных контрпиков на офф-рол героях)
        vs_pairs: list[tuple[str, str, float, int, int]] = []  # (ally_lbl, en_lbl, eff_dv, o_sev, e_sev)
        raw_vs_pairs_cnt = 0
        vs_by_enemy: dict[int, list[float]] = {eid: [] for eid in clean_enemies}
        total_pairs = len(slots) * len(clean_enemies)
        for s in slots:
            h_ally = s.hero
            o_sev = our_sev_by_hid.get(h_ally.hero_id, 0)
            for eid in clean_enemies:
                h_en = heroes_by_id[eid]
                e_sev = en_sev_by_hid.get(eid, 0)
                raw_dv = _direct_vs(h_ally.hero_id, eid)
                if raw_dv is not None:
                    raw_vs_pairs_cnt += 1
                eff_dv = _role_adjusted_vs(h_ally.hero_id, eid, raw_dv)
                if eff_dv is not None:
                    vs_pairs.append((h_ally.label, h_en.label, eff_dv, o_sev, e_sev))
                    vs_by_enemy[eid].append(-eff_dv)  # с точки зрения врага (+ => враг контрит нас)

        for ep_rep in enemy_picks:
            evs_list = vs_by_enemy.get(ep_rep.hero_id) or []
            ep_rep.vs_our_avg = round(sum(evs_list) / len(evs_list), 2) if evs_list else None

        avg_vs = (sum(x[2] for x in vs_pairs) / len(vs_pairs)) if vs_pairs else None
        best_mu = [
            f"{a} > {e} ({v:+.1f}%)"
            for a, e, v, _os, _es in sorted([x for x in vs_pairs if x[2] >= 1.2], key=lambda x: x[2], reverse=True)[:4]
        ]
        # Офф-рол враги не считаются «опасными вражескими контрпиками»
        worst_mu = [
            f"{a} < {e} ({v:+.1f}%)"
            for a, e, v, _os, _es in sorted([x for x in vs_pairs if x[2] <= -1.4 and x[4] == 0], key=lambda x: x[2])[:4]
        ]

        # C. Внутренняя синергия и антисинергия врагов (STRATZ with) + баланс их композиции
        en_pair_syns: list[tuple[str, str, float]] = []
        for i in range(len(clean_enemies)):
            for j in range(i + 1, len(clean_enemies)):
                eh1, eh2 = clean_enemies[i], clean_enemies[j]
                sv_val = _direct_with(eh1, eh2)
                if sv_val is not None:
                    en_pair_syns.append((heroes_by_id[eh1].label, heroes_by_id[eh2].label, sv_val))

        enemy_synergies = [
            f"{a} + {b} ({v:+.1f}%)"
            for a, b, v in sorted([x for x in en_pair_syns if x[2] >= 1.5], key=lambda x: x[2], reverse=True)[:4]
        ]
        enemy_antisynergies = [
            f"{a} + {b} ({v:+.1f}%)"
            for a, b, v in sorted([x for x in en_pair_syns if x[2] <= -1.5], key=lambda x: x[2])[:4]
        ]

        if en_pair_syns:
            en_avg_syn = sum(x[2] for x in en_pair_syns) / len(en_pair_syns)
            en_pair_sc = max(25.0, min(98.0, 56.0 + en_avg_syn * 13.0))
        else:
            en_pair_sc = 54.0

        en_front = sum(1 for h in clean_enemies if h in FRONTLINE_HERO_IDS)
        en_ctrl = sum(1 for h in clean_enemies if h in CONTROL_HERO_IDS)
        en_save = sum(1 for h in clean_enemies if h in SAVE_TEAMFIGHT_HERO_IDS)
        en_push = sum(get_hero_push_tier(h) for h in clean_enemies)
        en_comp_sc = 55.0
        en_comp_sc += 12.0 if en_ctrl >= 3 else (5.0 if en_ctrl == 2 else -14.0)
        en_comp_sc += 9.0 if en_front >= 1 else -12.0
        en_comp_sc += 9.0 if en_push >= 3 else (3.0 if en_push >= 1 else -9.0)
        en_comp_sc += 6.0 if en_save >= 2 else 0.0
        en_comp_sc = max(18.0, min(98.0, en_comp_sc))

        enemy_role_fit_score = max(
            5,
            int(round(sum(en_role_pts) / max(1, len(en_role_pts)) - en_terrible_roles * 20 - en_grief_roles * 14)),
        )
        enemy_synergy_score = int(round(en_pair_sc * 0.48 + en_comp_sc * 0.52))
        enemy_meta_score = int(round(sum(en_meta_pts) / max(1, len(en_meta_pts))))
        enemy_draft_score = int(round(enemy_meta_score * 0.41 + enemy_synergy_score * 0.41 + enemy_role_fit_score * 0.18))
        if en_grief_roles >= 2 or en_terrible_roles >= 2:
            enemy_draft_score = min(enemy_draft_score, 22)
        elif en_grief_roles == 1:
            enemy_draft_score = min(enemy_draft_score, 34)
        elif en_terrible_roles == 1:
            enemy_draft_score = min(enemy_draft_score, 45)
        enemy_draft_score = max(5, min(98, enemy_draft_score))
        enemy_draft_label = "Сильный драфт" if enemy_draft_score >= 68 else ("Нормальный" if enemy_draft_score >= 50 else "Слабый драфт")
        enemy_draft_level = "bad" if enemy_draft_score >= 68 else ("normal" if enemy_draft_score >= 50 else "good")

        # Вражеский Рошан
        en_rosh_pts = sum(30 if get_hero_roshan_tier(h) == 2 else (14 if get_hero_roshan_tier(h) == 1 else 0) for h in clean_enemies)
        enemy_roshan_score = max(20, min(98, 28 + en_rosh_pts))
        enemy_roshan_label = "Очень быстрый" if enemy_roshan_score >= 82 else ("Хороший" if enemy_roshan_score >= 64 else ("Средний" if enemy_roshan_score >= 46 else "Слабый"))

        enemy_strengths: list[str] = []
        enemy_weaknesses: list[str] = []
        if enemy_synergies and en_grief_roles < 2:
            enemy_strengths.append("Сильные связки врага: " + ", ".join(enemy_synergies[:2]))
        if en_ctrl >= 3:
            enemy_strengths.append(f"Много контроля ({en_ctrl} героев со станами) — опасно подставляться")
        if en_save >= 2:
            enemy_strengths.append(f"Сильный тимфайт / сейв ({en_save} героев)")
        if enemy_roshan_score >= 72:
            enemy_strengths.append(f"Быстрый Рошан у врага ({enemy_roshan_score}/100) — нужен контроль рошпита")
        if en_offrole_msgs:
            enemy_weaknesses.append("Бред с позициями врага: " + "; ".join(en_offrole_msgs[:3]))
        if enemy_antisynergies:
            enemy_weaknesses.append("Антисинергии врага: " + ", ".join(enemy_antisynergies[:2]))
        if en_ctrl <= 1 and len(clean_enemies) >= 4:
            enemy_weaknesses.append(f"У врага почти нет контроля ({en_ctrl} стан) — можно смело играть агрессивно/мобильно")
        if en_front == 0 and len(clean_enemies) >= 4:
            enemy_weaknesses.append("У врага нет фронтлайна — их легко взрывать первым фокусом")
        if en_push == 0 and len(clean_enemies) >= 4:
            enemy_weaknesses.append("У врага слабый пуш вышек — они плохо заходят на хайграунд")

        # D. Полейновый разбор: Easy (наши 1+5 vs враги 3+4), Mid (2 vs 2), Hard (наши 3+4 vs враги 1+5)
        # Учитываем: реальную валидность роли (офф-рол/гриф), позиционный WR, синергию дуо-линии и STRATZ vs!
        ally_by_slot = {s.slot: s.hero for s in slots}
        lane_defs = [
            ("easy", "Easy Lane (наши 1+5 vs враги 3+4)", [1, 5], [3, 4]),
            ("mid", "Mid Lane (наш 2 vs враг 2)", [2], [2]),
            ("hard", "Hard Lane (наши 3+4 vs враги 1+5)", [3, 4], [1, 5]),
        ]

        def _side_lane_power(
            side_pairs: list[tuple[int, Hero]],
            is_ally: bool,
        ) -> tuple[float, int, int, list[str]]:
            """Возвращает (эффективная сила линии, кол-во grief, кол-во bad_offrole, список заметок об офф-ролах)."""
            vals: list[float] = []
            ws: list[float] = []
            grief_cnt = 0
            bad_cnt = 0
            notes: list[str] = []

            for sl, h in side_pairs:
                base_l = float(get_hero_stage_curve(h.hero_id)[0])
                if is_ally:
                    rep_a = rep_by_slot_map.get(sl)
                    sev, _dr, lpen = our_offrole_info.get(sl, (0, (0.0,) * 5, 0.0))
                    m_wr = rep_a.meta_wr if rep_a else None
                    r_sh = rep_a.role_share_pct if rep_a else None
                    r_nm = POS_SHORT_RU.get(f"POSITION_{sl}", f"Pos {sl}")
                else:
                    rep_e = en_pick_by_slot.get(sl)
                    sev, _dr, lpen = en_offrole_info.get(sl, (0, (0.0,) * 5, 0.0))
                    m_wr = rep_e.meta_wr if rep_e else None
                    r_sh = rep_e.role_share_pct if rep_e else None
                    r_nm = rep_e.role_name if rep_e else POS_SHORT_RU.get(f"POSITION_{sl}", f"Pos {sl}")

                eff = base_l - lpen
                if sev == 0 and m_wr is not None:
                    eff += max(-5.0, min(5.0, (m_wr - 50.0) * 0.85))
                elif sev >= 1 and m_wr is not None and m_wr < 42.0:
                    eff -= min(8.0, (42.0 - m_wr) * 0.45)

                eff = max(12.0, min(95.0, eff))
                # На дуо-линии кор (Pos 1 / Pos 3) весит 55%, саппорт (Pos 4 / Pos 5) — 45%
                w = 0.55 if (len(side_pairs) == 2 and sl in (1, 3)) else (0.45 if len(side_pairs) == 2 else 1.0)
                vals.append(eff * w)
                ws.append(w)

                if sev >= 2:
                    grief_cnt += 1
                    sh_txt = f", {r_sh:.1f}%" if r_sh is not None else ""
                    notes.append(f"{h.label} ({r_nm}{sh_txt})")
                elif sev == 1:
                    bad_cnt += 1
                    sh_txt = f", {r_sh:.1f}%" if r_sh is not None else ""
                    notes.append(f"{h.label} ({r_nm}{sh_txt})")

            power = sum(vals) / max(0.01, sum(ws))

            # Синергия/антисинергия дуо-линии (2v2): офф-рол линия не получает бонус за обычную синергию
            if len(side_pairs) == 2:
                pair_w = _direct_with(side_pairs[0][1].hero_id, side_pairs[1][1].hero_id)
                if pair_w is not None:
                    if grief_cnt == 0 and bad_cnt == 0:
                        power += max(-5.0, min(5.0, pair_w * 1.4))
                    elif pair_w < 0:
                        power += max(-5.0, pair_w * 1.4)

            return power, grief_cnt, bad_cnt, notes

        lane_matchups: list[LaneMatchupReport] = []
        easy_win_lanes: list[str] = []
        grief_lose_lanes: list[str] = []
        for lkey, llabel, our_sl, en_sl in lane_defs:
            o_pairs = [(s, ally_by_slot[s]) for s in our_sl if s in ally_by_slot]
            e_pairs = [(s, heroes_by_id[enemy_slot_map[s]]) for s in en_sl if s in enemy_slot_map]
            if not o_pairs or not e_pairs:
                continue
            o_hs = [h for _s, h in o_pairs]
            e_hs = [h for _s, h in e_pairs]

            o_laning, o_grief, o_bad, o_off_notes = _side_lane_power(o_pairs, is_ally=True)
            e_laning, e_grief, e_bad, e_off_notes = _side_lane_power(e_pairs, is_ally=False)

            l_vs_eff: list[float] = []
            for oh in o_hs:
                for eh in e_hs:
                    rv = _direct_vs(oh.hero_id, eh.hero_id)
                    ev_adj = _role_adjusted_vs(oh.hero_id, eh.hero_id, rv)
                    if ev_adj is not None:
                        l_vs_eff.append(ev_adj)
            l_vs_avg = round(sum(l_vs_eff) / len(l_vs_eff), 2) if l_vs_eff else None

            l_delta = int(round(o_laning - e_laning))
            l_sc = max(8, min(95, int(round(50.0 + (l_vs_avg or 0.0) * 5.0 + l_delta * 1.15))))

            # Жёсткие пороги для явного бреда с позициями на линии (напр. Dark Seer Carry или Medusa Support)
            if e_grief >= 2 and o_grief == 0 and o_bad == 0:
                l_sc = max(l_sc, 88)
            elif e_grief >= 1 and o_grief == 0 and o_bad == 0:
                l_sc = max(l_sc, 74)
            elif e_bad >= 1 and o_grief == 0 and o_bad == 0:
                l_sc = max(l_sc, 63)

            if o_grief >= 2 and e_grief == 0 and e_bad == 0:
                l_sc = min(l_sc, 12)
            elif o_grief >= 1 and e_grief == 0 and e_bad == 0:
                l_sc = min(l_sc, 26)
            elif o_bad >= 1 and e_grief == 0 and e_bad == 0:
                l_sc = min(l_sc, 37)

            if l_sc >= 72:
                lv_lbl, lv_lvl = "Лёгкая победа", "good"
            elif l_sc >= 57:
                lv_lbl, lv_lvl = "Наш перевес", "good"
            elif l_sc <= 28:
                lv_lbl, lv_lvl = "Провал линии", "bad"
            elif l_sc <= 43:
                lv_lbl, lv_lvl = "Перевес врага", "bad"
            else:
                lv_lbl, lv_lvl = "Ровная линия", "normal"

            lane_note_parts: list[str] = []
            if e_off_notes:
                lane_note_parts.append("У врага не на роли: " + ", ".join(e_off_notes))
            if o_off_notes:
                lane_note_parts.append("У нас не на роли: " + ", ".join(o_off_notes))
            lane_note = " · ".join(lane_note_parts)

            short_lane_name = llabel.split(" (")[0]
            if e_off_notes and lv_lvl == "good":
                easy_win_lanes.append(f"{short_lane_name} ({', '.join(e_off_notes)})")
            if o_off_notes and lv_lvl == "bad":
                grief_lose_lanes.append(f"{short_lane_name} ({', '.join(o_off_notes)})")

            lane_matchups.append(
                LaneMatchupReport(
                    lane_key=lkey,
                    lane_label=llabel,
                    our_heroes=[h.label for h in o_hs],
                    enemy_heroes=[h.label for h in e_hs],
                    avg_vs_pct=l_vs_avg,
                    laning_delta=l_delta,
                    score=l_sc,
                    verdict_label=lv_lbl,
                    verdict_level=lv_lvl,
                    note=lane_note,
                )
            )

        # E. Сравнение 5 стадий игры: Наша команда vs Враги (с учётом офф-рол штрафов врагов!)
        stage_deltas: list[tuple[str, int, int, int]] = []
        if stage_stats:
            for idx, st in enumerate(stage_stats):
                sw = STAGE_SLOT_WEIGHTS[idx]
                ew_sum = 0.0
                ew_tot = 0.0
                for eslot, eid in enemy_slot_items:
                    w = sw.get(eslot, 0.20)
                    e_val = float(get_hero_stage_curve(eid)[idx])
                    _esev, edrops, _elpen = en_offrole_info.get(eslot, (0, (0.0,) * 5, 0.0))
                    if edrops[idx] > 0.0:
                        e_val = max(14.0, e_val - edrops[idx])
                    ew_sum += e_val * w
                    ew_tot += w
                en_st = max(14, min(98, int(round(ew_sum / max(0.01, ew_tot)))))
                stage_deltas.append((st.label, st.score, en_st, st.score - en_st))

        stronger_st = [f"{lbl} ({d:+d})" for lbl, _o, _e, d in stage_deltas if d >= 5]
        weaker_st = [f"{lbl} ({d:+d})" for lbl, _o, _e, d in stage_deltas if d <= -5]
        avg_stage_delta = (sum(d for _, _, _, d in stage_deltas) / len(stage_deltas)) if stage_deltas else 0.0
        avg_lane_sc = (sum(lm.score for lm in lane_matchups) / len(lane_matchups)) if lane_matchups else 50.0

        # Итоговый балл матчапа: STRATZ vs + 5 стадий + линии + прямой перевес из-за офф-ролов!
        offrole_diff_pts = (en_grief_roles * 13.0 + en_bad_roles * 6.5) - (our_grief_roles * 13.0 + our_bad_roles * 6.5)
        lane_adj_pts = (avg_lane_sc - 50.0) * 0.35
        if avg_vs is not None:
            mu_raw = 53.0 + avg_vs * 10.5 + avg_stage_delta * 0.45 + lane_adj_pts + offrole_diff_pts
            enemy_score_adj = max(-7.0, min(7.0, avg_vs * 2.5 + offrole_diff_pts * 0.18))
        else:
            mu_raw = 52.0 + avg_stage_delta * 0.95 + lane_adj_pts + offrole_diff_pts
            enemy_score_adj = max(-6.0, min(6.0, offrole_diff_pts * 0.20))

        mu_sc = max(10, min(96, int(round(mu_raw))))
        if en_grief_roles >= 2 and our_grief_roles == 0 and our_bad_roles == 0:
            mu_sc = max(mu_sc, 84)
        elif en_grief_roles >= 1 and our_grief_roles == 0 and our_bad_roles == 0:
            mu_sc = max(mu_sc, 70)
        if our_grief_roles >= 2 and en_grief_roles == 0 and en_bad_roles == 0:
            mu_sc = min(mu_sc, 22)
        elif our_grief_roles >= 1 and en_grief_roles == 0 and en_bad_roles == 0:
            mu_sc = min(mu_sc, 34)

        if mu_sc >= 76:
            e_verdict, e_level = "Лёгкий матчап", "good"
        elif mu_sc >= 62:
            e_verdict, e_level = "Перевес против врагов", "good"
        elif mu_sc >= 46:
            e_verdict, e_level = "Ровный матчап", "normal"
        elif mu_sc >= 32:
            e_verdict, e_level = "Тяжёлый матчап", "bad"
        else:
            e_verdict, e_level = "Очень тяжёлый матчап", "bad"

        # Итоговые списки: «Против чего наш драфт ХОРОШ» и «Против чего наш драфт УЯЗВИМ»
        good_against_enemy: list[str] = []
        bad_against_enemy: list[str] = []
        if easy_win_lanes:
            good_against_enemy.append("Халявные линии из-за офф-ролов врага: " + "; ".join(easy_win_lanes))
        if best_mu:
            good_against_enemy.append("Сильные контрпики: " + ", ".join(best_mu[:3]))
        win_lanes = [lm.lane_label.split(" (")[0] for lm in lane_matchups if lm.verdict_level == "good"]
        if win_lanes and not easy_win_lanes:
            good_against_enemy.append("Ожидаемый перевес на линиях: " + ", ".join(win_lanes))
        if stronger_st:
            good_against_enemy.append("Наш пик сильнее по стадиям: " + ", ".join(stronger_st[:2]))
        for ew in enemy_weaknesses[:2]:
            good_against_enemy.append(ew)

        if grief_lose_lanes:
            bad_against_enemy.append("Провал линий из-за наших офф-ролов: " + "; ".join(grief_lose_lanes))
        if worst_mu:
            bad_against_enemy.append("Опасные вражеские контрпики: " + ", ".join(worst_mu[:3]))
        lose_lanes = [lm.lane_label.split(" (")[0] for lm in lane_matchups if lm.verdict_level == "bad"]
        if lose_lanes and not grief_lose_lanes:
            bad_against_enemy.append("Тяжёлые линии против врага: " + ", ".join(lose_lanes))
        if weaker_st:
            bad_against_enemy.append("Враги сильнее по стадиям: " + ", ".join(weaker_st[:2]))
        for es in enemy_strengths[:2]:
            bad_against_enemy.append(es)

        tac_parts: list[str] = []
        if en_grief_roles > 0:
            tac_parts.append(f"У врага сломаны роли ({en_grief_roles} явных офф-рола) — высокий шанс лёгкой победы")
        if avg_vs is not None:
            tac_parts.append(f"Перевес vs с учётом ролей: {avg_vs:+.2f}% ({raw_vs_pairs_cnt}/{total_pairs} пар STRATZ)")
        else:
            tac_parts.append("Нажмите «Загрузить синергии» для точных % контрпиков и связок STRATZ")
        if stronger_st:
            tac_parts.append("Мы сильнее: " + ", ".join(stronger_st[:2]))
        if weaker_st:
            tac_parts.append("Враги сильнее: " + ", ".join(weaker_st[:2]))
        tactical_summary = " · ".join(tac_parts) + "."

        enemy_comparison = EnemyDraftComparison(
            enemy_names=enemy_names,
            verdict_label=e_verdict,
            verdict_level=e_level,
            matchup_score=mu_sc,
            avg_vs_pct=round(avg_vs, 2) if avg_vs is not None else None,
            covered_pairs=len(vs_pairs),
            total_pairs=total_pairs,
            best_matchups=best_mu,
            worst_matchups=worst_mu,
            stage_deltas=stage_deltas,
            tactical_summary=tactical_summary,
            enemy_picks=enemy_picks,
            enemy_draft_score=enemy_draft_score,
            enemy_draft_label=enemy_draft_label,
            enemy_draft_level=enemy_draft_level,
            enemy_role_fit_score=enemy_role_fit_score,
            enemy_synergy_score=enemy_synergy_score,
            enemy_meta_score=enemy_meta_score,
            enemy_roshan_score=enemy_roshan_score,
            enemy_roshan_label=enemy_roshan_label,
            enemy_synergies=enemy_synergies,
            enemy_antisynergies=enemy_antisynergies,
            enemy_strengths=enemy_strengths,
            enemy_weaknesses=enemy_weaknesses,
            lane_matchups=lane_matchups,
            good_against_enemy=good_against_enemy,
            bad_against_enemy=bad_against_enemy,
        )
        if mu_sc >= 62:
            extra_mu = f" ({', '.join(best_mu[:2])})" if best_mu else ""
            pros.append(f"Выгодный матчап против пика врага ({mu_sc}/100 · {e_verdict}){extra_mu}.")
        elif mu_sc <= 44:
            extra_mu = f" ({', '.join(worst_mu[:2])})" if worst_mu else ""
            cons.append(f"Сложный матчап против пика врага ({mu_sc}/100 · {e_verdict}){extra_mu}.")

    # 7. Итоговый взвешенный балл (асимметричная модель ролей + повышенный вес меты!):
    #    32% личный опыт + 28% сила в текущей мете + 28% синергия/баланс + 12% соответствие позициям.
    #    Профильные роли (80/100) не накручивают лишние очки, а ужасный офф-рол нещадно режет оценку!
    if terrible_role_count >= 1:
        role_fit_score = max(
            5,
            role_fit_score - (24 * terrible_role_count + 16 * extreme_offrole_count + 6 * core_grief_count),
        )

    base_score = (
        players_score * 0.32
        + meta_score * 0.28
        + synergy_score * 0.28
        + role_fit_score * 0.12
        + enemy_score_adj
    )
    offrole_penalty = terrible_role_count * 18.0 + extreme_offrole_count * 12.0 + core_grief_count * 6.0
    total_score = int(round(base_score - offrole_penalty))

    # Нещадные потолки за пик не на свою позицию или дубликаты
    if terrible_role_count >= 2:
        total_score = min(total_score, 22)
    elif terrible_role_count == 1:
        cap = (30 if core_grief_count >= 1 else 36) if extreme_offrole_count >= 1 else 45
        total_score = min(total_score, cap)
    if len(picked_set) < len(picked_ids):
        total_score = min(total_score, 28)
    total_score = max(5, min(100, total_score))

    # 7.5. Оценка «чистого» драфта БЕЗ учёта личного опыта игроков (перенормированные веса: 41% мета + 41% синергия + 18% роли)
    pure_base = (meta_score * 0.28 + synergy_score * 0.28 + role_fit_score * 0.12) / 0.68 + enemy_score_adj
    pure_score = int(round(pure_base - offrole_penalty))
    if terrible_role_count >= 2:
        pure_score = min(pure_score, 22)
    elif terrible_role_count == 1:
        pure_cap = (30 if core_grief_count >= 1 else 36) if extreme_offrole_count >= 1 else 45
        pure_score = min(pure_score, pure_cap)
    if len(picked_set) < len(picked_ids):
        pure_score = min(pure_score, 28)
    pure_score = max(5, min(100, pure_score))

    if pure_score >= 68 and terrible_role_count == 0:
        pure_label = "Хороший"
        pure_level = "good"
    elif pure_score >= 50:
        pure_label = "Нормальный"
        pure_level = "normal"
    else:
        pure_label = "Плохой"
        pure_level = "bad"
    pure_summary = (
        f"Чистый драфт (без пула): {pure_score}/100 · {pure_label} "
        f"(роли {role_fit_score} · синергия {synergy_score} · мета {meta_score})"
    )

    if total_score >= 68 and terrible_role_count == 0:
        verdict_label = "ХОРОШИЙ ДРАФТ"
        verdict_level = "good"
        summary = (
            f"Сильный командный пик ({total_score}/100): герои стоят на своих ролях ({role_fit_score}/100), "
            f"у игроков наигранный пул ({players_score}/100) и рабочая синергия ({synergy_score}/100)."
        )
    elif total_score >= 50:
        verdict_label = "НОРМАЛЬНЫЙ ДРАФТ"
        verdict_level = "normal"
        extra = " Есть пик не на свою позицию — лучше заменить его." if terrible_role_count else ""
        summary = (
            f"Рабочий, но не идеальный драфт ({total_score}/100): личный пул {players_score}/100, "
            f"роли {role_fit_score}/100, синергия {synergy_score}/100.{extra}"
        )
    else:
        verdict_label = "ПЛОХОЙ ДРАФТ"
        verdict_level = "bad"
        if terrible_role_count:
            summary = (
                f"Слабый драфт ({total_score}/100): выбран герой, категорически не подходящий под свою позицию "
                f"(роли {role_fit_score}/100), плюс риски по личному пулу ({players_score}/100). Обязательно замените проблемные слоты."
            )
        else:
            summary = (
                f"Рискованный пик ({total_score}/100): критически не хватает наигранности на героях "
                f"(личный опыт {players_score}/100 при пороге 35+ / 100+ игр) или сломан баланс ({synergy_score}/100)."
            )

    return DraftEvaluation(
        score=total_score,
        verdict_label=verdict_label,
        verdict_level=verdict_level,
        summary=summary,
        players_score=players_score,
        role_fit_score=role_fit_score,
        synergy_score=synergy_score,
        meta_score=meta_score,
        pros=pros,
        warnings=warnings,
        cons=cons,
        meta_notes=meta_notes,
        our_synergies=our_synergies,
        our_antisynergies=our_antisynergies,
        stage_stats=stage_stats,
        stage_summary=stage_summary,
        roshan_score=roshan_score,
        roshan_label=roshan_label,
        roshan_level=roshan_level,
        roshan_heroes=roshan_heroes,
        pure_draft_score=pure_score,
        pure_draft_label=pure_label,
        pure_draft_level=pure_level,
        pure_draft_summary=pure_summary,
        enemy_comparison=enemy_comparison,
        pick_reports=pick_reports,
        missing_matchup_heroes=missing_mu,
    )


def generate_random_draft(
    db: DatabaseManager,
    slot_account_ids: dict[int, int],
    mode: str = "best_mixed",
    game_mode: str = "ALL_PICK_RANKED",
    previous_hero_ids: dict[int, int] | None = None,
    exclude_hero_ids: set[int] | None = None,
    rng: random.Random | None = None,
) -> dict[int, int]:
    """
    Генерирует случайный драфт из 5 уникальных героев строго по позициям (Pos 1–5):
      - mode="best_mixed": баланс наших лучших героев (35+/100+ игр и хороший WR) + сильной Immortal-меты
      - mode="our_best": приоритет личного пула игроков на своей роли (если у игрока нет стат — фоллбек на мету роли)
      - mode="meta": только сильные метовые герои Immortal (S/A/B) строго на своей позиции
      - mode="meta_near": около-метовые герои (S/A/B/C, топ-26 по роли) — реалистичный драфт врагов в пабе

    Гарантия: ни один герой с долей <10% на позиции (off-role) или из exclude_hero_ids не попадёт в пик.
    """
    rnd = rng or random.Random()
    all_heroes = db.get_heroes()
    if not all_heroes:
        return {}
    all_hero_ids = {h.hero_id for h in all_heroes}

    role_meta = db.get_overview_role_meta(game_mode=game_mode, limit_per_role=200)
    if not any(role_meta.values()) and game_mode != "ALL_PICK_RANKED":
        role_meta = db.get_overview_role_meta(game_mode="ALL_PICK_RANKED", limit_per_role=200)
    hero_pos_entry: dict[tuple[int, str], object] = {}
    hero_total_matches: dict[int, int] = {}
    for pos_id, entries in role_meta.items():
        for e in entries:
            if e.hero_id not in all_hero_ids:
                continue
            hero_pos_entry[(e.hero_id, pos_id)] = e
            hero_total_matches[e.hero_id] = hero_total_matches.get(e.hero_id, 0) + max(0, int(e.match_count or 0))

    has_role_meta = bool(hero_total_matches)

    def _valid_role_share(hid: int, pos_id: str) -> tuple[bool, float]:
        if has_role_meta:
            tot = hero_total_matches.get(hid, 0)
            entry = hero_pos_entry.get((hid, pos_id))
            mc = int(getattr(entry, "match_count", 0) or 0) if entry is not None else 0
            if tot <= 0 or mc <= 0:
                return False, 0.0
            share = (mc / tot) * 100.0
            min_matches = 20 if tot >= 200 else 1
            return (share >= 10.0 and mc >= min_matches), share
        fb = FALLBACK_MAIN_POS.get(hid)
        if fb:
            return (pos_id in fb), (100.0 if pos_id in fb else 0.0)
        return True, 20.0

    def _meta_weight(hid: int, pos_id: str, share: float) -> float:
        entry = hero_pos_entry.get((hid, pos_id))
        if entry is None:
            return 10.0
        tier = str(getattr(entry, "tier", "") or "")
        tier_bonus = {"S": 48.0, "A": 34.0, "B": 19.0, "C": 7.0, "D": 2.0}.get(tier, 4.0)
        rating = float(getattr(entry, "rating", 50) or 50)
        wr = float(getattr(entry, "win_rate", 50.0) or 50.0)
        score = max(1.0, rating * 0.65 + tier_bonus + max(0.0, wr - 47.0) * 3.0)
        if share >= 35.0:
            score *= 1.15
        return score

    def _personal_weight(st: PlayerHeroStat) -> float:
        g = int(st.match_count or 0)
        wr = float(st.win_rate or 0.0)
        if g >= 100:
            base = 96.0
        elif g >= 75:
            base = 78.0
        elif g >= 35:
            base = 58.0
        elif g >= 15:
            base = 24.0
        else:
            base = 8.0

        if wr >= 56.0:
            wr_mult = 1.45
        elif wr >= 52.0:
            wr_mult = 1.22
        elif wr >= 49.0:
            wr_mult = 1.00
        elif wr >= 46.0:
            wr_mult = 0.62
        else:
            wr_mult = 0.28
        return base * wr_mult

    # Предрасчёт кандидатов по слотам 1..5
    slot_candidates: dict[int, list[tuple[int, float]]] = {}
    for slot in range(1, 6):
        pos_id = f"POSITION_{slot}"
        acc_id = int(slot_account_ids.get(slot, 0) or 0)
        p_stats = (
            {st.hero_id: st for st in db.get_player_hero_stats(acc_id, game_mode, limit=250)}
            if acc_id > 0
            else {}
        )

        # 1. Все строго профильные герои для позиции
        valid_heroes: list[tuple[int, float]] = []
        for hid in all_hero_ids:
            ok, sh = _valid_role_share(hid, pos_id)
            if ok:
                valid_heroes.append((hid, sh))

        # 2. Пул меты роли (используется в режиме "meta" и как фоллбек, если у игрока нет игр)
        meta_pool: list[tuple[int, float]] = []
        for hid, sh in valid_heroes:
            entry = hero_pos_entry.get((hid, pos_id))
            tier = str(getattr(entry, "tier", "") or "") if entry is not None else ""
            if has_role_meta and sh < 14.0 and tier not in ("S", "A"):
                continue
            mw = _meta_weight(hid, pos_id, sh)
            meta_pool.append((hid, mw))
        if len(meta_pool) < 5:
            meta_pool = [(hid, _meta_weight(hid, pos_id, sh)) for hid, sh in valid_heroes]
        meta_pool.sort(key=lambda x: x[1], reverse=True)
        top_meta = [(hid, max(1.0, (w / 22.0) ** 2.1)) for hid, w in meta_pool[:18]]

        if mode == "meta":
            slot_candidates[slot] = top_meta
            continue

        if mode == "meta_near":
            # Около-метовые герои для вражеского драфта: широкий реалистичный пул S/A/B/C (топ-26 на позиции)
            near_pool = [(hid, max(1.0, (w / 22.0) ** 1.45)) for hid, w in meta_pool[:26]]
            slot_candidates[slot] = near_pool or top_meta
            continue

        # 3. Личный пул игрока строго на этой позиции
        personal_scored: list[tuple[int, float, int]] = []
        for hid, sh in valid_heroes:
            st = p_stats.get(hid)
            if st is None or st.match_count < 10:
                continue
            pw = _personal_weight(st)
            if mode == "best_mixed":
                mw = _meta_weight(hid, pos_id, sh)
                # Герои, которые одновременно и в личном пуле (50+), и в сильной мете — в приоритете
                entry = hero_pos_entry.get((hid, pos_id))
                tier = str(getattr(entry, "tier", "") or "") if entry is not None else ""
                synergy_bonus = 1.25 if (st.match_count >= 50 and tier in ("S", "A", "B")) else 1.0
                comb = (pw * 0.65 + mw * 0.45) * synergy_bonus
                personal_scored.append((hid, comb, st.match_count))
            else:
                personal_scored.append((hid, pw, st.match_count))

        # Если у игрока есть хотя бы 3 героя с >=20 игр на роли, не разбавляем мелочью
        strong_personal = [x for x in personal_scored if x[2] >= 20]
        if len(strong_personal) >= 3:
            personal_scored = strong_personal

        if mode == "our_best":
            if personal_scored:
                personal_scored.sort(key=lambda x: x[1], reverse=True)
                slot_candidates[slot] = [
                    (hid, max(1.0, (sc / 18.0) ** 1.85)) for hid, sc, _g in personal_scored[:14]
                ]
            else:
                # Фоллбек на мету, если у игрока 0 сохранённых игр на этой роли
                slot_candidates[slot] = top_meta
        else:
            # best_mixed: соединяем личный топ игрока + топ меты роли
            if personal_scored:
                combined_map: dict[int, float] = {}
                personal_scored.sort(key=lambda x: x[1], reverse=True)
                for hid, sc, _g in personal_scored[:12]:
                    combined_map[hid] = max(1.0, (sc / 18.0) ** 1.8)
                # Подмешиваем топ-6 S/A меты с умеренным весом, чтобы драфт оставался свежим и метовым
                for hid, mw_pow in top_meta[:6]:
                    combined_map[hid] = max(combined_map.get(hid, 0.0), mw_pow * 0.55)
                merged = sorted(combined_map.items(), key=lambda x: x[1], reverse=True)[:16]
                slot_candidates[slot] = merged
            else:
                slot_candidates[slot] = top_meta

    # Выбираем 5 уникальных героев, начиная со слотов с наименьшим числом кандидатов
    picked: dict[int, int] = {}
    used: set[int] = set(exclude_hero_ids or ())
    prev = previous_hero_ids or {}
    slot_order = sorted(range(1, 6), key=lambda s: len(slot_candidates.get(s, [])))

    for slot in slot_order:
        cands = [(hid, w) for hid, w in slot_candidates.get(slot, []) if hid not in used]
        if not cands:
            # Резерв: любой свободный строго профильный герой этой роли
            pos_id = f"POSITION_{slot}"
            cands = [
                (hid, 1.0)
                for hid in all_hero_ids
                if hid not in used and _valid_role_share(hid, pos_id)[0]
            ]
        if not cands:
            cands = [(hid, 1.0) for hid in all_hero_ids if hid not in used]
        if not cands:
            continue

        prev_hid = prev.get(slot, 0)
        adj_weights: list[float] = []
        hids: list[int] = []
        for hid, w in cands:
            hids.append(hid)
            if hid == prev_hid and len(cands) > 1:
                adj_weights.append(max(0.05, w * 0.12))
            else:
                adj_weights.append(max(0.1, w))

        chosen = rnd.choices(hids, weights=adj_weights, k=1)[0]
        picked[slot] = chosen
        used.add(chosen)

    return picked
