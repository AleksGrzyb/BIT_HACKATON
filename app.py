from collections import Counter
from datetime import datetime, timezone
import os
import re

from elasticsearch import Elasticsearch
from flask import Flask, jsonify, render_template, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///barter_mvp.db"
db.init_app(app)

es = Elasticsearch(
    os.getenv("ELASTICSEARCH_URL", "http://localhost:9200"),
    basic_auth=(
        os.getenv("ELASTIC_USER", "elastic"),
        os.getenv("ELASTIC_PASSWORD", "3StJweU5"),
    ),
)

POSTS_INDEX = "posts_search"
USERS_INDEX = "users_search"


# --- MODELE BAZY DANYCH ---


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    city: Mapped[str] = mapped_column(String(80), default="Katowice")
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)

    # Agregaty aktywnych ogłoszeń użytkownika (tagi + "produkt"/"usługa")
    post_tags: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    offer_types: Mapped[list[str]] = mapped_column(JSON, default=list)

    # Historia zainteresowań kupującego: {"kurtka": 4.0, "usługa": 6.0}
    interest_profile: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)

    posts: Mapped[list["Post"]] = relationship(
        back_populates="seller", cascade="all, delete-orphan"
    )


class Post(db.Model):
    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)

    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")

    # Rozróżnienie: "produkt" | "usługa"
    offer_type: Mapped[str] = mapped_column(String(20), default="produkt", index=True)
    category: Mapped[str] = mapped_column(String(50), default="inne", index=True)

    # Wielokrotny wybór formy wymiany: ["free", "service", "item_points"]
    exchange_modes: Mapped[list[str]] = mapped_column(JSON, default=list)

    # Obie wyceny punktowe wyświetlane obok siebie
    user_points: Mapped[int] = mapped_column(Integer, default=0)
    ai_points: Mapped[int] = mapped_column(Integer, default=0)

    features: Mapped[list[str]] = mapped_column(JSON, default=list)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    image_urls: Mapped[list[str]] = mapped_column(JSON, default=list)

    city: Mapped[str] = mapped_column(String(80), default="Katowice")
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)

    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(timezone.utc)
    )

    seller: Mapped["User"] = relationship(back_populates="posts")


# --- NORMALIZACJA, WYCENA AI I SYNCHRONIZACJA ---


def normalize_offer_type(raw_type: str | None) -> str:
    """Ujednolica typ oferty do jednej z dwóch wartości: 'produkt' lub 'usługa'."""
    val = (raw_type or "produkt").lower().strip()
    if val in {"usługa", "usluga", "service", "services"}:
        return "usługa"
    return "produkt"


def normalize_tags(raw_tags: list[str]) -> list[str]:
    cleaned = {tag.lower().strip().lstrip("#") for tag in raw_tags if tag.strip()}
    return sorted(cleaned)


def sync_user_aggregates(user: User) -> None:
    """Przelicza tagi użytkownika oraz typy jego aktywnych ofert (produkt / usługa)."""
    tag_counter = Counter()
    active_types = set()

    for post in user.posts:
        if post.status == "active":
            tag_counter.update(post.tags)
            tag_counter[post.offer_type] += 1
            active_types.add(post.offer_type)

    user.post_tags = dict(tag_counter)
    user.offer_types = sorted(active_types)


