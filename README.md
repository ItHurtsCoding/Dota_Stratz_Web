---
title: Dota 2 Meta & Team Tracker
emoji: ⚔️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 8000
pinned: false
---

# Dota 2 Meta & Team Tracker — Web Edition

Полноценная веб-версия **Dota 2 Meta & Team Tracker** (**FastAPI + SQLite + scikit-learn / SciPy + SPA без сборки**).

## Быстрый запуск (Windows — 1 клик)

1. Запустите **`start_web.bat`** двойным кликом — скрипт создаст `.venv`, установит зависимости и откроет сайт в браузере по адресу **`http://127.0.0.1:8000`**.
2. В разделе **«Настройки»** укажите бесплатный **STRATZ API ключ** ([stratz.com/api](https://stratz.com/api)) — он сохранится локально в `.env`.

## Ручной запуск / Доступ по локальной сети или VPS

```powershell
.\.venv\Scripts\python.exe run_web.py --host 0.0.0.0 --port 8000 --no-browser
```

Или через Docker:

```bash
docker build -t dota-stratz-web .
docker run -p 8000:8000 -e STRATZ_API_TOKEN=your_token dota-stratz-web
```

## Разделы сайта
- **Обзор:** 5 KPI-карточек, Immortal 7k+ мета по 5 позициям с компактными сборками, состав команды.
- **Мета и билды:** тирлист (`S–D`) и таблица, фильтры по ролям/рангам, сборки `Early / Core / Late` и 7k+ Pro Builds.
- **Команда:** 5 карточек позиций (`Pos 1–5`), оценка героя по связкам в команде и истории матчей, редактор состава по `SteamID64` (переименование, авто-swap позиций, «Запас»).
- **Матчи и «Ошибки команды»:** импорт `30–1000` матчей команды, фильтр выборки (`Последние 30 / 50 / 100 / 250 / 500 / Все`), график NW/XP, позиционно-калиброванный **тир-лист ошибок каждого игрока (`S/A/B/C`)**, линии `Easy / Mid / Hard` и факторы побед/поражений.
- **Draft Simulator 9000:** оценка драфта, 5 стадий, Рошан, рандом драфта и врагов, подбор пика по 5 ролям, противостояние `Мы vs Враги` и **прогноз победы `P(Win)` с графиком вклада факторов**.
- **Настройки:** 3 темы (`Dark / OLED / Daylight`), 6 встроенных шрифтов (`Onest` по умолчанию), ключ STRATZ, лимиты и журнал API.

## Тесты

```powershell
.\.venv\Scripts\pytest.exe -v
```
