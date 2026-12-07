# AutoBridge: архитектура и сценарии

Техническое описание MVP сайта для подбора и пригона автомобилей из США в Беларусь. Документ отражает реализацию в Django-проекте и может использоваться как основа раздела диплома «Проектирование программного обеспечения».

## 1. Назначение и границы системы

AutoBridge помогает посетителю просматривать автомобили, оценивать ориентировочную стоимость доставки и таможенного оформления, а затем отправлять заявку. Менеджер обрабатывает заявки в рабочем кабинете и ведёт переписку с клиентом через Telegram. Администратор управляет каталогом, тарифами, пользователями и импортом лотов.

Интеграция с Copart в текущем MVP выполняется через загружаемый CSV-файл в Django Admin. Система не обращается к закрытому кабинету Copart и не извлекает данные со страниц аукциона. Для дипломной демонстрации используется отдельный CSV с вымышленными строками `DEMO-*`.

## 2. Архитектурная схема

```mermaid
flowchart LR
    Visitor[Посетитель / клиент]
    Manager[Менеджер]
    Admin[Администратор]
    Browser[Браузер: Django templates и static]
    Urls[URL-маршрутизация Django]
    Views[Views и формы]
    ORM[Django ORM]
    DB[(SQLite в локальном MVP)]
    Calc[Сервис расчёта стоимости]
    NBRB[API курсов НБРБ]
    DjangoAdmin[Django Admin]
    CSV[Проверка и импорт Copart CSV]
    TelegramLogic[Обработка Telegram updates]
    Polling[Long polling: локальный запуск]
    Webhook[HTTPS webhook: вариант для размещённого сайта]
    TGAPI[Telegram Bot API]

    Visitor --> Browser
    Manager --> Browser
    Admin --> DjangoAdmin
    Browser --> Urls --> Views
    DjangoAdmin --> CSV
    Views --> ORM
    CSV --> ORM
    ORM <--> DB
    Views --> Calc
    Calc --> NBRB
    Calc --> ORM
    Views --> TelegramLogic
    Polling <--> TGAPI
    Polling --> TelegramLogic
    TGAPI --> Webhook --> TelegramLogic
    TelegramLogic --> ORM
    TelegramLogic --> TGAPI
    Views --> Browser
```

### Слои и модули

| Слой | Компоненты проекта | Ответственность |
|---|---|---|
| Представление | `templates/`, `static/` | Многостраничный интерфейс, формы, таблицы заявок и диалогов |
| HTTP-приложение | `config/urls.py`, `catalog/views.py`, `catalog/forms.py` | Маршрутизация, проверка ввода, доступ к пользовательским и менеджерским страницам |
| Бизнес-логика | `catalog/calculator_logic.py`, `catalog/copart_csv.py`, `catalog/telegram_bot.py` | Расчёт стоимости, нормализация и импорт лотов, обработка диалогов |
| Доступ к данным | `catalog/models.py`, Django ORM | Сущности и связи реляционной модели |
| Хранение | SQLite в локальном MVP | Пользователи, каталог, расчёты, заявки, история статусов и сообщения |
| Внешние системы | НБРБ, Telegram Bot API, CSV из Copart | Валютные курсы, уведомления и обмен сообщениями, загрузка аукционных данных |

### Роли

- **Клиент** — просмотр каталога, расчёт стоимости, регистрация по email и паролю, личный кабинет и отправка заявки.
- **Менеджер** — просмотр доступных заявок, назначение и изменение статуса, подключение к Telegram-диалогу и ответ клиенту. В MVP доступ определяется флагом `is_staff` или членством в группе `manager`.
- **Администратор** — управление данными и пользователями через Django Admin. Администратор также имеет права сотрудника.

## 3. Модель данных

