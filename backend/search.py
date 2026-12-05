from collections import Counter
import json
import os
import re
import urllib.error
import urllib.request
from config import Config
from extensions import db, es
from geopy.exc import GeocoderServiceError, GeocoderTimedOut
from geopy.geocoders import Nominatim
from models import Post, User

geolocator = Nominatim(user_agent="Binnedit")


def normalize_offer_type(raw_type: str | None) -> str:
  """Ujednolica typ oferty do jednej z dwóch wartości: 'produkt' lub 'usługa'."""
  val = (raw_type or "produkt").lower().strip()
  if val in {"usługa", "usluga", "service", "services"}:
    return "usługa"
  return "produkt"


def normalize_tags(raw_tags: list[str]) -> list[str]:
  cleaned = {
      tag.lower().strip().lstrip("#") for tag in raw_tags if tag.strip()
  }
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


def _fallback_estimate_points(
    title: str,
    description: str,
    offer_type: str,
    category: str,
    features: list[str],
) -> int:
  """Realistyczny fallback heurystyczny (1 pkt = 1 PLN), gdy API Gemini jest niedostępne."""
  text = f"{title} {description}".lower()

  nonsense_markers = [
      "gratulacje",
      "milion punktów",
      "intronizacja",
      "woda święcona",
      "głowę stanu",
      "test",
      "asdf",
      "qwerty",
  ]
  if any(marker in text for marker in nonsense_markers) or len(title.strip()) < 4:
    return 5

  category_bases = {
      "ksiazka": 25,
      "ubrania": 65,
      "edukacja": 80,
      "elektronika": 280,
      "uslugi_it": 220,
      "inne": 65 if offer_type == "usługa" else 45,
  }
  points = category_bases.get(category, 60)

  hours_match = re.search(r"(\d+)\s*(?:h\b|godz)", text)
  if offer_type == "usługa" and hours_match:
    hours = min(int(hours_match.group(1)), 40)
    points = max(points, hours * 80)

  high_value_kw = {
      "laptop": 900,
      "macbook": 1800,
      "iphone": 1000,
      "smartfon": 500,
      "telefon": 450,
      "rower": 650,
      "konsola": 600,
      "ps5": 1100,
      "strona www": 500,
      "aplikacja mobilna": 800,
      "remont": 600,
      "samochód": 500,
  }
  mid_value_kw = {
      "kurtka": 110,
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
    points = int(points * 1.15)
  if "wysylka_mozliwa" in features or "online" in features:
    points += 10

  points += min(len(description.strip()) // 20, 30)
  return max(5, round(points / 5) * 5)


def estimate_ai_points(
    title: str,
    description: str,
    offer_type: str,
    category: str,
    features: list[str],
) -> int:
  """Wycenia ogłoszenie w punktach (1 pkt = 1 PLN) przez Gemini 3.5 Flash-Lite

  z realistycznym fallbackiem cenowym dla rynku polskiego.
  """
  api_key = getattr(Config, "GEMINI_API_KEY", None) or os.getenv("GEMINI_API_KEY")

  if not api_key:
    print("[AI WYCENA] Brak GEMINI_API_KEY — używam wyceny awaryjnej.")
    return _fallback_estimate_points(
        title, description, offer_type, category, features
    )

  prompt = (
      "Jesteś rzeczoznawcą na polskiej platformie barterowej. "
      "Oszacuj realistyczną wartość rynkową ogłoszenia w punktach, gdzie 1 pkt = 1 PLN w Polsce.\n"
      "Punkty odniesienia (realne ceny w PLN):\n"
      "- Żarty, memy, absurdalne ogłoszenia bez realnej wartości rynkowej (np. 'Intronizacja na króla', "
      "'Gratulacje użytkowniku', 'Milion punktów', 'Woda święcona od Makłowicza'): 1–10 pkt\n"
      "- Książki, drobne akcesoria, zwykłe koszulki: 15–60 pkt\n"
      "- Markowa odzież, kurtki, buty, mały sprzęt: 80–400 pkt\n"
      "- Elektronika (smartfony, laptopy, konsole), rowery, meble: 250–3500 pkt\n"
      "- Proste usługi i korepetycje: 60–150 pkt za 1h (pomnóż przez liczbę godzin, jeśli podano w opisie)\n"
      "- Usługi specjalistyczne (grafika, strony WWW, IT, sesja foto, naprawy): 200–2500 pkt\n\n"
      f"Rodzaj: {offer_type}\n"
      f"Kategoria: {category}\n"
      f"Tytuł: {title}\n"
      f"Opis: {description or 'brak'}\n"
      f"Cechy: {', '.join(features) if features else 'brak'}\n\n"
      "Zwróć WYŁĄCZNIE poprawny obiekt JSON w formacie: {\"points\": 75}"
  )

  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/"
      f"gemini-3.5-flash-lite:generateContent?key={api_key}"
  )
  payload = {
      "contents": [{"parts": [{"text": prompt}]}],
      "generationConfig": {
          "temperature": 0.2,
          "responseMimeType": "application/json",
      },
  }

  try:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
      body = json.loads(resp.read().decode("utf-8"))

    raw_text = body["candidates"][0]["content"]["parts"][0]["text"].strip()
    if raw_text.startswith("```"):
      raw_text = re.sub(
          r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL
      )
    parsed = json.loads(raw_text)
    points = int(round(float(parsed["points"])))
    print(f"[AI WYCENA] Gemini dla '{title}' -> {points} pkt")
    return max(1, min(points, 50000))

  except urllib.error.HTTPError as exc:
    err_body = exc.read().decode("utf-8", errors="ignore")
    print(f"[AI WYCENA] Błąd HTTP {exc.code} z Gemini: {err_body}")
  except Exception as exc:
    print(f"[AI WYCENA] Błąd połączenia z Gemini ({exc}) — używam fallbacku.")

  return _fallback_estimate_points(
      title, description, offer_type, category, features
  )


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

  for idx in (Config.POSTS_INDEX, Config.USERS_INDEX):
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

  if not es.indices.exists(index=Config.POSTS_INDEX):
    es.indices.create(
        index=Config.POSTS_INDEX,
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
                "image_urls": {"type": "keyword", "index": False},
                "city": {"type": "keyword"},
                "location": {"type": "geo_point"},
                "created_at": {"type": "date"},
            }
        },
    )

  if not es.indices.exists(index=Config.USERS_INDEX):
    es.indices.create(
        index=Config.USERS_INDEX,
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


def get_city_coordinates(city: str) -> tuple[float, float] | None:
  try:
    location = geolocator.geocode(city.strip(), timeout=5)
    if location:
      return (location.latitude, location.longitude)
    return None
  except (GeocoderTimedOut, GeocoderServiceError):
    return None


def sync_documents_to_es(user: User, post: Post | None = None) -> None:
  """Aktualizuje profil użytkownika oraz opcjonalnie konkretne ogłoszenie w Elasticsearch."""
  expanded_tags = []
  for tag, count in (user.post_tags or {}).items():
    expanded_tags.extend([tag] * count)

  es.index(
      index=Config.USERS_INDEX,
      id=str(user.id),
      document={
          "user_id": user.id,
          "name": user.name,
          "city": user.city,
          "location": {"lat": user.lat, "lon": user.lon},
          "offer_types": user.offer_types or [],
          "tags_text": " ".join(expanded_tags),
      },
      refresh=True,
  )

  if post is not None:
    if post.status != "active":
      try:
        es.delete(
            index=Config.POSTS_INDEX, id=str(post.id), refresh=True
        )
      except Exception:
        pass
    else:
      es.index(
          index=Config.POSTS_INDEX,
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
              "image_urls": post.image_urls or [],
              "city": post.city,
              "location": {"lat": post.lat, "lon": post.lon},
              "created_at": post.created_at.isoformat(),
          },
          refresh=True,
      )


