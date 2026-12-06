from config import Config
from extensions import db, es
from flask import Blueprint, jsonify, render_template, request
from loops import find_three_way_loops
from models import BarterLoop, LoopMessage, Post, User
from search import (
    estimate_ai_points,
    execute_search,
    get_city_coordinates,
    normalize_offer_type,
    normalize_tags,
    sync_documents_to_es,
    sync_user_aggregates,
)
from werkzeug.security import check_password_hash, generate_password_hash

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
          "email": (u.interest_profile or {}).get("_auth_email", ""),
          "avatar_url": (u.interest_profile or {}).get("_avatar_url", ""),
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


@main_bp.route("/register", methods=["POST"])
def register_user():
  data = request.get_json(silent=True) or {}
  username = (data.get("username") or data.get("name") or "").strip()
  email = (data.get("email") or "").strip().lower()
  password = data.get("password") or ""
  city = (data.get("city") or "Katowice").strip()
  avatar_url = (data.get("avatar_url") or "").strip()

  if not username:
    return jsonify({"error": "Nazwa użytkownika jest wymagana."}), 400
  if not password:
    return jsonify({"error": "Hasło jest wymagane."}), 400

  existing = db.session.scalar(
      db.select(User).where(db.func.lower(User.name) == username.lower())
  )
  if existing:
    return (
        jsonify({"error": f"Użytkownik '{username}' już istnieje."}),
        409,
    )

  lat, lon = 50.2649, 19.0238
  coords = get_city_coordinates(city)
  if coords is not None:
    lat, lon = coords

  auth_meta = {
      "_auth_email": email,
      "_auth_pw": generate_password_hash(password),
  }
  if avatar_url:
    auth_meta["_avatar_url"] = avatar_url

  user = User(
      name=username,
      city=city,
      lat=lat,
      lon=lon,
      post_tags={},
      offer_types=[],
      interest_profile=auth_meta,
  )
  db.session.add(user)
  db.session.commit()
  sync_documents_to_es(user)

  return (
      jsonify({
          "id": user.id,
          "name": user.name,
          "city": user.city,
          "email": email,
          "avatar_url": avatar_url,
      }),
      201,
  )


@main_bp.route("/login", methods=["POST"])
def login_user():
  data = request.get_json(silent=True) or {}
  identifier = (
      data.get("username") or data.get("email") or data.get("identifier") or ""
  ).strip()
  password = data.get("password") or ""

  if not identifier:
    return jsonify({"error": "Podaj nazwę użytkownika lub e-mail."}), 400

  users = db.session.scalars(db.select(User)).all()
  matched = None
  for u in users:
    meta = u.interest_profile or {}
    saved_email = (meta.get("_auth_email") or "").lower()
    if u.name.lower() == identifier.lower() or (
        saved_email and saved_email == identifier.lower()
    ):
      matched = u
      break

  if matched is None:
    return jsonify({"error": "Nie znaleziono takiego użytkownika."}), 404

  meta = matched.interest_profile or {}
  saved_hash = meta.get("_auth_pw")
  if saved_hash:
    if not password or not check_password_hash(saved_hash, password):
      return jsonify({"error": "Nieprawidłowe hasło."}), 401

  return jsonify({
      "id": matched.id,
      "name": matched.name,
      "city": matched.city,
      "email": meta.get("_auth_email", ""),
      "avatar_url": meta.get("_avatar_url", ""),
  })


