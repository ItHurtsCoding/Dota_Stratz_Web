from __future__ import annotations

"""
Data Science модуль оценки героев игрока в контексте команды (вкладка «Команда»):
  - Empirical Bayes сглаживание личного WR (защищает от шума «100% на 2 играх»)
  - Реальная статистика связок из истории матчей команды в локальной БД (500+ игр)
  - Синергии STRATZ (with) с текущими выбранными пиками тиммейтов (без антисинергии)
  - Понятный User-Friendly вердикт («Отлично команде», «Хороший выбор», «Комфорт», «Ситуативно», «Риск»)
"""

from collections import defaultdict
from dataclasses import dataclass, field

from src.database.db import DatabaseManager
from src.models.domain import PlayerHeroStat, PlayerModeSummary


POS_SHORT_NAMES: dict[str, str] = {
    "POSITION_1": "Carry",
    "POSITION_2": "Mid",
    "POSITION_3": "Offlane",
    "POSITION_4": "Soft Support",
    "POSITION_5": "Hard Support",
}


@dataclass
class TeamHeroFitInsight:
    hero_id: int
    hero_name: str
    hero_internal_name: str
    match_count: int
    raw_wr: float
    bayes_wr: float                 # Empirical Bayes сглаженный личный WR
    meta_wr: float | None           # WR в мете строго на позиции выбранного игрока (или None для офф-рола)
    experience_label: str           # "Мейн" | "Уверенно" | "Освоен" | "Мало игр"
    team_games: int                 # Сколько раз игрок брал героя в командных матчах из БД
    team_wr: float | None           # Реальный WR команды с этим героем
    synergy_short: str              # Короткая понятная подпись для колонки таблицы
    synergy_score: float            # Вклад связок (-10..+20)
    ds_score: int                   # Итоговый командный индекс (0..100)
    verdict_label: str              # "Отлично команде" | "Хороший выбор" | "Надёжный пик" | "Ситуативно" | "Риск / Слабо"
    verdict_color: str              # Hex цвет бейджа
    meta_label: str                 # "Силён в мете" | "В мете" | "Ниже меты" | "Не в мете роли"
    meta_tier: str = ""             # Тир на позиции игрока: S / A / B / C / D
    role_fit: bool = True           # True, если герой реально играется на позиции игрока (>=10% игр)
    role_share_pct: float | None = None
    main_role_name: str = ""
    position_id: str = "ALL"
    highlights: list[str] = field(default_factory=list)   # 2–3 понятных вывода для карточки
    best_duos: list[str] = field(default_factory=list)    # Лучшие реальные/STRATZ связки с командой


def _experience_tier(matches: int) -> tuple[str, float]:
    if matches >= 80:
        return "Мейн", 1.0
    if matches >= 30:
        return "Уверенно", 0.78
    if matches >= 12:
        return "Освоен", 0.52
    return "Мало игр", 0.22


def _meta_status(
    meta_wr: float | None,
    role_fit: bool = True,
    target_role: str = "",
    main_role: str = "",
) -> tuple[str, float]:
    role_tag = f" {target_role}" if target_role else ""
    if not role_fit:
        main_part = f" (мейн: {main_role})" if main_role else ""
        return f"Не в мете{role_tag}{main_part}", -8.0
    if meta_wr is None:
        return "Нет данных меты", 0.0
    if meta_wr >= 52.5:
        return f"Силён в мете{role_tag} ({meta_wr:.1f}%)", 7.0
    if meta_wr >= 49.5:
        return f"В мете{role_tag} ({meta_wr:.1f}%)", 2.0
    if meta_wr >= 47.0:
        return f"Середина меты{role_tag} ({meta_wr:.1f}%)", -2.5
    return f"Ниже меты{role_tag} ({meta_wr:.1f}%)", -7.0