```mermaid
erDiagram
    AUTH_USER {
        bigint id PK
        string username
        string email
        boolean is_staff
        boolean is_superuser
    }
    CUSTOMER_PROFILE {
        bigint id PK
        bigint user_id FK, UK
        string phone
        string telegram_chat_id
    }
    VEHICLE {
        bigint id PK
        string lot_number UK
        string vin
        smallint year
        string make
        string model
        string engine_type
        decimal engine_volume_l
        integer odometer_miles
        string primary_damage
        decimal current_bid_usd
        string status
    }
    COPART_IMPORT_RUN {
        bigint id PK
        string filename
        integer total_rows
        integer created_count
        integer updated_count
        integer skipped_count
        json errors
        datetime started_at
    }
    COST_SETTINGS {
        bigint id PK
        decimal usd_byn_rate
        decimal eur_byn_rate
        decimal auction_fee_usd
        decimal logistics_reserve_percent
        boolean ev_quota_available
    }
    COST_ESTIMATE {
        bigint id PK
        bigint user_id FK
        bigint vehicle_id FK
        smallint vehicle_year
        string engine_type
        integer engine_volume_cc
        decimal vehicle_price_usd
        decimal total_usd
        decimal total_byn
        json calculation_details
        datetime created_at
    }
    LEAD {
        bigint id PK
        bigint user_id FK
        bigint vehicle_id FK
        bigint estimate_id FK
        bigint assigned_to_id FK
        string name
        string email
        string phone
        string status
        datetime created_at
    }
    LEAD_STATUS_HISTORY {
        bigint id PK
        bigint lead_id FK
        bigint changed_by_id FK
        string old_status
        string new_status
        datetime changed_at
    }
    TELEGRAM_CONVERSATION {
        bigint id PK
        bigint lead_id FK, UK
        string chat_id UK
        string name
        string phone
        string stage
    }
    TELEGRAM_MESSAGE {
        bigint id PK
        bigint conversation_id FK
        string direction
        text text
        string delivery_status
        string delivery_error
        datetime created_at
    }
    MANAGER_TELEGRAM_ACCOUNT {
        bigint id PK
        bigint user_id FK, UK
        string chat_id UK
        boolean is_active
    }
    TELEGRAM_UPDATE_RECEIPT {
        bigint id PK
        bigint update_id UK
        string status
        smallint attempt_count
        string error_code
    }

    AUTH_USER ||--o| CUSTOMER_PROFILE : has
    AUTH_USER o|--o{ COST_ESTIMATE : creates
    VEHICLE o|--o{ COST_ESTIMATE : estimated_for
    AUTH_USER o|--o{ LEAD : submits
    VEHICLE o|--o{ LEAD : requested_for
    COST_ESTIMATE o|--o{ LEAD : attached_to
    AUTH_USER o|--o{ LEAD : assigned_to
    LEAD ||--o{ LEAD_STATUS_HISTORY : records
    AUTH_USER o|--o{ LEAD_STATUS_HISTORY : changes
    LEAD o|--o| TELEGRAM_CONVERSATION : linked_to
    TELEGRAM_CONVERSATION ||--o{ TELEGRAM_MESSAGE : contains
    AUTH_USER ||--o| MANAGER_TELEGRAM_ACCOUNT : connects
```

`CopartImportRun` хранит итог одного импорта и не связан напрямую с отдельными автомобилями. `CostSettings` содержит редактируемые тарифы и резервные курсы; приложение использует первую запись этой модели. У заявки могут быть ссылки на клиента, автомобиль и расчёт, но все они необязательны, поэтому заявку можно создать и из Telegram без аккаунта.

## 4. Основные сценарии

### 4.1 Каталог, калькулятор и заявка

1. Посетитель открывает каталог. Представление фильтрует доступные автомобили по запросу, марке, модели, повреждению, статусу, типу двигателя, году, пробегу и текущей ставке.
2. На странице автомобиля посетитель может перейти к калькулятору с предварительно заполненными данными машины.
3. Калькулятор проверяет год, месяц выпуска, тип и объём двигателя. `calculator_logic.py` вычисляет возраст автомобиля, расходы, таможенные платежи и итог в BYN/USD.
4. Курсы USD и EUR запрашиваются через API НБРБ; при недоступности API используются значения из `CostSettings`.
5. Результат сохраняется как `CostEstimate`. Идентификатор расчёта помещается в сессию браузера.
6. После отправки формы создаётся `Lead`, связанный с расчётом и, при наличии, аккаунтом и автомобилем. Создаётся запись первоначального статуса, менеджеры получают уведомление.

```mermaid
sequenceDiagram
    actor Клиент
    participant UI as Страница калькулятора
    participant View as Django view
    participant Calc as calculate_import
    participant NBRB as API НБРБ
    participant DB as ORM / SQLite
    participant Bot as Telegram Bot API

    Клиент->>UI: Данные автомобиля и двигателя
    UI->>View: POST формы расчёта
    View->>DB: CostSettings.current()
    View->>NBRB: Запрос актуальных курсов
    alt API доступно
        NBRB-->>View: Курсы USD и EUR
    else API недоступно
        Note over View: Используются резервные значения из CostSettings
    end
    View->>Calc: Тарифы и введённые данные
    Calc-->>View: Детали и итог BYN/USD
    View->>DB: Сохранение CostEstimate
    View-->>UI: Результат расчёта и форма заявки
    Клиент->>UI: Имя, телефон, заявка
    UI->>View: POST заявки
    View->>DB: Lead и история статусов
    View->>Bot: Уведомление менеджеру
    View-->>UI: Подтверждение отправки
```

### 4.2 Импорт Copart CSV

1. Администратор загружает CSV через специальную страницу Django Admin.
2. Импортёр распознаёт поддерживаемые варианты названий заголовков, проверяет наличие номера лота, повторяющиеся и пустые номера, преобразует числа, даты, тип двигателя и статус.
3. Предпросмотр показывает распознанные столбцы, ошибки и предполагаемые действия «добавится»/«обновится». На этом этапе каталог не меняется.
4. Администратор подтверждает предпросмотр. Импорт выполняется в транзакции: автомобиль создаётся или обновляется по уникальному `lot_number`.
5. Итоги и ошибки сохраняются в `CopartImportRun`; временный файл предпросмотра удаляется.

Импортёр поддерживает распространённые англоязычные заголовки. Реальные выгрузки могут отличаться, поэтому перед применением коммерческого CSV карту алиасов следует проверить на разрешённом файле Copart.

