from __future__ import annotations

"""
Профили героев Dota 2 для Draft Simulator 9000 (0 запросов к API):
  1) HERO_PUSH_TIER: 3-уровневая оценка урона по вышкам (Tower Damage):
       2 = сильный / осадный пуш (Siege & Objective Destroyers)
       1 = хороший / рабочий урон по вышкам (напр. Phantom Assassin, Slark, Ursa, Juggernaut)
       0 = слабый урон по строениям
  2) HERO_STAGE_CURVES: сила каждого из 127 героев по 5 стадиям игры (шкала 20..100):
       (Laning 0–10m, Early game 10–20m, Mid game 20–35m, Late game 35–50m, End game 50m+)
"""

STAGE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("laning", "Laning", "0–10м"),
    ("early", "Early game", "10–20м"),
    ("mid", "Mid game", "20–35м"),
    ("late", "Late game", "35–50м"),
    ("end", "End game", "50м+"),
)

# Веса позиций (слот 1..5) для каждой стадии игры:
# на линиях важны все 5, в Early — мид/оффлейн/роум, в Late/End — скейл керри и мидера.
STAGE_SLOT_WEIGHTS: tuple[dict[int, float], ...] = (
    {1: 0.20, 2: 0.22, 3: 0.20, 4: 0.19, 5: 0.19},  # Laning
    {1: 0.12, 2: 0.26, 3: 0.22, 4: 0.22, 5: 0.18},  # Early game
    {1: 0.22, 2: 0.24, 3: 0.22, 4: 0.16, 5: 0.16},  # Mid game
    {1: 0.32, 2: 0.25, 3: 0.18, 4: 0.13, 5: 0.12},  # Late game
    {1: 0.36, 2: 0.26, 3: 0.16, 4: 0.11, 5: 0.11},  # End game
)

# 2 = элитный осадный пуш / быстрый снос вышек и Рошана
ELITE_PUSH_HERO_IDS: set[int] = {
    6,    # Drow Ranger
    10,   # Morphling
    11,   # Shadow Fiend
    19,   # Tiny
    25,   # Lina
    27,   # Shadow Shaman
    33,   # Enigma
    35,   # Sniper
    38,   # Beastmaster
    43,   # Death Prophet
    45,   # Pugna
    46,   # Templar Assassin
    47,   # Viper (Aghanim's Shard Poison Attack по вышкам)
    48,   # Luna
    49,   # Dragon Knight
    52,   # Leshrac
    53,   # Nature's Prophet
    56,   # Clinkz
    61,   # Broodmother
    64,   # Jakiro
    66,   # Chen
    77,   # Lycan
    80,   # Lone Druid
    81,   # Chaos Knight
    82,   # Meepo
    89,   # Naga Siren
    92,   # Visage
    94,   # Medusa
    95,   # Troll Warlord
    109,  # Terrorblade
    113,  # Arc Warden
    138,  # Muerta
}

# 1 = хороший, но не идеальный осадный Tower Damage (уверенно бьют вышки с физ. уроном/слотами)
DECENT_PUSH_HERO_IDS: set[int] = {
    1,    # Anti-Mage
    4,    # Bloodseeker
    8,    # Juggernaut
    12,   # Phantom Lancer
    15,   # Razor
    18,   # Sven
    21,   # Windranger
    32,   # Riki
    41,   # Faceless Void
    42,   # Wraith King
    44,   # Phantom Assassin
    54,   # Lifestealer
    58,   # Enchantress
    59,   # Huskar
    63,   # Weaver
    70,   # Ursa
    72,   # Gyrocopter
    73,   # Alchemist
    74,   # Invoker
    78,   # Brewmaster
    93,   # Slark
    102,  # Abaddon
    104,  # Legion Commander
    114,  # Monkey King
    128,  # Snapfire
    135,  # Dawnbreaker
    136,  # Marci
    145,  # Kez
}


def get_hero_push_tier(hero_id: int) -> int:
    """Возвращает уровень Tower Damage героя: 2 (сильный осадный), 1 (хороший/средний), 0 (слабый)."""
    if hero_id in ELITE_PUSH_HERO_IDS:
        return 2
    if hero_id in DECENT_PUSH_HERO_IDS:
        return 1
    return 0


