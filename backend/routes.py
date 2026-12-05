from extensions import db
from flask import Blueprint, jsonify, render_template, request
from models import Post, User
from search import (
    estimate_ai_points,
    execute_search,
    normalize_offer_type,
    normalize_tags,
    sync_documents_to_es,
    sync_user_aggregates, get_city_coordinates,
)

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
  return render_template("index.html")


@main_bp.route("/users", methods=["GET"])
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


@main_bp.route("/users", methods=["POST"])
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


@main_bp.route("/estimate-points", methods=["POST"])
def preview_ai_valuation():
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

@main_bp.route("/geocode", methods=["POST"])
def geocode_city():
  data = request.get_json(silent=True) or {}
  city = (data.get("city") or "").strip()
  if not city:
    return jsonify({"error": "City is required"}), 400

  coords = get_city_coordinates(city)
  if coords is None:
    return jsonify({"error": f"City '{city}' not found"}), 404

  lat, lon = coords
  return jsonify({"city": city, "lat": lat, "lon": lon})
@main_bp.route("/users/<int:user_id>/posts", methods=["POST"])
def create_post(user_id: int):
  user = db.get_or_404(User, user_id)
  data = request.get_json()

  offer_type = normalize_offer_type(data.get("offer_type"))
  category = data.get("category", "inne").lower().strip()
  features = normalize_tags(data.get("features", []))
  tags = normalize_tags(data.get("tags", []))
  exchange_modes = data.get("exchange_modes") or ["item_points"]

  user_points = (
      0 if "free" in exchange_modes else int(data.get("user_points", 0))
  )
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


@main_bp.route("/posts/<int:post_id>/completed", methods=["PATCH"])
def mark_post_completed(post_id: int):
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


@main_bp.route("/search", methods=["GET"])
def search():
  user_id = request.args.get("user_id", type=int)
  target = request.args.get("target", default="posts", type=str)
  query_text = request.args.get("q", default="", type=str).strip()
  raw_offer_type = request.args.get("offer_type", default="", type=str).strip()
  category = request.args.get("category", default="", type=str).strip().lower()
  exchange_mode = (
      request.args.get("exchange_mode", default="", type=str).strip()
  )
  min_points = request.args.get("min_points", type=int)
  max_points = request.args.get("max_points", type=int)
  radius_km = request.args.get("radius", default=50.0, type=float)

  current_user = db.get_or_404(User, user_id)
  offer_type = normalize_offer_type(raw_offer_type) if raw_offer_type else None

  # Aktualizacja profilu zainteresowań kupującego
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

  results = execute_search(
      current_user=current_user,
      target=target,
      query_text=query_text,
      offer_type=offer_type,
      category=category,
      exchange_mode=exchange_mode,
      min_points=min_points,
      max_points=max_points,
      radius_km=radius_km,
  )
  return jsonify(results)
