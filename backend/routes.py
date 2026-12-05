from backend.config import Config
from extensions import db, es
from flask import Blueprint, jsonify, render_template, request
from models import Post, User
from search import (
    index_user_in_es,
    normalize_tags,
    sync_user_tags,
)

bp = Blueprint("api", __name__)
INDEX_NAME = Config.ES_INDEX_NAME

# --- ENDPOINTY APLIKACJI ---

from flask import Blueprint, render_template

main_bp = Blueprint("main", __name__)



@bp.route("/")
def hello_world():
  # Wymaga pliku templates/index.html w katalogu projektu
  return render_template("index.html")


@bp.route("/users", methods=["POST"])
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


@bp.route("/users/<int:user_id>/posts", methods=["POST"])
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


@bp.route("/posts/<int:post_id>/sold", methods=["PATCH"])
def mark_post_as_sold(post_id: int):
  post = db.get_or_404(Post, post_id)
  post.status = "sold"
  sync_user_tags(post.seller)
  db.session.commit()
  index_user_in_es(post.seller)
  return jsonify({"status": "sold", "user_post_tags": post.seller.post_tags})


@bp.route("/posts/<int:post_id>", methods=["DELETE"])
def delete_post(post_id: int):
  post = db.get_or_404(Post, post_id)
  owner = post.seller
  db.session.delete(post)
  db.session.flush()
  sync_user_tags(owner)
  db.session.commit()
  index_user_in_es(owner)
  return jsonify({"deleted": True, "user_post_tags": owner.post_tags})


@bp.route("/search", methods=["GET"])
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