# Потенциал убийства Рошана (Roshan Potential):
# 3 = элитные/сольные киллеры Рошана (забирают очень рано и сверхбыстро)
ELITE_ROSHAN_HERO_IDS: set[int] = {
    11,   # Shadow Fiend (минус-броня + высокий физ DPS)
    28,   # Slardar (Corrosive Haze -20 брони)
    38,   # Beastmaster (кабаны + аура скорости атаки)
    46,   # Templar Assassin (Meld минус-броня + Desolator)
    59,   # Huskar (ранний соло-Рошан с Armlet)
    61,   # Broodmother (паучки + вампиризм)
    70,   # Ursa (Fury Swipes — король Рошана)
    77,   # Lycan (волки + аура)
    80,   # Lone Druid (медведь танкует + огромный DPS)
    82,   # Meepo (ранний Рошан клонами)
    92,   # Visage (фамильяры + Grave Chill)
    95,   # Troll Warlord (Fervor — сверхбыстрый DPS)
}

# 2 = сильный DPS, минус-броня или саммоны для быстрого Рошана в 2–3 героя
STRONG_ROSHAN_HERO_IDS: set[int] = {
    1,    # Anti-Mage
    6,    # Drow Ranger
    8,    # Juggernaut
    10,   # Morphling
    15,   # Razor
    18,   # Sven
    20,   # Vengeful Spirit (Wave of Terror + аура урона)
    21,   # Windranger (Focus Fire)
    25,   # Lina
    27,   # Shadow Shaman (змейки)
    33,   # Enigma (эйдолоны)
    35,   # Sniper
    41,   # Faceless Void
    43,   # Death Prophet (Exorcism)
    44,   # Phantom Assassin (криты + Desolator/лайфстил)
    48,   # Luna
    50,   # Dazzle (минус-броня + хил)
    52,   # Leshrac
    53,   # Nature's Prophet
    54,   # Lifestealer (Feast)
    56,   # Clinkz
    63,   # Weaver (The Swarm минус-броня)
    66,   # Chen
    69,   # Doom
    72,   # Gyrocopter
    73,   # Alchemist (Acid Spray + BAT)
    81,   # Chaos Knight
    89,   # Naga Siren
    93,   # Slark
    94,   # Medusa
    99,   # Bristleback (Goo минус-броня)
    103,  # Elder Titan (Natural Order 0 базовой брони)
    104,  # Legion Commander
    109,  # Terrorblade
    113,  # Arc Warden
    114,  # Monkey King
    128,  # Snapfire (Lil' Shredder минус-броня)
    136,  # Marci
    138,  # Muerta
    145,  # Kez
}

# 1 = вспомогательный урон, бафф скорости атаки или танкование Рошана
SUPPORT_ROSHAN_HERO_IDS: set[int] = {
    4,    # Bloodseeker
    12,   # Phantom Lancer
    19,   # Tiny
    29,   # Tidehunter (Gush минус-броня)
    30,   # Witch Doctor
    32,   # Riki
    36,   # Necrophos
    42,   # Wraith King (танкование + вампиризм, без быстрого соло-DPS)
    47,   # Viper
    49,   # Dragon Knight
    57,   # Omniknight
    58,   # Enchantress
    64,   # Jakiro
    74,   # Invoker (Alacrity + Forge Spirits)
    75,   # Silencer
    76,   # Outworld Destroyer
    78,   # Brewmaster
    84,   # Ogre Magi (Bloodlust)
    85,   # Undying
    91,   # Io (Overcharge)
    97,   # Magnus (Empower)
    102,  # Abaddon
    108,  # Underlord
    120,  # Pangolier
    123,  # Hoodwink
    135,  # Dawnbreaker
}

# Герои с сильным снижением брони Рошана (даёт синергетический бонус с физ-корами)
MINUS_ARMOR_ROSHAN_IDS: set[int] = {11, 20, 28, 29, 46, 50, 63, 73, 74, 99, 103, 128}


def get_hero_roshan_tier(hero_id: int) -> int:
    """Возвращает потенциал героя на Рошане: 3 (элитный/соло), 2 (сильный), 1 (вспомогательный), 0 (слабый)."""
    if hero_id in ELITE_ROSHAN_HERO_IDS:
        return 3
    if hero_id in STRONG_ROSHAN_HERO_IDS:
        return 2
    if hero_id in SUPPORT_ROSHAN_HERO_IDS:
        return 1
    return 0


