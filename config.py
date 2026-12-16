import os

TOKEN = os.getenv("DISCORD_TOKEN", "")
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)
PORT = int(os.getenv("PORT", "10000"))

SERVER_NAME = "PERSONA"

ROLE_OWNER = "Владелец"
ROLE_CURATOR = "Куратор"
ROLE_GUEST = "Гость"
ROLE_ACCESS = "Допуск"
COLOR_OWNER = 0xF2F2F4
COLOR_CURATOR = 0xB4B4BC
COLOR_GUEST = 0x6A6A73
COLOR_ACCESS = 0x8FA3B8

RANKS = [("head", "Head", 4), ("cohead", "Co-Head", 3), ("senior", "Senior", 2), ("junior", "Junior", 1)]
RANK_NAME = {k: n for k, n, _ in RANKS}
RANK_LEVEL = {k: lv for k, _, lv in RANKS}
RANK_SHADE = {"head": 1.0, "cohead": 0.84, "senior": 0.68, "junior": 0.55}
RANK_STARS = {"head": 3, "cohead": 2, "senior": 1, "junior": 0}
LEADS = ("head", "cohead")

CAT_RECEPTION = "ПРИЁМНАЯ"
CAT_GENERAL = "ОБЩЕЕ"
CAT_ADMIN = "АДМИНИСТРАЦИЯ"
CAT_ACCESS = "ДОПУСК"
VC_ACCESS = ["Голосовой 1", "Голосовой 2"]

CH_GUEST_APPLY = "заявка"
CH_ANN = "объявления"
CH_PAPPLY = "заявки-на-проект"
VC_GENERAL = "Голосовой"
VC_MEETING = "Собрание"
CH_GUEST_REVIEW = "заявки-гостей"
CH_LOGS = "логи"
CH_DATA = "бот-данные"

PROJECT_CHANNELS = [
    ("news", "новости", "text"),
    ("chat", "чат", "text"),
    ("sug", "предложения", "text"),
    ("tasks", "задачи", "text"),
    ("disc", "обсуждение", "text"),
    ("apps", "заявки", "text"),
    ("voice", "Голосовой", "voice"),
]

C_PENDING = 0xFFB547
C_OK = 0x4ADE80
C_NO = 0xFF5A4E
C_NEUTRAL = 0x8A8A93
C_BRAND = 0xEDEDEF

DEFAULT_PROJECTS = [
    {
        "code": "30DAYS", "name": "30 ДНЕЙ", "title": "Встречался с геем месяц", "color": 0xFF5A4E,
        "desc": "Социальный эксперимент: месяц отношений, снятый от первого лица. "
                "В команду нужны сценаристы, операторы, монтажёры и люди на продвижение.",
    },
    {
        "code": "NEKTO", "name": "NEKTO", "title": "Притворился фембоем в Nekto.me", "color": 0xFF7AC8,
        "desc": "Серия роликов из анонимного чата Nekto.me: голосовые разговоры с незнакомцами в образе фембоя. "
                "Нужны люди на идеи, запись, монтаж и нарезки для коротких видео.",
    },
    {
        "code": "MAJESTIC", "name": "MAJESTIC", "title": "Зашёл на Majestic, притворяясь девушкой", "color": 0xFFB547,
        "desc": "Ролевой эксперимент на сервере Majestic RP (GTA 5) с женским голосом. "
                "Нужны игроки, операторы, монтажёры и сценаристы.",
    },
]

DISCORD_DEFAULT_NAMES = {
    "general", "основной", "основное", "общий", "general-chat", "text channels", "voice channels",
    "текстовые каналы", "голосовые каналы", "General", "Основной", "Общий",
}