def reindex_all_from_db() -> None:
  """Synchronizuje istniejących użytkowników i aktywne posty z SQLite do Elasticsearch."""
  for idx in (Config.POSTS_INDEX, Config.USERS_INDEX):
    if es.indices.exists(index=idx):
      es.delete_by_query(
          index=idx, query={"match_all": {}}, refresh=True
      )

  users = db.session.scalars(db.select(User)).all()
  for u in users:
    sync_user_aggregates(u)
    sync_documents_to_es(u)
    for p in u.posts:
      if p.status == "active":
        sync_documents_to_es(u, p)


def execute_search(
    current_user: User,
    target: str = "posts",
    query_text: str = "",
    offer_type: str | None = None,
    category: str = "",
    exchange_mode: str = "",
    min_points: int | None = None,
    max_points: int | None = None,
    radius_km: float = 50.0,
) -> list[dict]:
  """Wykonuje zapytanie wyszukujące ogłoszenia lub użytkowników w Elasticsearch."""
  profile = current_user.interest_profile or {}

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
        for tag, weight in profile.items()
    ]

    res = es.search(
        index=Config.USERS_INDEX,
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
    return [
        {
            "user_id": h["_source"]["user_id"],
            "name": h["_source"]["name"],
            "city": h["_source"]["city"],
            "offer_types": h["_source"]["offer_types"],
            "score": (
                round(h["_score"], 2) if h.get("_score") is not None else 0.0
            ),
            "distance_km": round(h["sort"][1], 1),
        }
        for h in res["hits"]["hits"]
    ]

  # Wariant domyślny: wyszukiwanie ogłoszeń (posts)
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
      for tag, weight in profile.items()
  ]

  res = es.search(
      index=Config.POSTS_INDEX,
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

  hits = res["hits"]["hits"]
  hit_ids = [h["_source"]["post_id"] for h in hits]
  active_ids = set(
      db.session.scalars(
          db.select(Post.id).where(
              Post.id.in_(hit_ids), Post.status == "active"
          )
      ).all()
  )

  return [
      {
          "id": h["_source"]["post_id"],
          "post_id": h["_source"]["post_id"],
          "seller_name": h["_source"]["seller_name"],
          "title": h["_source"]["title"],
          "description": h["_source"].get("description", ""),
          "offer_type": h["_source"]["offer_type"],
          "category": h["_source"]["category"],
          "exchange_modes": h["_source"]["exchange_modes"],
          "features": h["_source"]["features"],
          "user_points": h["_source"]["user_points"],
          "ai_points": h["_source"]["ai_points"],
          "image_urls": h["_source"].get("image_urls", []),
          "city": h["_source"]["city"],
          "distance_km": round(h["sort"][1], 1),
          "score": (
              round(h["_score"], 2) if h.get("_score") is not None else 0.0
          ),
      }
      for h in hits
      if h["_source"]["post_id"] in active_ids
  ]
