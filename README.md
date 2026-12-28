# АС «Журнал замеров»

[![Проверка проекта](https://github.com/suksa2/envjournal/actions/workflows/ci.yml/badge.svg)](https://github.com/suksa2/envjournal/actions/workflows/ci.yml)
[![Открыть в GitHub Codespaces](https://img.shields.io/badge/GitHub-Codespaces-1f6feb?logo=github)](https://codespaces.new/suksa2/envjournal)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)

Информационная система электронного журнала замеров температуры и давления.
Учебный стенд по курсовой работе «Разработка информационной системы электронного
журнала замеров температуры и давления» (шифр темы ЖЗ-2026).

Стек: **Python 3.12 + Django 5.2 + PostgreSQL 16 / SQLite + Matplotlib + openpyxl**.

> **Нужно просто посмотреть курсовую работу?**
> Открывайте [PDF-версию](docs/Курсовая_Энзель_оформленная.pdf) или
> [DOCX-версию](docs/Курсовая_Энзель_оформленная.docx). Они лежат в папке
> [`docs/`](docs/).

## Запуск на любом компьютере

Выберите один из способов — приложение откроется в браузере по адресу
<http://127.0.0.1:8000/login/>.

| Компьютер | Что сделать | Что нужно |
|---|---|---|
| **Windows 10/11** | Двойной щелчок по `start_journal.bat` | Python 3.10+ (при установке включить «Add python.exe to PATH») |
| **macOS** | Двойной щелчок по `start_journal.command` | Python 3.10+ (`brew install python`) |
| **Linux** | В папке проекта: `chmod +x start_journal.sh` и `./start_journal.sh` | Python 3.10+ |
| **Windows / macOS / Linux** | `docker compose up --build` | Docker Desktop |
| **Любой компьютер с браузером** | Нажать кнопку **Open in GitHub Codespaces** выше | Аккаунт GitHub, интернет |

Скрипты сами создают виртуальное окружение, устанавливают зависимости, применяют
миграции, наполняют базу демонстрационными данными и запускают сервер. При первом
запуске без Docker нужен интернет на 2–3 минуты — скачать пакеты Python.

Если просто скопировать папку на флешку, без установки Python или Docker
приложение не запустится; для такого случая используйте PDF-версию курсовой.

### Демонстрационные учётные записи

| Пользователь | Пароль | Роль |
|---|---|---|
| `admin` | `admin12345` | Администратор |
| `operator` | `operator12345` | Оператор |

Остановка сервера — `Ctrl+C` в окне консоли.

### Docker: один раз собрать, потом запускать командой

```bash
docker compose up --build      # первый запуск
docker compose up -d           # последующие запуски в фоне
docker compose down            # остановить
```

Данные SQLite хранятся в Docker-томе `envjournal_data`, поэтому история замеров
сохраняется между запусками. Контейнер публикует порт `8000`: откройте
<http://127.0.0.1:8000/login/>.

### GitHub Codespaces (запуск из браузера)

Нажмите **Open in GitHub Codespaces**, дождитесь открытия редактора. Сервер
запустится автоматически, а порт `8000` откроется в отдельной вкладке браузера.
Если вкладка не открылась сама, откройте её из панели **Ports** (порт 8000).

### Запуск вручную

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo --if-empty
python manage.py runserver
```

## Экран приложения

![Журнал замеров](screenshots/screen_journal.png)

Другие снимки: [вход](screenshots/screen_login.png),
[форма замера](screenshots/screen_form.png),
[графики](screenshots/screen_chart.png),
[карточка замера](screenshots/screen_card.png).

## Что реализовано

Подсистемы из раздела 1.7 курсовой работы:

| Подсистема ТЗ | Реализация |
|---|---|
| Регистрация замеров | `journal/services.py`, экраны «Новый замер» и «Изменение записи» |
| Хранение и поиск данных | `journal/repository.py`, экран «Журнал замеров» (фильтры по месту, периоду, значениям и диапазонам) |
| Хранение истории изменений | `journal/audit.py`, экраны «История изменений» и «Целостность истории» |
| Построение графиков | `journal/analytics.py`, экраны «Графики» и «Отчёты» |

Функции и задачи (36 задач раздела 1.7.2): ввод температуры и давления,
автозаполнение даты и времени с ручным уточнением, выбор места, проверка
допустимого диапазона с подтверждением, сохранение записи, сравнение с порогами,
регистрация превышения, просмотр и поиск записей, фильтрация по диапазонам,
фиксация добавления/изменения/удаления с автором и временем, просмотр истории
по записи и по пользователю, проверка целостности цепочки хешей, построение
графиков по температуре и давлению за период, экспорт графика в PNG и JPEG,
отчёты за период со средним, минимальным и максимальным значениями, выгрузка
отчёта в Excel (листы «Замеры» и «Итоги»).

## Проверка

- `run_tests.bat` (Windows) или `./run_tests.sh` (Linux/macOS) — 24 автоматических
  теста и проверка целостности истории.
- `demo_audit.bat` — демонстрация обнаружения подмены в истории изменений.
- Кнопка «Выполнить проверку сейчас» на экране «Целостность истории».
- Команда `python manage.py verify_audit` (аналог периодического задания systemd).
- GitHub Actions автоматически запускает тесты на Windows и Linux и проверяет
  сборку Docker-образа.

Подробные инструкции: [ПРОВЕРКА](ПРОВЕРКА.md) и [ПЕРЕНОС](ПЕРЕНОС.md).

## Структура проекта

```text
envjournal/            настройки проекта, маршруты, WSGI/ASGI
journal/
  models.py            восемь таблиц предметной области
  services.py          регистрация и изменение замеров, проверка диапазонов
  audit.py             история изменений, цепочка хешей, проверка целостности
  repository.py        выборки журнала, поиск и фильтрация
  analytics.py         графики Matplotlib, статистика, выгрузка Excel
  access.py            роли OPERATOR и ADMIN
  views.py, urls.py    экраны приложения
  management/commands/ seed_demo, verify_audit
  tests/               24 автоматических теста
templates/             шаблоны страниц
static/css/app.css     оформление интерфейса
screenshots/           снимки экранов для раздела 2.6 курсовой работы
docs/                  курсовая работа в PDF и DOCX
start_journal.bat      запуск на Windows
start_journal.command  запуск на macOS
start_journal.sh       запуск на Linux
run_tests.bat          тесты на Windows
run_tests.sh           тесты на Linux/macOS
Dockerfile             универсальная сборка
docker-compose.yml     запуск в Docker на Windows, macOS и Linux
.devcontainer/         запуск в GitHub Codespaces
.github/workflows/     автоматическая проверка проекта
```

## Переключение на PostgreSQL

По умолчанию стенд работает на SQLite (СУБД входит в состав Python). Для
PostgreSQL 16 достаточно установить драйвер и задать переменные окружения:

```bash
pip install "psycopg[binary]"
export DB_ENGINE=postgres
export DB_NAME=envjournal
export DB_USER=envjournal
export DB_PASSWORD=пароль
export DB_HOST=127.0.0.1
export DB_PORT=5432
```

Windows PowerShell использует `$env:DB_ENGINE="postgres"` вместо `export`.

Код приложения при этом не меняется: используется ORM Django и типы
`numeric(12,3)`, `timestamptz`, `jsonb` (в SQLite — их эквиваленты).

## Демонстрационные данные

Команда `python manage.py seed_demo` создаёт шесть мест замера, по две версии
норм на каждое место, 768 записей журнала за три месяца (12 замеров в сутки),
превышения порогов, подтверждения выхода за диапазон и полную историю изменений.
Повторный запуск с ключом `--reset` очищает данные и создаёт набор заново;
`--if-empty` наполняет базу только если она ещё пустая (так делают лаунчер, Docker
и Codespaces).

## Курсовая работа

- [Курсовая работа, PDF](docs/Курсовая_Энзель_оформленная.pdf) — открывается в
  браузере на любом компьютере и телефоне.
- [Курсовая работа, DOCX](docs/Курсовая_Энзель_оформленная.docx) — для
  редактирования в Word.
