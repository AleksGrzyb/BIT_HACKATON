import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(BASE_DIR, "backend")
if BACKEND_DIR not in sys.path:
  sys.path.insert(0, BACKEND_DIR)

from app import app
from extensions import db
from models import Post, User
from search import reindex_all_from_db, setup_elasticsearch_indices, sync_user_aggregates


PHOTO_SETS = {
    "bike": [
        "https://images.unsplash.com/photo-1532298229144-0ec0c57515c7?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1485965120184-e220f721d03e?auto=format&fit=crop&w=900&q=80",
    ],
    "guitar": [
        "https://images.unsplash.com/photo-1510915361894-db8b60106cb1?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1525201548942-d8732f6617a0?auto=format&fit=crop&w=900&q=80",
    ],
    "webdev": [
        "https://images.unsplash.com/photo-1498050108023-c5249f4df085?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1555066931-4365d14bab8c?auto=format&fit=crop&w=900&q=80",
    ],
    "headphones": [
        "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1546435770-a3e426bf472b?auto=format&fit=crop&w=900&q=80",
    ],
    "photo": [
        "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1502920917128-1aa500764cbd?auto=format&fit=crop&w=900&q=80",
    ],
    "monitor": [
        "https://images.unsplash.com/photo-1527443224154-c4a3942d3acf?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1585792180666-f7347c490ee2?auto=format&fit=crop&w=900&q=80",
    ],
    "books": [
        "https://images.unsplash.com/photo-1512820790803-83ca734da794?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1524995997946-a1c2e315a42f?auto=format&fit=crop&w=900&q=80",
    ],
    "console": [
        "https://images.unsplash.com/photo-1578303512597-81e6cc155b3e?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1606144042614-b2417e99c4e3?auto=format&fit=crop&w=900&q=80",
    ],
    "laptop": [
        "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1496181133206-80ce9b88a853?auto=format&fit=crop&w=900&q=80",
    ],
    "coffee": [
        "https://images.unsplash.com/photo-1517668808822-9ebb02f2a0e6?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?auto=format&fit=crop&w=900&q=80",
    ],
    "jacket": [
        "https://images.unsplash.com/photo-1551028719-00167b16eac5?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1591047139829-d91aecb6caea?auto=format&fit=crop&w=900&q=80",
    ],
    "watch": [
        "https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1546868871-7041f2a55e12?auto=format&fit=crop&w=900&q=80",
    ],
    "chair": [
        "https://images.unsplash.com/photo-1505843490538-5133c6c7d0e1?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1580480055273-228ff5388ef8?auto=format&fit=crop&w=900&q=80",
    ],
    "keyboard": [
        "https://images.unsplash.com/photo-1587829741301-dc798b83add3?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1595225476474-87563907a212?auto=format&fit=crop&w=900&q=80",
    ],
    "plant": [
        "https://images.unsplash.com/photo-1485955900006-10f4d324d411?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1459411552884-841db9b3cc2a?auto=format&fit=crop&w=900&q=80",
    ],
    "tutor": [
        "https://images.unsplash.com/photo-1434030216411-0b793f4b4173?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1523240795612-9a054b0db644?auto=format&fit=crop&w=900&q=80",
    ],
    "tent": [
        "https://images.unsplash.com/photo-1504280390367-361c6d9f38f4?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1478131143081-80f7f84ca84d?auto=format&fit=crop&w=900&q=80",
    ],
    "tools": [
        "https://images.unsplash.com/photo-1504148455328-c376907d081c?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1581147036324-c17ac41dfa6c?auto=format&fit=crop&w=900&q=80",
    ],
}