# Кривая силы каждого из 127 героев: (Laning, Early, Mid, Late, End)
HERO_STAGE_CURVES: dict[int, tuple[int, int, int, int, int]] = {
    1:   (42, 46, 68, 86, 84),  # Anti-Mage
    2:   (70, 74, 82, 68, 60),  # Axe
    3:   (82, 74, 68, 66, 64),  # Bane
    4:   (64, 72, 76, 66, 56),  # Bloodseeker
    5:   (78, 72, 62, 54, 50),  # Crystal Maiden
    6:   (58, 56, 72, 86, 88),  # Drow Ranger
    7:   (52, 68, 80, 78, 76),  # Earthshaker
    8:   (66, 66, 76, 76, 70),  # Juggernaut
    9:   (64, 70, 68, 64, 62),  # Mirana
    10:  (52, 58, 76, 90, 92),  # Morphling
    11:  (72, 74, 80, 76, 72),  # Shadow Fiend
    12:  (46, 50, 72, 88, 90),  # Phantom Lancer
    13:  (68, 78, 82, 82, 84),  # Puck
    14:  (54, 68, 72, 70, 72),  # Pudge
    15:  (82, 78, 76, 62, 54),  # Razor
    16:  (66, 74, 80, 70, 64),  # Sand King
    17:  (58, 74, 82, 82, 84),  # Storm Spirit
    18:  (62, 64, 80, 76, 68),  # Sven
    19:  (66, 78, 80, 76, 74),  # Tiny
    20:  (66, 68, 70, 70, 70),  # Vengeful Spirit
    21:  (72, 74, 76, 74, 72),  # Windranger
    22:  (66, 68, 76, 76, 74),  # Zeus
    23:  (72, 74, 78, 70, 66),  # Kunkka
    25:  (76, 76, 80, 76, 72),  # Lina
    26:  (62, 72, 72, 70, 72),  # Lion
    27:  (72, 76, 74, 68, 66),  # Shadow Shaman
    28:  (72, 74, 80, 72, 66),  # Slardar
    29:  (68, 68, 78, 74, 72),  # Tidehunter
    30:  (72, 74, 72, 66, 62),  # Witch Doctor
    31:  (80, 72, 68, 62, 58),  # Lich
    32:  (58, 74, 78, 74, 70),  # Riki
    33:  (62, 64, 74, 86, 90),  # Enigma
    34:  (56, 64, 78, 84, 86),  # Tinker
    35:  (68, 60, 72, 84, 88),  # Sniper
    36:  (72, 70, 78, 74, 70),  # Necrophos
    37:  (66, 66, 74, 76, 76),  # Warlock
    38:  (74, 84, 80, 62, 50),  # Beastmaster
    39:  (80, 80, 76, 66, 60),  # Queen of Pain
    40:  (82, 74, 68, 56, 48),  # Venomancer
    41:  (46, 52, 70, 90, 94),  # Faceless Void
    42:  (60, 62, 76, 76, 72),  # Wraith King
    43:  (72, 78, 80, 64, 54),  # Death Prophet
    44:  (48, 54, 74, 88, 88),  # Phantom Assassin
    45:  (76, 80, 74, 60, 52),  # Pugna
    46:  (70, 76, 84, 72, 62),  # Templar Assassin
    47:  (88, 78, 68, 54, 44),  # Viper
    48:  (60, 62, 78, 82, 76),  # Luna
    49:  (74, 74, 78, 72, 66),  # Dragon Knight
    50:  (76, 70, 72, 74, 74),  # Dazzle
    51:  (74, 78, 70, 60, 54),  # Clockwerk
    52:  (74, 80, 82, 70, 60),  # Leshrac
    53:  (74, 78, 74, 70, 66),  # Nature's Prophet
    54:  (66, 66, 78, 80, 74),  # Lifestealer
    55:  (64, 68, 78, 80, 80),  # Dark Seer
    56:  (62, 74, 78, 78, 76),  # Clinkz
    57:  (70, 68, 74, 70, 66),  # Omniknight
    58:  (86, 78, 66, 52, 44),  # Enchantress
    59:  (86, 88, 78, 54, 40),  # Huskar
    60:  (52, 76, 82, 70, 62),  # Night Stalker
    61:  (74, 84, 78, 60, 48),  # Broodmother
    62:  (68, 78, 72, 60, 52),  # Bounty Hunter
    63:  (66, 72, 76, 78, 76),  # Weaver
    64:  (82, 76, 72, 62, 56),  # Jakiro
    65:  (80, 82, 76, 66, 60),  # Batrider
    66:  (78, 86, 76, 54, 42),  # Chen
    67:  (38, 46, 68, 90, 96),  # Spectre
    68:  (64, 68, 72, 74, 74),  # Ancient Apparition
    69:  (62, 68, 78, 84, 86),  # Doom
    70:  (76, 76, 82, 72, 62),  # Ursa
    71:  (60, 82, 78, 68, 64),  # Spirit Breaker
    72:  (74, 70, 76, 80, 78),  # Gyrocopter
    73:  (58, 72, 84, 72, 58),  # Alchemist
    74:  (58, 66, 78, 86, 90),  # Invoker
    75:  (70, 66, 72, 76, 80),  # Silencer
    76:  (76, 74, 80, 82, 82),  # Outworld Destroyer
    77:  (64, 84, 80, 60, 46),  # Lycan
    78:  (66, 76, 80, 68, 60),  # Brewmaster
    79:  (68, 68, 72, 80, 84),  # Shadow Demon
    80:  (76, 80, 82, 76, 74),  # Lone Druid
    81:  (66, 68, 80, 82, 78),  # Chaos Knight
    82:  (62, 84, 86, 66, 50),  # Meepo
    83:  (82, 74, 68, 62, 58),  # Treant Protector
    84:  (78, 72, 68, 62, 58),  # Ogre Magi
    85:  (90, 80, 66, 50, 40),  # Undying
    86:  (60, 68, 74, 80, 82),  # Rubick
    87:  (64, 72, 78, 76, 76),  # Disruptor
    88:  (52, 76, 78, 72, 70),  # Nyx Assassin
    89:  (52, 54, 72, 88, 92),  # Naga Siren
    90:  (72, 78, 74, 60, 52),  # Keeper of the Light
    91:  (72, 76, 76, 72, 68),  # Io
    92:  (64, 84, 80, 64, 52),  # Visage
    93:  (52, 62, 78, 84, 84),  # Slark
    94:  (56, 50, 70, 92, 98),  # Medusa
    95:  (66, 66, 78, 82, 78),  # Troll Warlord
    96:  (70, 72, 78, 72, 68),  # Centaur Warrunner
    97:  (64, 68, 78, 84, 86),  # Magnus
    98:  (78, 82, 78, 64, 54),  # Timbersaw
    99:  (72, 76, 80, 68, 58),  # Bristleback
    100: (72, 80, 72, 64, 60),  # Tusk
    101: (80, 78, 70, 58, 50),  # Skywrath Mage
    102: (74, 72, 76, 74, 72),  # Abaddon
    103: (64, 68, 74, 82, 86),  # Elder Titan
    104: (70, 74, 78, 76, 78),  # Legion Commander
    105: (74, 74, 70, 66, 64),  # Techies
    106: (64, 78, 82, 76, 74),  # Ember Spirit
    107: (62, 82, 76, 62, 56),  # Earth Spirit
    108: (74, 72, 76, 74, 74),  # Underlord
    109: (54, 56, 74, 90, 94),  # Terrorblade
    110: (64, 72, 78, 76, 74),  # Phoenix
    111: (72, 72, 76, 80, 82),  # Oracle
    112: (68, 68, 74, 80, 82),  # Winter Wyvern
    113: (54, 56, 74, 90, 96),  # Arc Warden
    114: (78, 76, 78, 74, 68),  # Monkey King
    119: (64, 72, 74, 78, 82),  # Dark Willow
    120: (66, 76, 80, 72, 68),  # Pangolier
    121: (70, 72, 74, 74, 74),  # Grimstroke
    123: (72, 74, 72, 68, 66),  # Hoodwink
    126: (68, 78, 80, 74, 70),  # Void Spirit
    128: (76, 74, 76, 74, 72),  # Snapfire
    129: (72, 74, 80, 74, 70),  # Mars
    131: (70, 72, 74, 74, 72),  # Ringmaster
    135: (76, 76, 76, 68, 62),  # Dawnbreaker
    136: (78, 80, 76, 68, 62),  # Marci
    137: (78, 84, 78, 62, 54),  # Primal Beast
    138: (60, 62, 74, 88, 92),  # Muerta
    145: (64, 70, 78, 84, 82),  # Kez
    155: (68, 72, 74, 70, 66),  # Largo
}