def estimate_ai_points(
    title: str,
    description: str,
    offer_type: str,
    category: str,
    features: list[str],
) -> int:
    """Wycenia ogłoszenie w punktach (1 pkt = 1 PLN) przez Gemini API
    z realistycznym fallbackiem cenowym dla rynku polskiego.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        try:
            from google import genai
            from pydantic import BaseModel

            class Valuation(BaseModel):
                points: int

            client = genai.Client(api_key=api_key)
            prompt = (
                "Jesteś rzeczoznawcą na polskiej platformie barterowej. "
                "Oszacuj realistyczną wartość rynkową ogłoszenia w punktach, gdzie 1 pkt = 1 PLN w Polsce.\n"
                "Punkty odniesienia (realne ceny w PLN):\n"
                "- Książki, drobne akcesoria, zwykłe koszulki: 15–60 pkt\n"
                "- Markowa odzież, kurtki, buty, mały sprzęt: 80–400 pkt\n"
                "- Elektronika (smartfony, laptopy, konsole), rowery, meble: 250–3500 pkt\n"
                "- Proste usługi i korepetycje: 60–150 pkt za 1h (pomnóż przez liczbę godzin, jeśli podano w opisie)\n"
                "- Usługi specjalistyczne (grafika, strony WWW, IT, sesja foto, naprawy): 200–2500 pkt\n\n"
                f"Rodzaj: {offer_type}\n"
                f"Kategoria: {category}\n"
                f"Tytuł: {title}\n"
                f"Opis: {description}\n"
                f"Cechy: {', '.join(features) if features else 'brak'}\n"
                "Zwróć konkretną, realistyczną liczbę punktów adekwatną do cen usług i towarów w Polsce."
            )
            res = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": Valuation,
                    "temperature": 0.2,
                },
            )
            return max(5, Valuation.model_validate_json(res.text).points)
        except Exception:
            pass

    # --- Fallback heurystyczny (gdy brak klucza GEMINI_API_KEY) ---
    text = f"{title} {description}".lower()

    category_bases = {
        "ksiazka": 25,
        "ubrania": 75,
        "edukacja": 80,
        "elektronika": 300,
        "uslugi_it": 250,
        "inne": 65 if offer_type == "usługa" else 45,
    }
    points = category_bases.get(category, 60)

    # Wykrywanie liczby godzin dla usług (np. "2h", "3 godz", "4 godziny")
    hours_match = re.search(r"(\d+)\s*(?:h\b|godz)", text)
    if offer_type == "usługa" and hours_match:
        hours = min(int(hours_match.group(1)), 40)
        points = max(points, hours * 80)

    # Słowa kluczowe skalujące wycenę do realnych stawek w PLN
    high_value_kw = {
        "laptop": 900,
        "macbook": 1800,
        "iphone": 1000,
        "smartfon": 500,
        "telefon": 450,
        "rower": 650,
        "konsola": 600,
        "ps5": 1100,
        "strona": 500,
        "aplikacj": 800,
        "remont": 600,
        "samoch": 500,
        "auto": 400,
    }
    mid_value_kw = {
        "kurtk": 110,
        "skór": 90,
        "płaszcz": 120,
        "buty": 80,
        "sesj": 180,
        "logo": 200,
        "napraw": 140,
        "montaż": 130,
        "gitar": 220,
        "zegarek": 180,
        "vintage": 40,
    }

    for kw, val in high_value_kw.items():
        if kw in text:
            points += val
    for kw, val in mid_value_kw.items():
        if kw in text:
            points += val

    if "stan_idealny" in features:
        points = int(points * 1.2)
    if "wysylka_mozliwa" in features or "online" in features:
        points += 15

    points += min(len(description) // 15, 40)

    # Zaokrąglenie do pełnych piątek (np. 165, 395, 1200)
    return max(10, round(points / 5) * 5)


# --- INDEKSY ELASTICSEARCH ---


def setup_elasticsearch_indices() -> None:
    polish_settings = {
        "analysis": {
            "analyzer": {
                "polish_barter": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "polish_stem", "asciifolding"],
                }
            }
        }
    }

    # Usuń stare indeksy, jeśli powstały bez poprawnego pola geo_point
    for idx in (POSTS_INDEX, USERS_INDEX):
        if es.indices.exists(index=idx):
            mapping = es.indices.get_mapping(index=idx)
            loc_type = (
                mapping.get(idx, {})
                .get("mappings", {})
                .get("properties", {})
                .get("location", {})
                .get("type")
            )
            if loc_type != "geo_point":
                es.indices.delete(index=idx)

    if not es.indices.exists(index=POSTS_INDEX):
        es.indices.create(
            index=POSTS_INDEX,
            settings=polish_settings,
            mappings={
                "properties": {
                    "post_id": {"type": "integer"},
                    "seller_id": {"type": "integer"},
                    "seller_name": {"type": "keyword"},
                    "title": {"type": "text", "analyzer": "polish_barter"},
                    "description": {"type": "text", "analyzer": "polish_barter"},
                    "tags": {"type": "text", "analyzer": "polish_barter"},
                    "offer_type": {"type": "keyword"},
                    "category": {"type": "keyword"},
                    "exchange_modes": {"type": "keyword"},
                    "features": {"type": "keyword"},
                    "user_points": {"type": "integer"},
                    "ai_points": {"type": "integer"},
                    "city": {"type": "keyword"},
                    "location": {"type": "geo_point"},
                    "created_at": {"type": "date"},
                }
            },
        )

    if not es.indices.exists(index=USERS_INDEX):
        es.indices.create(
            index=USERS_INDEX,
            settings=polish_settings,
            mappings={
                "properties": {
                    "user_id": {"type": "integer"},
                    "name": {"type": "keyword"},
                    "city": {"type": "keyword"},
                    "location": {"type": "geo_point"},
                    "offer_types": {"type": "keyword"},
                    "tags_text": {"type": "text", "analyzer": "polish_barter"},
                }
            },
        )


def sync_documents_to_es(user: User, post: Post | None = None) -> None:
    """Aktualizuje profil użytkownika oraz opcjonalnie konkretne ogłoszenie w Elasticsearch."""
    expanded_tags = []
    for tag, count in (user.post_tags or {}).items():
        expanded_tags.extend([tag] * count)

    es.index(
        index=USERS_INDEX,
        id=str(user.id),
        document={
            "user_id": user.id,
            "name": user.name,
            "city": user.city,
            "location": {"lat": user.lat, "lon": user.lon},
            "offer_types": user.offer_types or [],
            "tags_text": " ".join(expanded_tags),
        },
        refresh="wait_for",
    )

    if post is not None:
        if post.status != "active":
            try:
                es.delete(index=POSTS_INDEX, id=str(post.id), refresh="wait_for")
            except Exception:
                pass
        else:
            es.index(
                index=POSTS_INDEX,
                id=str(post.id),
                document={
                    "post_id": post.id,
                    "seller_id": user.id,
                    "seller_name": user.name,
                    "title": post.title,
                    "description": post.description,
                    "tags": " ".join(post.tags + [post.offer_type]),
                    "offer_type": post.offer_type,
                    "category": post.category,
                    "exchange_modes": post.exchange_modes,
                    "features": post.features,
                    "user_points": post.user_points,
                    "ai_points": post.ai_points,
                    "city": post.city,
                    "location": {"lat": post.lat, "lon": post.lon},
                    "created_at": post.created_at.isoformat(),
                },
                refresh="wait_for",
            )


def reindex_all_from_db() -> None:
    """Synchronizuje istniejących użytkowników i aktywne posty z SQLite do Elasticsearch."""
    users = db.session.scalars(db.select(User)).all()
    for u in users:
        sync_user_aggregates(u)
        sync_documents_to_es(u)
        for p in u.posts:
            if p.status == "active":
                sync_documents_to_es(u, p)


# --- ENDPOINTY FLASK ---


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/users", methods=["GET"])
def list_users():
    users = db.session.scalars(db.select(User)).all()
    return jsonify([
        {
            "id": u.id,
            "name": u.name,
            "city": u.city,
            "offer_types": u.offer_types,
            "post_tags": u.post_tags,
        }
        for u in users
    ])


@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json()
    user = User(
        name=data["name"],
        city=data.get("city", "Katowice"),
        lat=float(data["lat"]),
        lon=float(data["lon"]),
        post_tags={},
        offer_types=[],
        interest_profile={},
    )
    db.session.add(user)
    db.session.commit()
    sync_documents_to_es(user)
    return jsonify({"id": user.id, "name": user.name, "city": user.city}), 201


@app.route("/estimate-points", methods=["POST"])
def preview_ai_valuation():
    """Endpoint pomocniczy do podglądu wyceny AI przed dodaniem ogłoszenia."""
    data = request.get_json()
    offer_type = normalize_offer_type(data.get("offer_type"))
    points = estimate_ai_points(
        title=data.get("title", ""),
        description=data.get("description", ""),
        offer_type=offer_type,
        category=data.get("category", "inne"),
        features=data.get("features", []),
    )
    return jsonify({"ai_points": points, "offer_type": offer_type})


@app.route("/users/<int:user_id>/posts", methods=["POST"])
def create_post(user_id: int):
    user = db.get_or_404(User, user_id)
    data = request.get_json()

    offer_type = normalize_offer_type(data.get("offer_type"))
    category = data.get("category", "inne").lower().strip()
    features = normalize_tags(data.get("features", []))
    tags = normalize_tags(data.get("tags", []))
    exchange_modes = data.get("exchange_modes") or ["item_points"]

    user_points = 0 if "free" in exchange_modes else int(data.get("user_points", 0))
    raw_ai_points = data.get("ai_points")
    ai_points = (
        int(raw_ai_points)
        if raw_ai_points is not None and str(raw_ai_points).strip() != ""
        else estimate_ai_points(
            data["title"],
            data.get("description", ""),
            offer_type,
            category,
            features,
        )
    )

    new_post = Post(
        seller=user,
        title=data["title"],
        description=data.get("description", ""),
        offer_type=offer_type,
        category=category,
        exchange_modes=exchange_modes,
        user_points=user_points,
        ai_points=ai_points,
        features=features,
        tags=tags,
        image_urls=data.get("image_urls", []),
        city=data.get("city", user.city),
        lat=float(data.get("lat", user.lat)),
        lon=float(data.get("lon", user.lon)),
        status="active",
    )
    db.session.add(new_post)
    sync_user_aggregates(user)
    db.session.commit()
    sync_documents_to_es(user, new_post)

    return (
        jsonify({
            "id": new_post.id,
            "title": new_post.title,
            "offer_type": new_post.offer_type,
            "category": new_post.category,
            "user_points": new_post.user_points,
            "ai_points": new_post.ai_points,
            "exchange_modes": new_post.exchange_modes,
            "tags": new_post.tags,
            "user_offer_types": user.offer_types,
        }),
        201,
    )


@app.route("/posts/<int:post_id>/completed", methods=["PATCH"])
def mark_post_completed(post_id: int):
    """Oznacza barter jako sfinalizowany i usuwa ofertę z aktywnego indeksu."""
    post = db.get_or_404(Post, post_id)
    post.status = "completed"
    sync_user_aggregates(post.seller)
    db.session.commit()
    sync_documents_to_es(post.seller, post)
    return jsonify({
        "post_id": post.id,
        "status": "completed",
        "user_post_tags": post.seller.post_tags,
    })


@app.route("/search", methods=["GET"])
def search():
    user_id = request.args.get("user_id", type=int)
    target = request.args.get("target", default="posts", type=str)
    query_text = request.args.get("q", default="", type=str).strip()
    raw_offer_type = request.args.get("offer_type", default="", type=str).strip()
    category = request.args.get("category", default="", type=str).strip().lower()
    exchange_mode = request.args.get("exchange_mode", default="", type=str).strip()
    min_points = request.args.get("min_points", type=int)
    max_points = request.args.get("max_points", type=int)
    radius_km = request.args.get("radius", default=50.0, type=float)

    current_user = db.get_or_404(User, user_id)
    offer_type = normalize_offer_type(raw_offer_type) if raw_offer_type else None

    # Aktualizacja profilu zainteresowań kupującego (słowa z zapytania + filtr produkt/usługa)
    updated_profile = dict(current_user.interest_profile or {})
    if query_text:
        for word in normalize_tags(query_text.split()):
            updated_profile[word] = round(updated_profile.get(word, 0.0) + 2.0, 2)
    if offer_type:
        updated_profile[offer_type] = round(
            updated_profile.get(offer_type, 0.0) + 1.5, 2
        )
    if query_text or offer_type:
        current_user.interest_profile = updated_profile
        db.session.commit()

    # --- WARIANT A: Wyszukiwanie użytkowników ---
    if target == "users":
        filters = [
            {
                "geo_distance": {
                    "distance": f"{radius_km}km",
                    "location": {
                        "lat": current_user.lat,
                        "lon": current_user.lon,
                    },
                }
            }
        ]
        if offer_type:
            filters.append({"term": {"offer_types": offer_type}})

        must_clauses = (
            [{"match": {"tags_text": {"query": query_text, "boost": 5.0}}}]
            if query_text
            else []
        )
        should_clauses = [
            {"match": {"tags_text": {"query": tag, "boost": weight * 0.4}}}
            for tag, weight in updated_profile.items()
        ]

        res = es.search(
            index=USERS_INDEX,
            query={
                "bool": {
                    "must": must_clauses,
                    "should": should_clauses,
                    "must_not": [{"term": {"user_id": current_user.id}}],
                    "filter": filters,
                }
            },
            sort=[
                "_score",
                {
                    "_geo_distance": {
                        "location": {
                            "lat": current_user.lat,
                            "lon": current_user.lon,
                        },
                        "order": "asc",
                        "unit": "km",
                    }
                },
            ],
        )
        return jsonify([
            {
                "user_id": h["_source"]["user_id"],
                "name": h["_source"]["name"],
                "city": h["_source"]["city"],
                "offer_types": h["_source"]["offer_types"],
                "score": round(h["_score"], 2) if h.get("_score") is not None else 0.0,
                "distance_km": round(h["sort"][1], 1),
            }
            for h in res["hits"]["hits"]
        ])

    # --- WARIANT B: Wyszukiwanie ogłoszeń barterowych (domyślny) ---
    filters = [
        {
            "geo_distance": {
                "distance": f"{radius_km}km",
                "location": {"lat": current_user.lat, "lon": current_user.lon},
            }
        }
    ]
    if offer_type:
        filters.append({"term": {"offer_type": offer_type}})
    if category:
        filters.append({"term": {"category": category}})
    if exchange_mode:
        filters.append({"term": {"exchange_modes": exchange_mode}})
    if min_points is not None or max_points is not None:
        rng = {}
        if min_points is not None:
            rng["gte"] = min_points
        if max_points is not None:
            rng["lte"] = max_points
        filters.append({"range": {"user_points": rng}})

    must_clauses = (
        [
            {
                "multi_match": {
                    "query": query_text,
                    "fields": ["title^3", "tags^2", "description"],
                }
            }
        ]
        if query_text
        else []
    )
    should_clauses = [
        {
            "multi_match": {
                "query": tag,
                "fields": ["title^2", "tags^2"],
                "boost": weight * 0.4,
            }
        }
        for tag, weight in updated_profile.items()
    ]

    res = es.search(
        index=POSTS_INDEX,
        query={
            "bool": {
                "must": must_clauses,
                "should": should_clauses,
                "must_not": [{"term": {"seller_id": current_user.id}}],
                "filter": filters,
            }
        },
        sort=[
            "_score",
            {
                "_geo_distance": {
                    "location": {
                        "lat": current_user.lat,
                        "lon": current_user.lon,
                    },
                    "order": "asc",
                    "unit": "km",
                }
            },
            {"created_at": {"order": "desc"}},
        ],
    )

    return jsonify([
        {
            "post_id": h["_source"]["post_id"],
            "seller_name": h["_source"]["seller_name"],
            "title": h["_source"]["title"],
            "offer_type": h["_source"]["offer_type"],
            "category": h["_source"]["category"],
            "exchange_modes": h["_source"]["exchange_modes"],
            "features": h["_source"]["features"],
            "user_points": h["_source"]["user_points"],
            "ai_points": h["_source"]["ai_points"],
            "city": h["_source"]["city"],
            "distance_km": round(h["sort"][1], 1),
            "score": round(h["_score"], 2) if h.get("_score") is not None else 0.0,
        }
        for h in res["hits"]["hits"]
    ])


with app.app_context():
    db.create_all()
    try:
        setup_elasticsearch_indices()
        reindex_all_from_db()
    except Exception as e:
        print(f"[UWAGA] Nie udało się połączyć z Elasticsearch przy starcie: {e}")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