def evaluate_player_pool_for_team(
    db: DatabaseManager,
    player: PlayerModeSummary,
    pool: list[PlayerHeroStat],
    teammate_picks: list[tuple[str, int, str]],  # [(teammate_name, hero_id, hero_name), ...]
    game_mode: str = "ALL_PICK_RANKED",
) -> dict[int, TeamHeroFitInsight]:
    """
    Оценивает каждый герой из пула игрока в контексте вашей команды:
      1) Реальные командные матчи из локальной БД (как выигрывает команда с этим героем и с кем из тиммейтов).
      2) Синергии STRATZ с текущими выбранными героями тиммейтов на вкладке «Команда».
      3) Empirical Bayes надёжность личного винрейта + актуальность в мете.
    Возвращает словарь {hero_id: TeamHeroFitInsight}.
    """
    if not pool:
        return {}

    heroes_by_id = {h.hero_id: h.label for h in db.get_heroes()}
    members_by_sid = {m.steam_account_id: m.custom_name for m in db.get_team_members()}

    # 1. Реальная история командных матчей в выбранном режиме (по умолчанию Ranked All Pick)
    eff_mode = game_mode or "ALL_PICK_RANKED"
    team_matches = db.get_team_matches(party_only=True, game_mode=eff_mode, limit=1000)
    if len(team_matches) < 5 and eff_mode != "ALL":
        team_matches = db.get_team_matches(party_only=True, game_mode="ALL", limit=1000)
    hero_team_rec: dict[int, list[int]] = defaultdict(lambda: [0, 0])  # hid -> [wins, games]
    # (our_hid, ally_sid, ally_hid) -> [wins, games]
    hero_duo_rec: dict[tuple[int, int, int], list[int]] = defaultdict(lambda: [0, 0])
    # (our_hid, ally_sid) -> [wins, games]
    hero_mate_rec: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])

    sid = player.steam_account_id
    for m in team_matches:
        our_row = next((p for p in m.players if p.steam_account_id == sid), None)
        if our_row is None or our_row.hero_id <= 0:
            continue
        ohid = our_row.hero_id
        won = 1 if m.is_victory else 0
        hero_team_rec[ohid][0] += won
        hero_team_rec[ohid][1] += 1
        for ally in m.players:
            if ally.steam_account_id == sid or ally.hero_id <= 0:
                continue
            hero_duo_rec[(ohid, ally.steam_account_id, ally.hero_id)][0] += won
            hero_duo_rec[(ohid, ally.steam_account_id, ally.hero_id)][1] += 1
            hero_mate_rec[(ohid, ally.steam_account_id)][0] += won
            hero_mate_rec[(ohid, ally.steam_account_id)][1] += 1

    # Группируем лучшие дуо-связки по hero_id для быстрого доступа
    duos_by_hero: dict[int, list[tuple[float, int, int, str, str]]] = defaultdict(list)
    for (ohid, asid, ahid), (w, g) in hero_duo_rec.items():
        if g < 2:
            continue
        eb = (w + 2.5) / (g + 5.0) * 100.0
        mate_nm = members_by_sid.get(asid, f"ID {asid}")
        ally_hname = heroes_by_id.get(ahid, f"#{ahid}")
        duos_by_hero[ohid].append((eb, w, g, mate_nm, ally_hname))
    for lst in duos_by_hero.values():
        lst.sort(key=lambda x: (x[0], x[2]), reverse=True)

    mates_by_hero: dict[int, list[tuple[float, int, int, str]]] = defaultdict(list)
    for (ohid, asid), (w, g) in hero_mate_rec.items():
        if g < 4:
            continue
        eb = (w + 3.0) / (g + 6.0) * 100.0
        mate_nm = members_by_sid.get(asid, f"ID {asid}")
        mates_by_hero[ohid].append((eb, w, g, mate_nm))
    for lst in mates_by_hero.values():
        lst.sort(key=lambda x: (x[0], x[2]), reverse=True)

    # 2. STRATZ синергии (with) с текущими выбранными героями тиммейтов
    picked_ally_ids = [hid for _nm, hid, _hnm in teammate_picks if hid > 0]
    matchup_cache = db.get_hero_matchups(picked_ally_ids, bracket_basic="DIVINE_IMMORTAL") if picked_ally_ids else {}
    # Строим быструю карту: ally_hid -> {candidate_hid: synergy_pct}
    stratz_with_by_ally: dict[int, dict[int, float]] = {}
    for ally_hid, payload in matchup_cache.items():
        with_list = payload.get("with") if isinstance(payload, dict) else (payload[0] if payload else [])
        stratz_with_by_ally[ally_hid] = {
            int(x["hero_id"]): float(x.get("synergy") or 0.0)
            for x in (with_list or [])
            if isinstance(x, dict) and int(x.get("hero_id") or 0) > 0
        }

    # 2.5. Позиционная мета строго под роль игрока (POS 1–5) из overview_role_meta
    target_pos_id = f"POSITION_{player.slot}" if 1 <= int(player.slot or 0) <= 5 else "ALL"
    target_role_name = POS_SHORT_NAMES.get(target_pos_id, "")
    role_meta = db.get_overview_role_meta(game_mode=game_mode, limit_per_role=200)
    if not any(role_meta.values()) and game_mode != "ALL_PICK_RANKED":
        role_meta = db.get_overview_role_meta(game_mode="ALL_PICK_RANKED", limit_per_role=200)

    role_meta_lookup: dict[tuple[int, str], object] = {}
    hero_pos_counts: dict[int, dict[str, int]] = {}
    for pos_id, entries in role_meta.items():
        for e in entries:
            role_meta_lookup[(e.hero_id, pos_id)] = e
            hero_pos_counts.setdefault(e.hero_id, {})[pos_id] = int(e.match_count or 0)

    # Базовый приор игрока (Empirical Bayes shrinkage)
    prior_wr = player.win_rate if player.match_count >= 20 else 50.0
    prior_m = 18.0

    results: dict[int, TeamHeroFitInsight] = {}
    for hs in pool:
        hid = hs.hero_id
        exp_lbl, exp_conf = _experience_tier(hs.match_count)
        bayes_wr = ((hs.win_count + prior_m * (prior_wr / 100.0)) / (hs.match_count + prior_m)) * 100.0

        # Вычисляем позиционный WR и долю игр героя на позиции выбранного игрока
        role_fit = True
        eff_meta_wr: float | None = hs.meta_win_rate
        eff_meta_tier = ""
        role_share_pct: float | None = None
        main_role_name = target_role_name

        if target_pos_id != "ALL":
            pos_dist = hero_pos_counts.get(hid) or {}
            tot_g = sum(pos_dist.values())
            if tot_g >= 50:
                pos_entry = role_meta_lookup.get((hid, target_pos_id))
                pos_mc = int(getattr(pos_entry, "match_count", 0) or 0) if pos_entry is not None else 0
                role_share_pct = round((pos_mc / tot_g) * 100.0, 1)
                best_pos_id = max(pos_dist.items(), key=lambda kv: kv[1])[0]
                main_role_name = POS_SHORT_NAMES.get(best_pos_id, best_pos_id)
                min_mc = 20 if tot_g >= 200 else 1
                if pos_entry is not None and role_share_pct >= 10.0 and pos_mc >= min_mc:
                    role_fit = True
                    eff_meta_wr = round(float(getattr(pos_entry, "win_rate", 50.0)), 1)
                    eff_meta_tier = str(getattr(pos_entry, "tier", "") or "")
                else:
                    role_fit = False
                    eff_meta_wr = None
                    eff_meta_tier = ""

        tw, tg = hero_team_rec.get(hid, [0, 0])
        team_wr = round((tw / tg) * 100.0, 1) if tg > 0 else None

        # Проверяем синергии STRATZ с текущими выбранными пиками тиммейтов (только положительные!)
        pos_stratz_pairs: list[tuple[float, str, str]] = []
        for mate_nm, ally_hid, ally_hname in teammate_picks:
            if ally_hid <= 0 or ally_hid == hid:
                continue
            syn = stratz_with_by_ally.get(ally_hid, {}).get(hid)
            if syn is not None and syn >= 1.5:
                pos_stratz_pairs.append((syn, mate_nm, ally_hname))
        pos_stratz_pairs.sort(key=lambda x: x[0], reverse=True)

        # Проверяем реальные командные дуо именно с текущими пиками тиммейтов
        live_duo_hits: list[tuple[float, int, int, str, str]] = []
        for eb, w, g, mate_nm, ally_hname in duos_by_hero.get(hid, []):
            if any(ahnm == ally_hname for _m, _aid, ahnm in teammate_picks):
                live_duo_hits.append((eb, w, g, mate_nm, ally_hname))

        # Расчёт вклада командных связок
        syn_bonus = 0.0
        best_duos: list[str] = []
        short_parts: list[str] = []

        if pos_stratz_pairs:
            top_syn, top_mate, top_ah = pos_stratz_pairs[0]
            strong_pairs = [p for p in pos_stratz_pairs if p[0] > 3.5]
            syn_bonus += min(14.0, sum(min(5.5, p[0] * 1.1) for p in pos_stratz_pairs[:3]))
            if strong_pairs:
                short_parts.append(f"Топ связка с {top_ah} (+{top_syn:.1f}%)")
            else:
                short_parts.append(f"Сыгран с {top_ah} (+{top_syn:.1f}%)")
            for s_val, m_nm, a_h in pos_stratz_pairs[:2]:
                tag = "сильная связка" if s_val > 3.5 else "хорошая синергия"
                best_duos.append(f"С {m_nm} на {a_h}: +{s_val:.1f}% по STRATZ ({tag})")

        if live_duo_hits:
            eb, w, g, m_nm, a_h = live_duo_hits[0]
            raw_d = round(w / g * 100.0)
            if raw_d >= 55:
                syn_bonus += min(8.0, (eb - 50.0) * 0.45)
                best_duos.append(f"Ваша история с {m_nm} ({a_h}): {raw_d}% побед ({w}В–{g - w}П)")
                if not short_parts:
                    short_parts.append(f"С {a_h}: {raw_d}% ({g} игр)")

        # Реальная эффективность в командных матчах (из 510 игр)
        if tg >= 4 and team_wr is not None:
            team_eb = ((tw + 5.0 * 0.5) / (tg + 5.0)) * 100.0
            syn_bonus += max(-9.0, min(11.0, (team_eb - 50.0) * 0.75))
            if not short_parts:
                if team_wr >= 58.0:
                    short_parts.append(f"В стаке {team_wr:.0f}% ({tg} игр)")
                elif team_wr <= 42.0:
                    short_parts.append(f"В стаке тяжело ({team_wr:.0f}%)")
                else:
                    short_parts.append(f"В стаке {team_wr:.0f}% ({tg} игр)")

        # Лучшая историческая связка вообще (даже если тиммейты ещё не выбрали героев)
        if not best_duos:
            hist_duos = [d for d in duos_by_hero.get(hid, []) if d[2] >= 3 and (d[1] / d[2]) >= 0.58]
            if hist_duos:
                eb, w, g, m_nm, a_h = hist_duos[0]
                wr_d = round(w / g * 100.0)
                best_duos.append(f"Лучшая связка из ваших игр: {m_nm} на {a_h} — {wr_d}% WR ({g} игр)")
                if not short_parts:
                    short_parts.append(f"Любит {a_h} ({wr_d}%)")
            else:
                hist_mates = [x for x in mates_by_hero.get(hid, []) if (x[1] / x[2]) >= 0.58]
                if hist_mates:
                    eb, w, g, m_nm = hist_mates[0]
                    wr_m = round(w / g * 100.0)
                    best_duos.append(f"Высокий WR в стаке с {m_nm}: {wr_m}% ({g} игр)")
                    if not short_parts:
                        short_parts.append(f"Сильно с {m_nm} ({wr_m}%)")

        if not short_parts:
            if teammate_picks:
                short_parts.append("Ровно к текущему пику")
            else:
                short_parts.append("Опора на личный пул")

        meta_lbl, meta_bonus = _meta_status(
            eff_meta_wr,
            role_fit=role_fit,
            target_role=target_role_name,
            main_role=main_role_name,
        )

        # Итоговый командный индекс (0..100):
        # 54 база + личный Bayes WR + уверенность опыта + командные связки + позиционная мета
        personal_term = (bayes_wr - 50.0) * 2.65
        exp_term = (exp_conf - 0.5) * 14.0
        imp_term = max(-4.0, min(5.0, hs.imp * 0.25))
        offrole_term = 0.0 if role_fit else -6.0
        raw_score = 54.0 + personal_term + exp_term + syn_bonus + meta_bonus + imp_term + offrole_term
        ds_score = max(15, min(99, int(round(raw_score))))

        if ds_score >= 76:
            verdict_label, verdict_color = "Отлично команде", "#56e37a"
        elif ds_score >= 64:
            verdict_label, verdict_color = "Хороший выбор", "#38bdf8"
        elif ds_score >= 52:
            verdict_label, verdict_color = "Надёжный пик", "#f0b429"
        elif ds_score >= 42:
            verdict_label, verdict_color = "Ситуативно", "#94a3b8"
        else:
            verdict_label, verdict_color = "Риск / Слабо", "#ff7b7b"

        # Формируем 3 коротких человекочитаемых инсайта для верхней карточки
        highlights: list[str] = []
        highlights.append(
            f"Пул игрока: {exp_lbl.lower()} ({hs.match_count} игр, надёжный Bayes WR ≈ {bayes_wr:.1f}%)."
        )
        if not role_fit and target_role_name:
            sh_part = f" (доля {role_share_pct:.1f}%)" if role_share_pct is not None else ""
            highlights.append(
                f"Непрофильный герой для {target_role_name}{sh_part} — основная роль: {main_role_name}."
            )
        if tg >= 3 and team_wr is not None:
            highlights.append(
                f"В матчах вашей команды: {team_wr:.0f}% побед ({tw}В–{tg - tw}П из {tg} игр)."
            )
        if best_duos:
            highlights.append(best_duos[0] + ".")
        else:
            highlights.append(f"Мета позиции: {meta_lbl}.")

        results[hid] = TeamHeroFitInsight(
            hero_id=hid,
            hero_name=hs.hero_name,
            hero_internal_name=hs.hero_internal_name,
            match_count=hs.match_count,
            raw_wr=hs.win_rate,
            bayes_wr=round(bayes_wr, 1),
            meta_wr=eff_meta_wr,
            experience_label=exp_lbl,
            team_games=tg,
            team_wr=team_wr,
            synergy_short=short_parts[0],
            synergy_score=round(syn_bonus, 1),
            ds_score=ds_score,
            verdict_label=verdict_label,
            verdict_color=verdict_color,
            meta_label=meta_lbl,
            meta_tier=eff_meta_tier,
            role_fit=role_fit,
            role_share_pct=role_share_pct,
            main_role_name=main_role_name,
            position_id=target_pos_id,
            highlights=highlights[:3],
            best_duos=best_duos[:3],
        )

    return results