```mermaid
sequenceDiagram
    actor Admin as Администратор
    participant DjangoAdmin as Django Admin
    participant Parser as copart_csv.py
    participant DB as ORM / SQLite

    Admin->>DjangoAdmin: Загрузка CSV
    DjangoAdmin->>Parser: preview_copart_csv()
    Parser->>DB: Проверка совпадающих lot_number
    Parser-->>DjangoAdmin: Строки, ошибки, план изменений
    DjangoAdmin-->>Admin: Предпросмотр без записи каталога
    Admin->>DjangoAdmin: Подтверждение импорта
    DjangoAdmin->>Parser: import_copart_csv()
    Parser->>DB: Транзакционный upsert по lot_number
    Parser->>DB: CopartImportRun с итогами
    DjangoAdmin-->>Admin: Добавлено / обновлено / пропущено
```

### 4.3 Telegram-диалог и подключение менеджера

1. Клиент отправляет `/start`. Для активной заявки бот сохраняет контекст и сообщает текущее состояние; для нового диалога переводит `TelegramConversation` на этап `NAME`.
2. Бот собирает имя, затем номер телефона. После получения телефона создаются `Lead` и начальная запись истории статуса.
3. Бот подтверждает приём заявки. Новые заявки отправляются менеджерам из `TELEGRAM_MANAGER_CHAT_IDS` и активных `ManagerTelegramAccount`.
4. Пока этап диалога `WAITING`, новые сообщения сохраняются и передаются менеджерам без повторного автоответа на каждое сообщение.
5. Менеджер открывает `/manager/` и нажимает **Подключиться к диалогу**. Заявка закрепляется за ним, этап становится `MANAGER`, клиент получает сообщение о подключении.
6. После назначения сообщения адресуются Telegram-аккаунту ответственного менеджера. Для этого в Django Admin создаётся `ManagerTelegramAccount`, связанный с учётной записью менеджера и его Telegram chat ID.
7. Менеджер отвечает из кабинета; исходящие и входящие сообщения сохраняются в `TelegramMessage`, ошибки доставки показываются в интерфейсе. При изменении статуса клиент получает соответствующее уведомление.
8. `/help` показывает подсказку, `/cancel` отменяет незавершённый сбор контакта. Обработанные `update_id` сохраняются в `TelegramUpdateReceipt`, чтобы повторная доставка не создавала дубликаты.

Для локальной разработки применяется management command `telegram_polling`, который получает обновления через long polling. Для размещённого проекта предусмотрен HTTPS webhook с секретным маршрутом и заголовком `X-Telegram-Bot-Api-Secret-Token`. Одновременно запускать polling и webhook нельзя. Сопоставьте менеджера и chat ID в разделе Django Admin → Telegram-привязки менеджеров; для не назначенных заявок сохранена рассылка на статические `TELEGRAM_MANAGER_CHAT_IDS`.

## 5. Структура кода

| Путь | Назначение |
|---|---|
| `config/` | Настройки Django, URL-конфигурация, WSGI/ASGI |
| `catalog/models.py` | Модели каталога, расчётов, заявок, импорта и Telegram |
| `catalog/views.py` | Страницы сайта, кабинет клиента и рабочий кабинет менеджера |
| `catalog/forms.py` | Формы входа, регистрации, заявки и калькулятора |
| `catalog/calculator_logic.py` | Расчёт доставки, пошлины, платежей и валютных итогов |
| `catalog/copart_csv.py` | Разбор, проверка, предпросмотр и импорт CSV |
| `catalog/telegram_bot.py` | Состояния диалога, уведомления и вызовы Bot API |
| `catalog/management/commands/telegram_polling.py` | Long polling для локального запуска |
| `catalog/management/commands/set_telegram_webhook.py` | Регистрация webhook для HTTPS-размещения |
| `static/manager_live_updates.js` | Автообновление диалогов в кабинете менеджера без перезагрузки страницы |
| `docs/telegram_bot_improvement_spec.md` | Техническое задание и критерии проверки Telegram-функций |
| `catalog/admin.py` | Управление каталогом, тарифами и CSV-импортом |
| `templates/`, `static/` | HTML-шаблоны и стили интерфейса |

## 6. Технологии и допущения

- Python и Django; HTML-шаблоны Django и CSS без отдельного frontend-приложения.
- Django ORM и SQLite в локальном демонстрационном запуске.
- Django Authentication для аккаунтов; учётная запись клиента связана с `CustomerProfile`.
- Telegram Bot API для входящих сообщений и исходящих уведомлений.
- API НБРБ для курсов валют с резервными значениями из настроек сайта.
- Copart представлен импортом разрешённого CSV; прямой интеграции с API или закрытым кабинетом Copart в MVP нет.

Для коммерческого размещения потребуется production-база данных, стабильный домен с HTTPS, постоянное хранилище медиафайлов, `DEBUG=0`, корректные секреты окружения и отдельная настройка резервного копирования. Таможенный расчёт носит ориентировочный характер и зависит от актуальных правил, курса, состава лота и фактической логистики.