def seed_database():
  with app.app_context():
    db.create_all()

    test_users = [
        {
            "name": "Anastazja",
            "city": "Katowice",
            "lat": 50.2649,
            "lon": 19.0238,
            "interests": {
                "gitara": 5.0,
                "muzyka": 4.0,
                "strona": 4.5,
                "programowanie": 4.0,
                "fotografia": 3.5,
                "kawa": 3.0,
                "produkt": 2.0,
                "usługa": 2.0,
            },
        },
        {
            "name": "Bartek",
            "city": "Sosnowiec",
            "lat": 50.2863,
            "lon": 19.1041,
            "interests": {
                "rower": 5.0,
                "sport": 4.0,
                "monitor": 4.5,
                "elektronika": 3.5,
                "konsola": 4.0,
                "klawiatura": 3.0,
                "produkt": 2.0,
            },
        },
        {
            "name": "Celina",
            "city": "Gliwice",
            "lat": 50.2945,
            "lon": 18.6714,
            "interests": {
                "gitara": 5.0,
                "sluchawki": 4.5,
                "audio": 3.5,
                "ksiazka": 3.5,
                "fotel": 4.0,
                "rosliny": 2.5,
                "produkt": 2.0,
            },
        },
        {
            "name": "Damian",
            "city": "Chorzów",
            "lat": 50.2975,
            "lon": 18.9546,
            "interests": {
                "laptop": 5.0,
                "elektronika": 4.0,
                "kurtka": 3.5,
                "zegarek": 3.5,
                "narzedzia": 3.0,
                "produkt": 2.0,
            },
        },
        {
            "name": "Ewelina",
            "city": "Zabrze",
            "lat": 50.3249,
            "lon": 18.7857,
            "interests": {
                "korepetycje": 4.5,
                "angielski": 4.0,
                "fotografia": 4.5,
                "namiot": 3.5,
                "sport": 3.0,
                "usługa": 2.5,
            },
        },
        {
            "name": "Filip",
            "city": "Bytom",
            "lat": 50.3484,
            "lon": 18.9157,
            "interests": {
                "strona": 5.0,
                "webdev": 4.5,
                "ekspres": 4.0,
                "kawa": 4.0,
                "rower": 3.5,
                "usługa": 2.0,
            },
        },
    ]

    users_by_name = {}
    for u_data in test_users:
      user = db.session.scalar(
          db.select(User).where(db.func.lower(User.name) == u_data["name"].lower())
      )
      if not user:
        user = User(
            name=u_data["name"],
            city=u_data["city"],
            lat=u_data["lat"],
            lon=u_data["lon"],
            post_tags={},
            offer_types=[],
            interest_profile=u_data["interests"],
        )
        db.session.add(user)
        db.session.flush()
      else:
        merged = dict(user.interest_profile or {})
        merged.update(u_data["interests"])
        user.interest_profile = merged
      users_by_name[u_data["name"]] = user

    sample_posts = [
        # --- ANASTAZJA (5 ogłoszeń) ---
        {
            "seller": "Anastazja",
            "title": "Rower górski Kross Hexagon 29",
            "description": "Zadbany rower MTB na kołach 29 cali, hamulce tarczowe, świeżo po przeglądzie.",
            "offer_type": "produkt",
            "category": "sport",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 650,
            "ai_points": 680,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["rower", "sport", "mtb", "kross"],
            "photos": PHOTO_SETS["bike"],
        },
        {
            "seller": "Anastazja",
            "title": "Słuchawki bezprzewodowe Sony WH-1000XM4",
            "description": "Aktywna redukcja hałasu ANC, etui podróżne, bateria trzyma 28h.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 580,
            "ai_points": 600,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["sluchawki", "sony", "audio", "elektronika"],
            "photos": PHOTO_SETS["headphones"],
        },
        {
            "seller": "Anastazja",
            "title": "Ekspres ciśnieniowy DeLonghi Magnifica",
            "description": "Automatyczny ekspres z młynkiem i spieniaczem do mleka, odkamieniony.",
            "offer_type": "produkt",
            "category": "dom",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 720,
            "ai_points": 750,
            "features": ["odbior_osobisty"],
            "tags": ["ekspres", "kawa", "kuchnia", "dom"],
            "photos": PHOTO_SETS["coffee"],
        },
        {
            "seller": "Anastazja",
            "title": "Korepetycje z języka angielskiego Business (5h)",
            "description": "Konwersacje i przygotowanie do rozmów rekrutacyjnych w IT, online lub Katowice.",
            "offer_type": "usługa",
            "category": "edukacja",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 400,
            "ai_points": 400,
            "features": ["online", "elastyczne_godziny"],
            "tags": ["korepetycje", "angielski", "edukacja", "usługa"],
            "photos": PHOTO_SETS["tutor"],
        },
        {
            "seller": "Anastazja",
            "title": "Zestaw 3 dużych roślin domowych Monstera + Fikus",
            "description": "Zdrowe, ukorzenione rośliny w ceramicznych osłonkach, łatwe w pielęgnacji.",
            "offer_type": "produkt",
            "category": "dom",
            "exchange_modes": ["item_points", "free"],
            "user_points": 140,
            "ai_points": 150,
            "features": ["odbior_osobisty"],
            "tags": ["rosliny", "monstera", "dom", "dekoracje"],
            "photos": PHOTO_SETS["plant"],
        },

        # --- BARTEK (5 ogłoszeń) ---
        {
            "seller": "Bartek",
            "title": "Gitara akustyczna Yamaha F310 z pokrowcem",
            "description": "Świetne brzmienie, nowe struny D'Addario i gruby pokrowiec w zestawie.",
            "offer_type": "produkt",
            "category": "inne",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 620,
            "ai_points": 630,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["gitara", "muzyka", "instrument", "yamaha"],
            "photos": PHOTO_SETS["guitar"],
        },
        {
            "seller": "Bartek",
            "title": "Sesja zdjęciowa portretowa lub produktowa (2h)",
            "description": "Profesjonalna sesja w plenerze lub studio + 25 obrobionych zdjęć w pełnej rozdzielczości.",
            "offer_type": "usługa",
            "category": "inne",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 380,
            "ai_points": 400,
            "features": ["lokalnie", "szybka_realizacja"],
            "tags": ["fotografia", "zdjecia", "sesja", "usługa"],
            "photos": PHOTO_SETS["photo"],
        },
        {
            "seller": "Bartek",
            "title": "Skórzana kurtka ramoneska męska rozm. L",
            "description": "Naturalna skóra licowa, klasyczny krój, założona dosłownie kilka razy.",
            "offer_type": "produkt",
            "category": "ubrania",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 320,
            "ai_points": 340,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["kurtka", "skora", "ubrania", "moda"],
            "photos": PHOTO_SETS["jacket"],
        },
        {
            "seller": "Bartek",
            "title": "Aparat bezlusterkowy Sony A6000 + obiektyw 16-50mm",
            "description": "Komplet z baterią, ładowarką, paskiem i kartą SD 64GB, niski przebieg migawki.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 1150,
            "ai_points": 1200,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["aparat", "fotografia", "sony", "elektronika"],
            "photos": PHOTO_SETS["photo"],
        },
        {
            "seller": "Bartek",
            "title": "Namiot wyprawowy 3-osobowy wodoodporny",
            "description": "Lekki namiot trekkingowy z przedsionkiem, słup wody 4000 mm, użyty na 1 wyjeździe.",
            "offer_type": "produkt",
            "category": "sport",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 350,
            "ai_points": 360,
            "features": ["wysylka_mozliwa"],
            "tags": ["namiot", "camping", "trekking", "sport"],
            "photos": PHOTO_SETS["tent"],
        },

        # --- CELINA (5 ogłoszeń) ---
        {
            "seller": "Celina",
            "title": "Stworzenie nowoczesnej strony WWW / landing page",
            "description": "Zaprojektuję i wdrożę responsywną stronę internetową dla firmy lub portfolio.",
            "offer_type": "usługa",
            "category": "uslugi_it",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 650,
            "ai_points": 650,
            "features": ["online", "szybka_realizacja"],
            "tags": ["strona", "www", "programowanie", "webdev", "usługa"],
            "photos": PHOTO_SETS["webdev"],
        },
        {
            "seller": "Celina",
            "title": "Monitor Dell 27 cali QHD IPS 144Hz",
            "description": "Idealny do pracy i grania, regulacja wysokości pivot, kabel HDMI/DP w zestawie.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 640,
            "ai_points": 660,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["monitor", "dell", "elektronika", "biuro"],
            "photos": PHOTO_SETS["monitor"],
        },
        {
            "seller": "Celina",
            "title": "MacBook Air M1 8GB / 256GB Space Gray",
            "description": "Kondycja baterii 92%, oryginalna ładowarka i pudełko, brak rys.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 2200,
            "ai_points": 2250,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["laptop", "macbook", "apple", "elektronika"],
            "photos": PHOTO_SETS["laptop"],
        },
        {
            "seller": "Celina",
            "title": "Klawiatura mechaniczna Keychron K2 Wireless",
            "description": "Przełączniki Gateron Brown, podświetlenie RGB, układ Mac/Windows, USB-C + Bluetooth.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 280,
            "ai_points": 290,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["klawiatura", "keychron", "elektronika", "biuro"],
            "photos": PHOTO_SETS["keyboard"],
        },
        {
            "seller": "Celina",
            "title": "Audyt UX/UI i projekt makiety w Figma",
            "description": "Przeanalizuję Twoją aplikację lub sklep i przygotuję nowoczesny redesign w Figmie.",
            "offer_type": "usługa",
            "category": "uslugi_it",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 480,
            "ai_points": 500,
            "features": ["online"],
            "tags": ["ux", "ui", "figma", "projekt", "usługa"],
            "photos": PHOTO_SETS["webdev"],
        },

        # --- DAMIAN (5 ogłoszeń) ---
        {
            "seller": "Damian",
            "title": "Konsola Nintendo Switch Lite + Etui i 2 gry",
            "description": "W pełni sprawna, szkło hartowane na ekranie, oryginalna ładowarka.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 620,
            "ai_points": 640,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["konsola", "nintendo", "gry", "elektronika"],
            "photos": PHOTO_SETS["console"],
        },
        {
            "seller": "Damian",
            "title": "Zestaw książek fantasy Wiedźmin (8 tomów)",
            "description": "Kompletna saga Andrzeja Sapkowskiego w bardzo dobrym stanie.",
            "offer_type": "produkt",
            "category": "ksiazka",
            "exchange_modes": ["item_points", "free"],
            "user_points": 160,
            "ai_points": 175,
            "features": ["wysylka_mozliwa"],
            "tags": ["ksiazka", "wiedzmin", "fantasy", "czytanie"],
            "photos": PHOTO_SETS["books"],
        },
        {
            "seller": "Damian",
            "title": "Ergonomiczny fotel biurowy z siatką mesh",
            "description": "Regulowane podłokietniki 3D, podparcie lędźwiowe i zagłówek.",
            "offer_type": "produkt",
            "category": "dom",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 450,
            "ai_points": 470,
            "features": ["odbior_osobisty"],
            "tags": ["fotel", "biuro", "krzeslo", "dom"],
            "photos": PHOTO_SETS["chair"],
        },
        {
            "seller": "Damian",
            "title": "Wkrętarka akumulatorowa Bosch Professional 18V",
            "description": "W zestawie 2 akumulatory, szybka ładowarka i walizka systemowa L-BOXX.",
            "offer_type": "produkt",
            "category": "dom",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 420,
            "ai_points": 440,
            "features": ["odbior_osobisty"],
            "tags": ["narzedzia", "bosch", "wkretarka", "remont"],
            "photos": PHOTO_SETS["tools"],
        },
        {
            "seller": "Damian",
            "title": "Zegarek automatyczny Seiko 5 Sports",
            "description": "Klasyczny automat z przeszklonym deklem, bransoleta stalowa + pasek NATO.",
            "offer_type": "produkt",
            "category": "ubrania",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 540,
            "ai_points": 550,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["zegarek", "seiko", "dodatki", "moda"],
            "photos": PHOTO_SETS["watch"],
        },

        # --- EWELINA (5 ogłoszeń) ---
        {
            "seller": "Ewelina",
            "title": "Laptop Lenovo ThinkPad T14 i7 / 16GB / 512GB SSD",
            "description": "Biznesowy pancerny laptop, podświetlana klawiatura, Windows 11 Pro.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 1450,
            "ai_points": 1500,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["laptop", "thinkpad", "lenovo", "elektronika"],
            "photos": PHOTO_SETS["laptop"],
        },
        {
            "seller": "Ewelina",
            "title": "Gitara elektryczna Squier Stratocaster + wzmacniacz",
            "description": "Idealny zestaw na start lub do nagrań domowych, kabel i pasek w komplecie.",
            "offer_type": "produkt",
            "category": "inne",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 680,
            "ai_points": 700,
            "features": ["odbior_osobisty"],
            "tags": ["gitara", "elektryczna", "muzyka", "instrument"],
            "photos": PHOTO_SETS["guitar"],
        },
        {
            "seller": "Ewelina",
            "title": "Kolekcja książek o psychologii i produktywności (6 szt.)",
            "description": "Atomowe nawyki, Pułapki myślenia, Praca głęboka i inne bestsellery.",
            "offer_type": "produkt",
            "category": "ksiazka",
            "exchange_modes": ["item_points", "free"],
            "user_points": 130,
            "ai_points": 140,
            "features": ["wysylka_mozliwa"],
            "tags": ["ksiazka", "rozwoj", "psychologia", "czytanie"],
            "photos": PHOTO_SETS["books"],
        },
        {
            "seller": "Ewelina",
            "title": "Tłumaczenia techniczne i biznesowe PL <-> EN",
            "description": "Szybkie i precyzyjne tłumaczenia dokumentów, stron WWW i prezentacji (do 15 stron).",
            "offer_type": "usługa",
            "category": "edukacja",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 300,
            "ai_points": 300,
            "features": ["online", "szybka_realizacja"],
            "tags": ["tlumaczenia", "angielski", "biznes", "usługa"],
            "photos": PHOTO_SETS["tutor"],
        },
        {
            "seller": "Ewelina",
            "title": "Smartwatch Garmin Forerunner 245 Music",
            "description": "Zegarek biegowy z GPS, pomiarem tętna i odtwarzaczem muzyki offline.",
            "offer_type": "produkt",
            "category": "sport",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 520,
            "ai_points": 540,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["zegarek", "garmin", "bieganie", "sport"],
            "photos": PHOTO_SETS["watch"],
        },

        # --- FILIP (5 ogłoszeń) ---
        {
            "seller": "Filip",
            "title": "Korepetycje z programowania Python i SQL (4h)",
            "description": "Pomoc w projektach, podstawy backendu we Flasku i bazy danych od zera.",
            "offer_type": "usługa",
            "category": "uslugi_it",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 360,
            "ai_points": 360,
            "features": ["online", "elastyczne_godziny"],
            "tags": ["programowanie", "python", "korepetycje", "it", "usługa"],
            "photos": PHOTO_SETS["webdev"],
        },
        {
            "seller": "Filip",
            "title": "Rower szosowy Triban RC 500 rozmiar M",
            "description": "Lekka aluminiowa rama z karbonowym widelcem, osprzęt Shimano Sora.",
            "offer_type": "produkt",
            "category": "sport",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 1250,
            "ai_points": 1300,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["rower", "szosa", "sport", "kolarstwo"],
            "photos": PHOTO_SETS["bike"],
        },
        {
            "seller": "Filip",
            "title": "Konsola PlayStation 5 Digital + 2 pady DualSense",
            "description": "Stan bardzo dobry, cicha praca, pełne okablowanie i podstawka.",
            "offer_type": "produkt",
            "category": "elektronika",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 1550,
            "ai_points": 1600,
            "features": ["stan_idealny", "odbior_osobisty"],
            "tags": ["konsola", "ps5", "playstation", "gry", "elektronika"],
            "photos": PHOTO_SETS["console"],
        },
        {
            "seller": "Filip",
            "title": "Młynek żarnowy do kawy Baratza Encore",
            "description": "40 stopni mielenia od espresso po przelew, idealny dla fanów kawy specialty.",
            "offer_type": "produkt",
            "category": "dom",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 390,
            "ai_points": 410,
            "features": ["stan_idealny", "wysylka_mozliwa"],
            "tags": ["kawa", "mlynek", "barista", "dom"],
            "photos": PHOTO_SETS["coffee"],
        },
        {
            "seller": "Filip",
            "title": "Montaż mebli i drobne naprawy domowe (3h)",
            "description": "Składanie szaf, wieszanie półek, regulacja drzwi i drobne prace złotej rączki.",
            "offer_type": "usługa",
            "category": "dom",
            "exchange_modes": ["item_points", "direct_barter"],
            "user_points": 270,
            "ai_points": 270,
            "features": ["lokalnie"],
            "tags": ["montaz", "naprawa", "narzedzia", "dom", "usługa"],
            "photos": PHOTO_SETS["tools"],
        },
    ]

    added = 0
    updated_photos = 0
    for p_data in sample_posts:
      seller = users_by_name[p_data["seller"]]
      existing = db.session.scalar(
          db.select(Post).where(
              Post.seller_id == seller.id,
              Post.title == p_data["title"],
              Post.status == "active",
          )
      )
      if existing:
        if not existing.image_urls and p_data.get("photos"):
          existing.image_urls = list(p_data["photos"])
          updated_photos += 1
        continue

      post = Post(
          seller=seller,
          title=p_data["title"],
          description=p_data["description"],
          offer_type=p_data["offer_type"],
          category=p_data["category"],
          exchange_modes=p_data["exchange_modes"],
          user_points=p_data["user_points"],
          ai_points=p_data["ai_points"],
          features=p_data["features"],
          tags=p_data["tags"],
          image_urls=list(p_data.get("photos", [])),
          city=seller.city,
          lat=seller.lat,
          lon=seller.lon,
          status="active",
      )
      db.session.add(post)
      added += 1

    db.session.flush()
    for user in users_by_name.values():
      sync_user_aggregates(user)

    db.session.commit()

    setup_elasticsearch_indices()
    reindex_all_from_db()
    print(
        f"Gotowe! Dodano {added} nowych ogłoszeń (łącznie 30 w puli), "
        f"uzupełniono zdjęcia w {updated_photos} istniejących i zsynchronizowano Elasticsearch."
    )


if __name__ == "__main__":
  seed_database()