DEFAULT_STAGE_CURVE: tuple[int, int, int, int, int] = (65, 68, 72, 70, 68)


def get_hero_stage_curve(hero_id: int) -> tuple[int, int, int, int, int]:
    """Возвращает 5-стадийную кривую силы героя (Laning, Early, Mid, Late, End)."""
    return HERO_STAGE_CURVES.get(hero_id, DEFAULT_STAGE_CURVE)


# ---------------------------------------------------------------------------
# Тактические профили героев для расширенных выводов Draft Simulator (0 API)
# ---------------------------------------------------------------------------

# Герои дальнего боя (остальные, кроме гибридного Troll Warlord [95], считаются melee)
RANGED_HERO_IDS: set[int] = {
    3, 5, 6, 9, 10, 11, 13, 15, 17, 20, 21, 22, 25, 26, 27, 30, 31, 33, 34, 35,
    36, 37, 39, 40, 43, 45, 46, 47, 48, 50, 52, 53, 56, 58, 59, 63, 64, 65, 66,
    68, 72, 74, 75, 76, 79, 80, 86, 87, 90, 91, 92, 94, 101, 105, 110, 111, 112,
    113, 119, 121, 123, 128, 131, 138,
}

# Герои с высоким/стабильным физическим (правый клик) уроном
PHYSICAL_DPS_HERO_IDS: set[int] = {
    1, 4, 6, 8, 10, 11, 12, 15, 18, 19, 21, 28, 32, 35, 38, 41, 42, 44, 46, 48,
    49, 53, 54, 56, 59, 60, 61, 63, 67, 70, 72, 73, 77, 80, 81, 82, 89, 92, 93,
    94, 95, 99, 104, 109, 113, 114, 135, 136, 138, 145,
}

