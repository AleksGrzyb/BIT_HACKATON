from collections import Counter
from datetime import datetime, timezone
import os

from elasticsearch import Elasticsearch
from flask import Flask, jsonify, render_template, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
  pass


db = SQLAlchemy(model_class=Base)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///vinted_mvp.db"
db.init_app(app)

es = Elasticsearch(os.getenv("ELASTICSEARCH_URL", "http://localhost:9200"))
INDEX_NAME = "users_search"


# --- MODELE BAZY DANYCH ---


class User(db.Model):
  _tablename_ = "users"

  id: Mapped[int] = mapped_column(primary_key=True)
  name: Mapped[str] = mapped_column(String(100))
  lat: Mapped[float] = mapped_column(Float)
  lon: Mapped[float] = mapped_column(Float)

  post_tags: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
  interest_profile: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)

  posts: Mapped[list["Post"]] = relationship(
      back_populates="seller", cascade="all, delete-orphan"
  )


class Post(db.Model):
  _tablename_ = "posts"

  id: Mapped[int] = mapped_column(primary_key=True)
  seller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)

  title: Mapped[str] = mapped_column(String(150))
  description: Mapped[str] = mapped_column(Text, default="")
  price: Mapped[float] = mapped_column(Float)
  tags: Mapped[list[str]] = mapped_column(JSON, default=list)
  image_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
  status: Mapped[str] = mapped_column(String(20), default="active", index=True)
  created_at: Mapped[datetime] = mapped_column(
      default=lambda: datetime.now(timezone.utc)
  )

  seller: Mapped["User"] = relationship(back_populates="posts")


# --- LOGIKA TAGÓW I ELASTICSEARCH ---


def normalize_tags(raw_tags: list[str]) -> list[str]:
  cleaned = {
      tag.lower().strip().lstrip("#") for tag in raw_tags if tag.strip()
  }
  return sorted(cleaned)


def sync_user_tags(user: User) -> None:
  tag_counter = Counter()
  for post in user.posts:
    if post.status == "active":
      tag_counter.update(post.tags)
  user.post_tags = dict(tag_counter)


def setup_elasticsearch_index() -> None:
  if es.indices.exists(index=INDEX_NAME):
    return

  es.indices.create(
      index=INDEX_NAME,
      settings={
          "analysis": {
              "analyzer": {
                  "polish_vinted": {
                      "type": "custom",
                      "tokenizer": "standard",
                      "filter": [
                          "lowercase",
                          "morfologik",
                          "asciifolding",
                      ],
                  }
              }
          }
      },
      mappings={
          "properties": {
              "user_id": {"type": "integer"},
              "name": {"type": "keyword"},
              "location": {"type": "geo_point"},
              "tags_text": {"type": "text", "analyzer": "polish_vinted"},
          }
      },
  )


def index_user_in_es(user: User) -> None:
  expanded_tags = []
  for tag, count in (user.post_tags or {}).items():
    expanded_tags.extend([tag] * count)

  es.index(
      index=INDEX_NAME,
      id=str(user.id),
      document={
          "user_id": user.id,
          "name": user.name,
          "location": {"lat": user.lat, "lon": user.lon},
          "tags_text": " ".join(expanded_tags),
      },
      refresh="wait_for",
  )


# --- ENDPOINTY APLIKACJI ---


@app.route("/")
def hello_world():
  # Wymaga pliku templates/index.html w katalogu projektu
  return render_template("index.html")


@app.route("/users", methods=["POST"])
def create_user():
  data = request.get_json()
  user = User(
      name=data["name"],
      lat=float(data["lat"]),
      lon=float(data["lon"]),
      post_tags={},
      interest_profile={},
  )
  db.session.add(user)
  db.session.commit()
  index_user_in_es(user)
  return jsonify({"id": user.id, "name": user.name}), 201


@app.route("/users/<int:user_id>/posts", methods=["POST"])
def create_post(user_id: int):
  user = db.get_or_404(User, user_id)
  data = request.get_json()

  new_post = Post(
      seller=user,
      title=data["title"],
      description=data.get("description", ""),
      price=float(data["price"]),
      tags=normalize_tags(data.get("tags", [])),
      image_urls=data.get("image_urls", []),
      status="active",
  )
  db.session.add(new_post)
  sync_user_tags(user)
  db.session.commit()
  index_user_in_es(user)

  return (
      jsonify({
          "id": new_post.id,
          "title": new_post.title,
          "tags": new_post.tags,
          "user_post_tags": user.post_tags,
      }),
      201,
  )


@app.route("/posts/<int:post_id>/sold", methods=["PATCH"])
def mark_post_as_sold(post_id: int):
  post = db.get_or_404(Post, post_id)
  post.status = "sold"
  sync_user_tags(post.seller)
  db.session.commit()
  index_user_in_es(post.seller)
  return jsonify({"status": "sold", "user_post_tags": post.seller.post_tags})


@app.route("/posts/<int:post_id>", methods=["DELETE"])
def delete_post(post_id: int):
  post = db.get_or_404(Post, post_id)
  owner = post.seller
  db.session.delete(post)
  db.session.flush()
  sync_user_tags(owner)
  db.session.commit()
  index_user_in_es(owner)
  return jsonify({"deleted": True, "user_post_tags": owner.post_tags})


@app.route("/search", methods=["GET"])
def search_users():
  user_id = request.args.get("user_id", type=int)
  query_text = request.args.get("q", default="", type=str).strip()
  max_distance_km = request.args.get("radius", default=50.0, type=float)

  current_user = db.get_or_404(User, user_id)

  # Aktualizacja profilu zainteresowań na podstawie wpisanego zapytania
  if query_text:
    updated_profile = dict(current_user.interest_profile or {})
    for word in normalize_tags(query_text.split()):
      updated_profile[word] = round(updated_profile.get(word, 0.0) + 2.0, 2)
    current_user.interest_profile = updated_profile
    db.session.commit()

  history_clauses = [
      {"match": {"tags_text": {"query": tag, "boost": weight * 0.5}}}
      for tag, weight in (current_user.interest_profile or {}).items()
  ]

  must_clauses = []
  if query_text:
    must_clauses.append(
        {"match": {"tags_text": {"query": query_text, "boost": 5.0}}}
    )

  response = es.search(
      index=INDEX_NAME,
      query={
          "bool": {
              "must": must_clauses,
              "should": history_clauses,
              "must_not": [{"term": {"user_id": current_user.id}}],
              "filter": [{
                  "geo_distance": {
                      "distance": f"{max_distance_km}km",
                      "location": {
                          "lat": current_user.lat,
                          "lon": current_user.lon,
                      },
                  }
              }],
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

  results = [
      {
          "user_id": hit["_source"]["user_id"],
          "name": hit["_source"]["name"],
          "score": round(hit["_score"], 2) if hit["_score"] else 0.0,
          "distance_km": round(hit["sort"][1], 1),
      }
      for hit in response["hits"]["hits"]
  ]

  return jsonify(results)


if __name__ == "_main_":
  with app.app_context():
    db.create_all()
    setup_elasticsearch_index()
  app.run(host="0.0.0.0", port=5000, debug=True)