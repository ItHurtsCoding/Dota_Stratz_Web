from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import requests

from src.config import (
    BRACKET_OPTIONS,
    BRACKET_TO_BASIC_BRACKET,
    GAME_MODES_BY_CODE,
    POSITION_OPTIONS,
    STRATZ_GRAPHQL_URL,
    STRATZ_USER_AGENT,
)

VALID_BRACKETS = {code for code, _ in BRACKET_OPTIONS if code != "ALL"}
VALID_POSITIONS = {code for code, _ in POSITION_OPTIONS if code != "ALL"}


class StratzError(RuntimeError):
    """Базовая ошибка клиента STRATZ."""


class StratzAuthError(StratzError):
    """Отсутствует или невалиден STRATZ API токен."""


class StratzRateLimitError(StratzError):
    """Превышен лимит запросов STRATZ (HTTP 429)."""


class StratzQueryError(StratzError):
    """Ошибка GraphQL запроса или схемы."""


@dataclass
class StratzCallResult:
    data: dict[str, Any]
    status_code: int
    duration_ms: int
    rate_limit_headers: dict[str, str]


class StratzClient:
    """
    Клиент STRATZ GraphQL API.
    - Обязательно передает User-Agent: STRATZ_API и Authorization: Bearer <token>.
    - Использует batch-запросы (например, players(steamAccountIds: [...])) для экономии лимитов.
    """

    def __init__(self, token: str, timeout: float = 20.0) -> None:
        self.token = token.strip()
        self.timeout = timeout
        self.session = requests.Session()

    def _ensure_token(self) -> None:
        if not self.token:
            raise StratzAuthError(
                "STRATZ_API_TOKEN не задан. Вставьте ключ в .env или на вкладке «Основная информация»."
            )

    def execute_query(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> StratzCallResult:
        self._ensure_token()
        headers = {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": STRATZ_USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload: dict[str, Any] = {"query": query}
        if variables:
            payload["variables"] = variables

        t0 = time.perf_counter()
        resp = self.session.post(
            STRATZ_GRAPHQL_URL,
            json=payload,
            headers=headers,
            timeout=self.timeout,
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)

        rl_headers = {
            k: v
            for k, v in resp.headers.items()
            if "ratelimit" in k.lower() or "retry-after" in k.lower()
        }

        if resp.status_code in (401, 403):
            raise StratzAuthError(
                f"STRATZ отклонил авторизацию (HTTP {resp.status_code}). Проверьте STRATZ_API_TOKEN."
            )
        if resp.status_code == 429:
            raise StratzRateLimitError(
                f"Превышен лимит запросов STRATZ (HTTP 429). Заголовки: {rl_headers}"
            )
        if resp.status_code >= 400:
            raise StratzQueryError(
                f"STRATZ HTTP {resp.status_code}: {resp.text[:300]}"
            )

        body = resp.json()
        if "errors" in body and body["errors"]:
            msgs = "; ".join(str(e.get("message", e)) for e in body["errors"])
            raise StratzQueryError(f"STRATZ GraphQL error: {msgs}")

        return StratzCallResult(
            data=body.get("data") or {},
            status_code=resp.status_code,
            duration_ms=duration_ms,
            rate_limit_headers=rl_headers,
        )

    def fetch_meta_win_day(
        self,
        game_mode: str = "ALL_PICK_RANKED",
        bracket_id: str = "ALL",
        position_id: str = "ALL",
        take_days: int = 14,
    ) -> StratzCallResult:
        """
        1 запрос -> дневная статистика всех героев за последние N дней.
        Использует проверенные enum-значения (без жесткой привязки к имени GraphQL input-типа).
        """
        if game_mode not in GAME_MODES_BY_CODE:
            raise ValueError(f"Неизвестный режим игры: {game_mode}")

        args: list[str] = [
            f"take: {int(take_days)}",
            f"gameModeIds: [{game_mode}]",
        ]
        if bracket_id != "ALL":
            if bracket_id not in VALID_BRACKETS:
                raise ValueError(f"Неизвестный ранг: {bracket_id}")
            args.append(f"bracketIds: [{bracket_id}]")

        if position_id != "ALL":
            if position_id not in VALID_POSITIONS:
                raise ValueError(f"Неизвестная позиция: {position_id}")
            args.append(f"positionIds: [{position_id}]")

        args_str = ", ".join(args)
        query = f"""
        query MetaWinDay {{
          heroStats {{
            winDay({args_str}) {{
              heroId
              day
              matchCount
              winCount
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_team_players(
        self,
        steam_account_ids: list[int],
        game_mode: str = "ALL_PICK_RANKED",
        hero_take: int = 200,
    ) -> StratzCallResult:
        """
        1 batch-запрос -> статистика сразу по ВСЕЙ команде в выбранном режиме игры.
        Экономит до Nx запросов по сравнению с опросом каждого игрока отдельно.
        """
        if not steam_account_ids:
            return StratzCallResult(data={"players": []}, status_code=200, duration_ms=0, rate_limit_headers={})

        if game_mode not in GAME_MODES_BY_CODE:
            raise ValueError(f"Неизвестный режим игры: {game_mode}")

        mode_num = GAME_MODES_BY_CODE[game_mode].dota_mode_id
        ids_literal = ", ".join(str(int(sid)) for sid in steam_account_ids)

        query = f"""
        query TeamPlayersModeStats {{
          players(steamAccountIds: [{ids_literal}]) {{
            steamAccountId
            steamAccount {{
              id
              name
              avatar
              seasonRank
              isAnonymous
            }}
            matchCount
            winCount
            heroesPerformance(request: {{ gameModeIds: [{mode_num}], take: 10000 }}, take: {int(hero_take)}) {{
              heroId
              matchCount
              winCount
              imp
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_team_matches(
        self,
        steam_account_ids: list[int],
        take_per_player: int = 100,
        game_mode: str | None = None,
        skip: int = 0,
        is_party: bool | None = None,
    ) -> StratzCallResult:
        """
        1 batch-запрос -> страница проанализированных матчей сразу по ВСЕЙ команде.
        Поддерживает пагинацию (take до 100, skip) и серверный фильтр isParty: true.
        """
        if not steam_account_ids:
            return StratzCallResult(data={"players": []}, status_code=200, duration_ms=0, rate_limit_headers={})

        safe_take = max(1, min(100, int(take_per_player)))
        req_parts = [f"take: {safe_take}"]
        if int(skip) > 0:
            req_parts.append(f"skip: {int(skip)}")
        if is_party is not None:
            req_parts.append(f"isParty: {'true' if is_party else 'false'}")
        if game_mode and game_mode in GAME_MODES_BY_CODE:
            mode_num = GAME_MODES_BY_CODE[game_mode].dota_mode_id
            req_parts.append(f"gameModeIds: [{mode_num}]")
        req_str = ", ".join(req_parts)
        ids_literal = ", ".join(str(int(sid)) for sid in steam_account_ids)

        query = f"""
        query TeamAnalyzedMatches {{
          players(steamAccountIds: [{ids_literal}]) {{
            steamAccountId
            matches(request: {{ {req_str} }}) {{
              id
              startDateTime
              durationSeconds
              didRadiantWin
              gameMode
              actualRank
              parsedDateTime
              topLaneOutcome
              midLaneOutcome
              bottomLaneOutcome
              firstBloodTime
              winRates
              radiantNetworthLeads
              radiantExperienceLeads
              radiantKills
              direKills
              towerDeaths {{
                time
                npcId
                isRadiant
                attacker
              }}
              players {{
                steamAccountId
                steamAccount {{
                  name
                  seasonRank
                }}
                isRadiant
                isVictory
                heroId
                position
                lane
                imp
                award
                kills
                deaths
                assists
                numLastHits
                numDenies
                networth
                goldPerMinute
                experiencePerMinute
                heroDamage
                towerDamage
                item0Id
                item1Id
                item2Id
                item3Id
                item4Id
                item5Id
              }}
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_hero_item_builds(
        self,
        hero_id: int,
        bracket_id: str = "ALL",
        position_id: str = "ALL",
    ) -> StratzCallResult:
        """
        1 запрос -> статистика покупок предметов для конкретного героя (heroStats.itemFullPurchase).
        """
        args: list[str] = [f"heroId: {int(hero_id)}"]
        if bracket_id != "ALL":
            if bracket_id not in VALID_BRACKETS:
                raise ValueError(f"Неизвестный ранг: {bracket_id}")
            basic_bracket = BRACKET_TO_BASIC_BRACKET[bracket_id]
            args.append(f"bracketBasicIds: [{basic_bracket}]")
        if position_id != "ALL":
            if position_id not in VALID_POSITIONS:
                raise ValueError(f"Неизвестная позиция: {position_id}")
            args.append(f"positionIds: [{position_id}]")

        args_str = ", ".join(args)
        query = f"""
        query HeroItemBuilds {{
          heroStats {{
            itemFullPurchase({args_str}) {{
              itemId
              matchCount
              winCount
              time
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_hero_pro_build(
        self,
        hero_id: int,
        bracket_basic: str = "IMMORTAL",
        position_id: str = "POSITION_2",
    ) -> StratzCallResult:
        """
        1 ОДИН комбинированный GraphQL запрос -> полный билд героя под ВЫБРАННЫЙ брекет:
        винрейт/матчи (строго в выбранном ранге!) + стартовые предметы + сапоги + кор-предметы
        с минутами + раскачка + таланты + матчапы + примеры хайскилл-игроков.
        Поддерживает: IMMORTAL, DIVINE, ANCIENT, LEGEND, ARCHON, CRUSADER, GUARDIAN, HERALD,
        OTHER (Herald..Ancient), DIVINE_IMMORTAL, LEGEND_ANCIENT, CRUSADER_ARCHON, HERALD_GUARDIAN, ALL.
        """
        raw_b = (bracket_basic or "IMMORTAL").strip().upper()

        # 1) Маппинг в точные bracketIds для winWeek (чтобы Divine показывал именно Divine WR, а не 7k+!)
        win_ranks_map = {
            "IMMORTAL": "IMMORTAL",
            "DIVINE": "DIVINE",
            "ANCIENT": "ANCIENT",
            "LEGEND": "LEGEND",
            "ARCHON": "ARCHON",
            "CRUSADER": "CRUSADER",
            "GUARDIAN": "GUARDIAN",
            "HERALD": "HERALD",
            "OTHER": "HERALD, GUARDIAN, CRUSADER, ARCHON, LEGEND, ANCIENT",
            "DIVINE_IMMORTAL": "DIVINE, IMMORTAL",
            "LEGEND_ANCIENT": "LEGEND, ANCIENT",
            "CRUSADER_ARCHON": "CRUSADER, ARCHON",
            "HERALD_GUARDIAN": "HERALD, GUARDIAN",
            "ALL": "",
        }
        win_ranks = win_ranks_map.get(raw_b, "IMMORTAL")
        win_bracket_arg = f", bracketIds: [{win_ranks}]" if win_ranks else ""

        # 2) Маппинг в RankBracketBasicEnum для itemFullPurchase / ability / talent / matchUp
        to_basic_map = {
            "IMMORTAL": "DIVINE_IMMORTAL",
            "DIVINE": "DIVINE_IMMORTAL",
            "DIVINE_IMMORTAL": "DIVINE_IMMORTAL",
            "ANCIENT": "LEGEND_ANCIENT",
            "LEGEND": "LEGEND_ANCIENT",
            "LEGEND_ANCIENT": "LEGEND_ANCIENT",
            "OTHER": "LEGEND_ANCIENT",
            "ARCHON": "CRUSADER_ARCHON",
            "CRUSADER": "CRUSADER_ARCHON",
            "CRUSADER_ARCHON": "CRUSADER_ARCHON",
            "GUARDIAN": "HERALD_GUARDIAN",
            "HERALD": "HERALD_GUARDIAN",
            "HERALD_GUARDIAN": "HERALD_GUARDIAN",
            "ALL": "ALL",
        }
        b_basic = to_basic_map.get(raw_b, "DIVINE_IMMORTAL")
        basic_arg = "" if b_basic == "ALL" else f"bracketBasicIds: [{b_basic}], "

        pos_arg = ""
        win_pos_arg = ""
        if position_id != "ALL":
            if position_id not in VALID_POSITIONS:
                raise ValueError(f"Неизвестная позиция: {position_id}")
            pos_arg = f"positionIds: [{position_id}]"
            win_pos_arg = f", positionIds: [{position_id}]"

        common_args = f"heroId: {int(hero_id)}, {basic_arg}{pos_arg}".rstrip(", ")

        query = f"""
        query HeroProBuild {{
          heroStats {{
            winWeek(heroIds: [{int(hero_id)}], take: 2{win_bracket_arg}{win_pos_arg}) {{
              heroId
              week
              matchCount
              winCount
            }}
            itemStartingPurchase({common_args}) {{
              itemId
              instance
              wasGiven
              matchCount
              winCount
            }}
            itemBootPurchase({common_args}) {{
              itemId
              matchCount
              winCount
              time
            }}
            itemFullPurchase({common_args}) {{
              itemId
              matchCount
              winCount
              time
            }}
            abilityMinLevel({common_args}) {{
              abilityId
              level
              matchCount
              winCount
            }}
            abilityMaxLevel({common_args}) {{
              abilityId
              level
              matchCount
              winCount
            }}
            talent({common_args}) {{
              abilityId
              matchCount
              winCount
            }}
            matchUp(heroId: {int(hero_id)}, {basic_arg}take: 25) {{
              with {{
                heroId2
                synergy
                matchCount
              }}
              vs {{
                heroId2
                synergy
                matchCount
              }}
            }}
            guide(heroId: {int(hero_id)}, take: 10) {{
              guides {{
                matchId
                match {{
                  durationSeconds
                  actualRank
                  startDateTime
                  players {{
                    heroId
                    position
                    isVictory
                    kills
                    deaths
                    assists
                    numLastHits
                    goldPerMinute
                    experiencePerMinute
                    networth
                    heroDamage
                    imp
                    item0Id
                    item1Id
                    item2Id
                    item3Id
                    item4Id
                    item5Id
                    steamAccount {{
                      name
                      seasonRank
                      proSteamAccount {{
                        name
                        team {{
                          name
                          tag
                        }}
                      }}
                    }}
                  }}
                }}
              }}
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_overview_role_meta_7k(
        self,
        game_mode: str = "ALL_PICK_RANKED",
        rank_tier: str = "IMMORTAL",
    ) -> StratzCallResult:
        """
        1 ОДИН комбинированный GraphQL-запрос -> мета сразу по ВСЕМ 5 позициям (Pos 1–5)
        для выбранного ранга:
          - IMMORTAL: [IMMORTAL] (7k+)
          - DIVINE:   [DIVINE]
          - OTHER:    [HERALD, GUARDIAN, CRUSADER, ARCHON, LEGEND, ANCIENT] (все остальные ранги)
        """
        if game_mode not in GAME_MODES_BY_CODE:
            raise ValueError(f"Неизвестный режим игры: {game_mode}")

        tier_key = (rank_tier or "IMMORTAL").strip().upper()
        bracket_expr = {
            "IMMORTAL": "IMMORTAL",
            "DIVINE": "DIVINE",
            "OTHER": "HERALD, GUARDIAN, CRUSADER, ARCHON, LEGEND, ANCIENT",
        }.get(tier_key, "IMMORTAL")

        query = f"""
        query OverviewRoleMeta7k {{
          heroStats {{
            p1: winWeek(take: 1, gameModeIds: [{game_mode}], bracketIds: [{bracket_expr}], positionIds: [POSITION_1]) {{
              heroId
              matchCount
              winCount
            }}
            p2: winWeek(take: 1, gameModeIds: [{game_mode}], bracketIds: [{bracket_expr}], positionIds: [POSITION_2]) {{
              heroId
              matchCount
              winCount
            }}
            p3: winWeek(take: 1, gameModeIds: [{game_mode}], bracketIds: [{bracket_expr}], positionIds: [POSITION_3]) {{
              heroId
              matchCount
              winCount
            }}
            p4: winWeek(take: 1, gameModeIds: [{game_mode}], bracketIds: [{bracket_expr}], positionIds: [POSITION_4]) {{
              heroId
              matchCount
              winCount
            }}
            p5: winWeek(take: 1, gameModeIds: [{game_mode}], bracketIds: [{bracket_expr}], positionIds: [POSITION_5]) {{
              heroId
              matchCount
              winCount
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_batch_role_item_builds(
        self,
        hero_pos_pairs: list[tuple[int, str]],
        bracket_basic: str = "DIVINE_IMMORTAL",
    ) -> StratzCallResult:
        """
        1 ОДИН batch GraphQL-запрос -> компактные сборки предметов сразу для Топ-5 героев по всем 5 ролям (25 пар).
        """
        if not hero_pos_pairs:
            return StratzCallResult(data={"heroStats": {}}, status_code=200, duration_ms=0, rate_limit_headers={})

        fields: list[str] = []
        for idx, (hid, pos) in enumerate(hero_pos_pairs):
            if pos not in VALID_POSITIONS:
                continue
            fields.append(
                f"h{idx}: itemFullPurchase(heroId: {int(hid)}, bracketBasicIds: [{bracket_basic}], positionIds: [{pos}]) "
                "{ itemId matchCount winCount time }"
            )
        fields_str = "\n            ".join(fields)
        query = f"""
        query BatchRoleItemBuilds {{
          heroStats {{
            {fields_str}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_hero_matchups(
        self,
        hero_ids: list[int],
        bracket_basic: str = "DIVINE_IMMORTAL",
        take: int = 130,
    ) -> StratzCallResult:
        """
        1 ОДИН batch GraphQL-запрос -> синергии (with) и лучшие контрпики (vs)
        сразу для выбранных героев (до 5 героев драфта).
        """
        clean_ids = sorted({int(h) for h in hero_ids if int(h) > 0})
        if not clean_ids:
            return StratzCallResult(data={"heroStats": {"matchUp": []}}, status_code=200, duration_ms=0, rate_limit_headers={})

        valid_basic = {"HERALD_GUARDIAN", "CRUSADER_ARCHON", "LEGEND_ANCIENT", "DIVINE_IMMORTAL", "ALL"}
        b_basic = bracket_basic if bracket_basic in valid_basic else "DIVINE_IMMORTAL"
        bracket_arg = "" if b_basic == "ALL" else f", bracketBasicIds: [{b_basic}]"
        ids_literal = ", ".join(str(i) for i in clean_ids)

        query = f"""
        query DraftHeroMatchUps {{
          heroStats {{
            matchUp(heroIds: [{ids_literal}]{bracket_arg}, take: {int(take)}) {{
              heroId
              with {{
                heroId2
                matchCount
                winCount
                synergy
              }}
              vs {{
                heroId2
                matchCount
                winCount
                synergy
              }}
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_match_deep_stats(self, match_id: int) -> StratzCallResult:
        """
        1 ОДИН запрос -> глубокий разбор конкретного матча:
        CS@10м, стаки, варды/деварды, тайминги покупок предметов и поминутный IMP.
        """
        mid = int(match_id)
        query = f"""
        query MatchDeepStats {{
          match(id: {mid}) {{
            id
            players {{
              steamAccountId
              heroId
              position
              heroHealing
              stats {{
                campStack
                lastHitsPerMinute
                impPerMinute
                wards {{
                  time
                  type
                }}
                wardDestruction {{
                  time
                  isWard
                }}
                itemPurchases {{
                  itemId
                  time
                }}
              }}
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_player_profile_bundle(
        self,
        steam_account_id: int,
        game_mode: str = "ALL_PICK_RANKED",
        matches_take: int = 30,
        heroes_take: int = 40,
    ) -> StratzCallResult:
        """
        1 ОДИН комбинированный GraphQL-запрос для вкладки «Профиль»:
        данные аккаунта, общие счётчики, топ герои с KDA/IMP/GPM/XPM и последние 30 матчей игрока.
        """
        sid = int(steam_account_id)
        safe_m = max(5, min(50, int(matches_take)))
        safe_h = max(10, min(80, int(heroes_take)))
        mode_arg = ""
        if game_mode and game_mode != "ALL" and game_mode in GAME_MODES_BY_CODE:
            mode_num = GAME_MODES_BY_CODE[game_mode].dota_mode_id
            mode_arg = f"gameModeIds: [{mode_num}], "

        query = f"""
        query PlayerProfileBundle {{
          player(steamAccountId: {sid}) {{
            steamAccountId
            steamAccount {{
              id
              name
              avatar
              seasonRank
              isAnonymous
              proSteamAccount {{
                name
              }}
            }}
            matchCount
            winCount
            heroesPerformance(request: {{ {mode_arg}take: 10000 }}, take: {safe_h}) {{
              heroId
              matchCount
              winCount
              imp
              kDA
              avgKills
              avgDeaths
              avgAssists
              goldPerMinute
              experiencePerMinute
              lastPlayedDateTime
            }}
            matches(request: {{ {mode_arg}take: {safe_m} }}) {{
              id
              startDateTime
              durationSeconds
              didRadiantWin
              gameMode
              actualRank
              players(steamAccountId: {sid}) {{
                steamAccountId
                isRadiant
                isVictory
                heroId
                position
                lane
                imp
                award
                kills
                deaths
                assists
                numLastHits
                numDenies
                networth
                goldPerMinute
                experiencePerMinute
                heroDamage
                towerDamage
                item0Id
                item1Id
                item2Id
                item3Id
                item4Id
                item5Id
              }}
            }}
          }}
        }}
        """
        return self.execute_query(query)

    def fetch_constants(self) -> StratzCallResult:
        """Резервный запрос констант (герои + патчи), если Valve Datafeed недоступен."""
        query = """
        query StratzConstants {
          constants {
            heroes {
              id
              name
              displayName
            }
            gameVersions {
              id
              name
              asOfDateTime
            }
          }
        }
        """
        return self.execute_query(query)