@main_bp.route("/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id: int):
  user = db.get_or_404(User, user_id)
  post_ids = [p.id for p in user.posts]

  # Usuń pętle BarterIT powiązane z użytkownikiem lub jego postami
  loops_query = db.select(BarterLoop).where(
      (BarterLoop.user_a_id == user_id)
      | (BarterLoop.user_b_id == user_id)
      | (BarterLoop.user_c_id == user_id)
  )
  if post_ids:
    loops_query = db.select(BarterLoop).where(
        (BarterLoop.user_a_id == user_id)
        | (BarterLoop.user_b_id == user_id)
        | (BarterLoop.user_c_id == user_id)
        | (BarterLoop.post_a_id.in_(post_ids))
        | (BarterLoop.post_b_id.in_(post_ids))
        | (BarterLoop.post_c_id.in_(post_ids))
    )

  related_loops = db.session.scalars(loops_query).all()
  for lp in related_loops:
    db.session.execute(
        db.delete(LoopMessage).where(LoopMessage.loop_id == lp.id)
    )
    db.session.delete(lp)

  db.session.execute(
      db.delete(LoopMessage).where(LoopMessage.sender_id == user_id)
  )

  for p in list(user.posts):
    db.session.delete(p)

  db.session.delete(user)
  db.session.commit()

  # Usuń dokumenty z Elasticsearch
  try:
    es.delete(index=Config.USERS_INDEX, id=str(user_id), refresh=True)
  except Exception:
    pass
  for pid in post_ids:
    try:
      es.delete(index=Config.POSTS_INDEX, id=str(pid), refresh=True)
    except Exception:
      pass

  return jsonify({
      "deleted_user_id": user_id,
      "message": f"Użytkownik #{user_id} ({user.name}) został usunięty.",
  })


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


@main_bp.route("/users/<int:user_id>/posts", methods=["GET"])
def list_user_posts(user_id: int):
  user = db.get_or_404(User, user_id)
  posts = db.session.scalars(
      db.select(Post)
      .where(Post.seller_id == user.id)
      .order_by(Post.created_at.desc())
  ).all()
  return jsonify([
      {
          "id": p.id,
          "title": p.title,
          "description": p.description,
          "offer_type": p.offer_type,
          "category": p.category,
          "exchange_modes": p.exchange_modes or [],
          "user_points": p.user_points,
          "ai_points": p.ai_points,
          "features": p.features or [],
          "tags": p.tags or [],
          "image_urls": p.image_urls or [],
          "city": p.city,
          "status": p.status,
          "created_at": p.created_at.isoformat() if p.created_at else None,
      }
      for p in posts
  ])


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


@main_bp.route("/posts/<int:post_id>", methods=["GET"])
def get_post_details(post_id: int):
  post = db.get_or_404(Post, post_id)
  seller = post.seller
  return jsonify({
      "id": post.id,
      "title": post.title,
      "description": post.description,
      "offer_type": post.offer_type,
      "category": post.category,
      "exchange_modes": post.exchange_modes or [],
      "user_points": post.user_points,
      "ai_points": post.ai_points,
      "features": post.features or [],
      "tags": post.tags or [],
      "image_urls": post.image_urls or [],
      "city": post.city,
      "status": post.status,
      "created_at": post.created_at.isoformat() if post.created_at else None,
      "seller": {
          "id": seller.id if seller else None,
          "name": seller.name if seller else "Użytkownik",
          "city": seller.city if seller else post.city,
      },
  })


@main_bp.route("/posts/<int:post_id>", methods=["DELETE"])
def delete_post(post_id: int):
  post = db.get_or_404(Post, post_id)
  seller = post.seller
  post.status = "deleted"
  sync_user_aggregates(seller)
  sync_documents_to_es(seller, post)
  db.session.delete(post)
  db.session.commit()
  return jsonify({"deleted_post_id": post_id, "message": "Ogłoszenie usunięte."})


@main_bp.route("/posts/<int:post_id>/buy", methods=["POST"])
def buy_post(post_id: int):
  post = db.get_or_404(Post, post_id)
  data = request.get_json(silent=True) or {}
  buyer_id = data.get("buyer_id")

  if post.status != "active":
    return jsonify({"error": "To ogłoszenie nie jest już aktywne."}), 409

  if buyer_id is not None and int(buyer_id) == post.seller_id:
    return (
        jsonify({"error": "Nie możesz kupić własnego ogłoszenia."}),
        400,
    )

  post.status = "completed"
  sync_user_aggregates(post.seller)
  db.session.commit()
  sync_documents_to_es(post.seller, post)

  return jsonify({
      "post_id": post.id,
      "status": post.status,
      "buyer_id": int(buyer_id) if buyer_id is not None else None,
      "message": "Ogłoszenie zostało zakupione i usunięte z aktywnych ofert.",
  })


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

  # Aktualizacja profilu zainteresowań kupującego (pomijając klucze _auth)
  updated_profile = dict(current_user.interest_profile or {})
  if query_text:
    for word in normalize_tags(query_text.split()):
      if not word.startswith("_"):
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


# --- BARTERIT (A -> B -> C -> A) ---


@main_bp.route("/users/<int:user_id>/loops", methods=["GET"])
def get_user_loops(user_id: int):
  db.get_or_404(User, user_id)
  radius = request.args.get("radius", default=50.0, type=float)
  detected = find_three_way_loops(current_user_id=user_id, max_radius_km=radius)

  active_loops = db.session.scalars(
      db.select(BarterLoop).where(
          (BarterLoop.user_a_id == user_id)
          | (BarterLoop.user_b_id == user_id)
          | (BarterLoop.user_c_id == user_id)
      )
  ).all()

  serialized_active = []
  for lp in active_loops:
    users = {
        u.id: u.name
        for u in db.session.scalars(
            db.select(User).where(
                User.id.in_([lp.user_a_id, lp.user_b_id, lp.user_c_id])
            )
        ).all()
    }
    posts = {
        p.id: p.title
        for p in db.session.scalars(
            db.select(Post).where(
                Post.id.in_([lp.post_a_id, lp.post_b_id, lp.post_c_id])
            )
        ).all()
    }
    serialized_active.append({
        "loop_id": lp.id,
        "status": lp.status,
        "participants": [
            {"id": lp.user_a_id, "name": users.get(lp.user_a_id, "")},
            {"id": lp.user_b_id, "name": users.get(lp.user_b_id, "")},
            {"id": lp.user_c_id, "name": users.get(lp.user_c_id, "")},
        ],
        "posts": [
            {"id": lp.post_a_id, "title": posts.get(lp.post_a_id, "")},
            {"id": lp.post_b_id, "title": posts.get(lp.post_b_id, "")},
            {"id": lp.post_c_id, "title": posts.get(lp.post_c_id, "")},
        ],
        "approvals": {
            str(lp.user_a_id): lp.accepted_a,
            str(lp.user_b_id): lp.accepted_b,
            str(lp.user_c_id): lp.accepted_c,
        },
    })

  return jsonify(
      {"detected_loops": detected, "active_loops": serialized_active}
  )


@main_bp.route("/loops/propose", methods=["POST"])
def propose_loop():
  data = request.get_json()
  user_a_id = int(data["user_a_id"])
  user_b_id = int(data["user_b_id"])
  user_c_id = int(data["user_c_id"])
  post_ids = [
      int(data["post_a_id"]),
      int(data["post_b_id"]),
      int(data["post_c_id"]),
  ]

  open_loops = db.session.scalars(
      db.select(BarterLoop).where(
          BarterLoop.status.in_(["pending", "connected"])
      )
  ).all()
  target_sig = tuple(sorted(post_ids))
  for existing in open_loops:
    if (
        tuple(
            sorted((existing.post_a_id, existing.post_b_id, existing.post_c_id))
        )
        == target_sig
    ):
      return (
          jsonify({
              "loop_id": existing.id,
              "status": existing.status,
              "already_exists": True,
          }),
          200,
      )

  loop = BarterLoop(
      user_a_id=user_a_id,
      user_b_id=user_b_id,
      user_c_id=user_c_id,
      post_a_id=post_ids[0],
      post_b_id=post_ids[1],
      post_c_id=post_ids[2],
      accepted_a=True,
      accepted_b=False,
      accepted_c=False,
      status="pending",
  )
  db.session.add(loop)
  db.session.flush()

  db.session.add(
      LoopMessage(
          loop_id=loop.id,
          sender_id=user_a_id,
          body="Zaproponowałem wymianę BarterIT! Potwierdźcie udział, aby połączyć nasze oferty.",
      )
  )
  db.session.commit()
  return jsonify({"loop_id": loop.id, "status": loop.status}), 201


@main_bp.route("/loops/<int:loop_id>/accept", methods=["POST"])
def accept_loop(loop_id: int):
  loop = db.get_or_404(BarterLoop, loop_id)
  data = request.get_json()
  user_id = int(data["user_id"])

  if not loop.is_participant(user_id):
    return jsonify({"error": "Brak uprawnień do tej wymiany BarterIT"}), 403

  if user_id == loop.user_a_id:
    loop.accepted_a = True
  elif user_id == loop.user_b_id:
    loop.accepted_b = True
  elif user_id == loop.user_c_id:
    loop.accepted_c = True

  if loop.accepted_a and loop.accepted_b and loop.accepted_c:
    loop.status = "connected"
    db.session.add(
        LoopMessage(
            loop_id=loop.id,
            sender_id=user_id,
            body="Wszyscy 3 uczestnicy zaakceptowali wymianę BarterIT! Możecie ustalić szczegóły przekazania.",
        )
    )

  db.session.commit()
  return jsonify({
      "loop_id": loop.id,
      "status": loop.status,
      "approvals": {
          str(loop.user_a_id): loop.accepted_a,
          str(loop.user_b_id): loop.accepted_b,
          str(loop.user_c_id): loop.accepted_c,
      },
  })


@main_bp.route("/loops/<int:loop_id>/completed", methods=["PATCH"])
def complete_loop(loop_id: int):
  loop = db.get_or_404(BarterLoop, loop_id)
  loop.status = "completed"

  posts = db.session.scalars(
      db.select(Post).where(
          Post.id.in_([loop.post_a_id, loop.post_b_id, loop.post_c_id])
      )
  ).all()
  for post in posts:
    post.status = "completed"
    sync_user_aggregates(post.seller)

  db.session.commit()

  for post in posts:
    sync_documents_to_es(post.seller, post)

  return jsonify({"loop_id": loop.id, "status": loop.status})


@main_bp.route("/loops/<int:loop_id>/messages", methods=["GET", "POST"])
def loop_chat(loop_id: int):
  loop = db.get_or_404(BarterLoop, loop_id)

  if request.method == "POST":
    data = request.get_json()
    sender_id = int(data["sender_id"])
    if not loop.is_participant(sender_id):
      return jsonify({"error": "Brak dostępu do tego pokoju BarterIT"}), 403

    msg = LoopMessage(
        loop_id=loop.id, sender_id=sender_id, body=data["body"].strip()
    )
    db.session.add(msg)
    db.session.commit()
    return jsonify({"id": msg.id}), 201

  messages = db.session.scalars(
      db.select(LoopMessage)
      .where(LoopMessage.loop_id == loop.id)
      .order_by(LoopMessage.created_at.asc())
  ).all()
  users = {
      u.id: u.name
      for u in db.session.scalars(
          db.select(User).where(
              User.id.in_([loop.user_a_id, loop.user_b_id, loop.user_c_id])
          )
      ).all()
  }
  return jsonify([
      {
          "id": m.id,
          "sender_id": m.sender_id,
          "sender_name": users.get(m.sender_id, "Użytkownik"),
          "body": m.body,
          "created_at": m.created_at.isoformat(),
      }
      for m in messages
  ])