# Герои с выраженным магическим / прокастовым / чистым спелл-уроном
MAGIC_BURST_HERO_IDS: set[int] = {
    5, 7, 11, 13, 16, 17, 19, 22, 23, 25, 26, 27, 30, 31, 33, 34, 36, 37, 39,
    40, 43, 45, 47, 52, 55, 64, 65, 68, 74, 76, 86, 87, 88, 90, 98, 101, 105,
    106, 110, 119, 121, 123, 126, 128, 137, 138,
}

# Контроль, пробивающий BKB / Debuff Immunity
BKB_PIERCE_CONTROL_IDS: set[int] = {
    2,    # Axe (Berserker's Call)
    3,    # Bane (Fiend's Grip)
    4,    # Bloodseeker (Rupture)
    14,   # Pudge (Dismember)
    20,   # Vengeful Spirit (Nether Swap)
    33,   # Enigma (Black Hole)
    37,   # Warlock (Chaotic Offering)
    38,   # Beastmaster (Primal Roar)
    41,   # Faceless Void (Chronosphere)
    51,   # Clockwerk (Hookshot)
    65,   # Batrider (Flaming Lasso)
    69,   # Doom (Doom)
    71,   # Spirit Breaker (Charge / Nether Strike)
    79,   # Shadow Demon (Demonic Purge)
    83,   # Treant Protector (Overgrowth)
    89,   # Naga Siren (Ensnare / Song setup)
    97,   # Magnus (Reverse Polarity)
    100,  # Tusk (Walrus Punch)
    104,  # Legion Commander (Duel)
    112,  # Winter Wyvern (Winter's Curse)
    137,  # Primal Beast (Pulverize)
}

# Надёжные инициаторы / открытие тимфайта
INITIATOR_HERO_IDS: set[int] = {
    2, 7, 13, 16, 17, 19, 28, 29, 33, 38, 41, 51, 55, 60, 65, 71, 78, 88, 96,
    97, 100, 104, 106, 107, 120, 126, 129, 135, 136, 137,
}

# Отпуш линий и защита хайграунда (Wave Clear)
WAVE_CLEAR_HERO_IDS: set[int] = {
    2, 5, 7, 11, 13, 16, 17, 18, 19, 22, 23, 25, 31, 34, 39, 43, 45, 48, 49,
    52, 55, 64, 72, 74, 90, 94, 97, 98, 105, 106, 108, 112, 120, 121, 128, 129,
    135, 137, 138,
}

# Лечение, сустейн и сейв от бёрста
SUSTAIN_HEAL_HERO_IDS: set[int] = {
    30, 36, 37, 45, 50, 57, 58, 66, 79, 83, 85, 91, 102, 110, 111, 112, 131, 135,
}

# Жадные коры (нужно много фарма и пространства в первые 20 минут)
GREEDY_CORE_HERO_IDS: set[int] = {
    1, 6, 10, 11, 12, 34, 35, 41, 42, 44, 48, 53, 67, 73, 74, 80, 82, 89, 94,
    109, 113,
}
