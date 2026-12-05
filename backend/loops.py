from collections import defaultdict
import math
from extensions import db
from models import BarterLoop, Post, User


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
  """Oblicza dystans w kilometrach między dwoma punktami GPS."""
  r = 6371.0
  phi1, phi2 = math.radians(lat1), math.radians(lat2)
  dphi = math.radians(lat2 - lat1)
  dlambda = math.radians(lon2 - lon1)
  a = (
      math.sin(dphi / 2) ** 2
      + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
  )
  return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _score_post_for_user(
    post: Post, receiver: User, max_radius_km: float = 50.0
) -> tuple[float, float]:
  """Zwraca (match_score, distance_km) dla dopasowania BarterIT. Wynik 0.0 = brak."""
  if post.seller_id == receiver.id or post.status != "active":
    return 0.0, 0.0

  dist = _haversine_km(post.lat, post.lon, receiver.lat, receiver.lon)
  modes = {m.lower() for m in (post.exchange_modes or [])}
  features = {f.lower() for f in (post.features or [])}

  # Weryfikacja logistyki: wysyłka/online omija limit kilometrów
  remote_ok = bool(
      modes & {"wysylka", "wysyłka", "online", "zdalnie"}
      or features & {"wysylka_mozliwa", "online"}
  )
  if not remote_ok and dist > max_radius_km:
    return 0.0, dist

  profile = {k.lower(): v for k, v in (receiver.interest_profile or {}).items()}
  if not profile:
    return 0.0, dist

  post_keywords = {t.lower() for t in (post.tags or [])}
  post_keywords.add((post.category or "").lower())
  post_keywords.update(w.lower() for w in post.title.split() if len(w) > 2)

  matched_weight = sum(
      weight for tag, weight in profile.items() if tag in post_keywords
  )
  if matched_weight <= 0:
    return 0.0, dist

  distance_bonus = 1.2 if dist <= 15 else (1.0 if remote_ok else 0.85)
  return round(matched_weight * distance_bonus, 2), round(dist, 1)


def find_three_way_loops(
    current_user_id: int,
    max_radius_km: float = 50.0,
    max_point_spread_ratio: float = 0.35,
    limit: int = 10,
) -> list[dict]:
  """Wykrywa bezpośrednie propozycje BarterIT (A -> B -> C -> A) z udziałem current_user."""
  users = db.session.scalars(db.select(User)).all()
  active_posts = db.session.scalars(
      db.select(Post).where(Post.status == "active")
  ).all()

  users_by_id = {u.id: u for u in users}
  if current_user_id not in users_by_id:
    return []

  # edges[giver_id][receiver_id] = najlepsze dopasowane ogłoszenie
  edges: dict[int, dict[int, dict]] = defaultdict(dict)

  for post in active_posts:
    giver_id = post.seller_id
    for receiver in users:
      if receiver.id == giver_id:
        continue
      score, dist = _score_post_for_user(post, receiver, max_radius_km)
      if score <= 0:
        continue

      prev = edges[giver_id].get(receiver.id)
      if prev is None or score > prev["score"]:
        edges[giver_id][receiver.id] = {
            "post": post,
            "score": score,
            "distance_km": dist,
        }

  # Pomijamy zestawy ofert, dla których już utworzono otwarty pokój BarterIT
  existing_loops = db.session.scalars(
      db.select(BarterLoop).where(
          BarterLoop.status.in_(["pending", "connected"])
      )
  ).all()
  seen_signatures = {
      tuple(sorted((lp.post_a_id, lp.post_b_id, lp.post_c_id)))
      for lp in existing_loops
  }

  loops = []

  # A = current_user; szukamy B (A -> B) oraz C (C -> A), gdzie istnieje krawędź B -> C
  outgoing_from_a = edges.get(current_user_id, {})
  incoming_to_a = {
      c_id: edge_ca
      for c_id, targets in edges.items()
      if current_user_id in targets
      for edge_ca in [targets[current_user_id]]
  }

  for b_id, edge_ab in outgoing_from_a.items():
    for c_id, edge_ca in incoming_to_a.items():
      if b_id == c_id:
        continue
      edge_bc = edges.get(b_id, {}).get(c_id)
      if not edge_bc:
        continue

      post_a = edge_ab["post"]
      post_b = edge_bc["post"]
      post_c = edge_ca["post"]

      # Deduplikacja po zestawie trzech ogłoszeń
      sig = tuple(sorted((post_a.id, post_b.id, post_c.id)))
      if sig in seen_signatures:
        continue

      pts = [post_a.user_points, post_b.user_points, post_c.user_points]
      max_pts = max(pts) or 1
      min_pts = min(pts)
      spread_ratio = (max_pts - min_pts) / max_pts

      # Odrzucamy skrajnie nierówne wymiany (np. rower za długopis)
      if spread_ratio > max_point_spread_ratio and (max_pts - min_pts) > 80:
        continue

      seen_signatures.add(sig)
      user_a = users_by_id[current_user_id]
      user_b = users_by_id[b_id]
      user_c = users_by_id[c_id]

      total_score = round(
          (edge_ab["score"] + edge_bc["score"] + edge_ca["score"])
          * (1.1 - spread_ratio),
          2,
      )

      loops.append({
          "loop_score": total_score,
          "point_spread": max_pts - min_pts,
          "is_balanced": (max_pts - min_pts) <= 30,
          "legs": [
              {
                  "from_user": {"id": user_a.id, "name": user_a.name, "city": user_a.city},
                  "to_user": {"id": user_b.id, "name": user_b.name, "city": user_b.city},
                  "post": {
                      "id": post_a.id,
                      "title": post_a.title,
                      "points": post_a.user_points,
                      "ai_points": post_a.ai_points,
                  },
                  "distance_km": edge_ab["distance_km"],
              },
              {
                  "from_user": {"id": user_b.id, "name": user_b.name, "city": user_b.city},
                  "to_user": {"id": user_c.id, "name": user_c.name, "city": user_c.city},
                  "post": {
                      "id": post_b.id,
                      "title": post_b.title,
                      "points": post_b.user_points,
                      "ai_points": post_b.ai_points,
                  },
                  "distance_km": edge_bc["distance_km"],
              },
              {
                  "from_user": {"id": user_c.id, "name": user_c.name, "city": user_c.city},
                  "to_user": {"id": user_a.id, "name": user_a.name, "city": user_a.city},
                  "post": {
                      "id": post_c.id,
                      "title": post_c.title,
                      "points": post_c.user_points,
                      "ai_points": post_c.ai_points,
                  },
                  "distance_km": edge_ca["distance_km"],
              },
          ],
          # Bilans punktowy dla każdego uczestnika (dodatni = zyskuje na wartości)
          "net_points": {
              str(user_a.id): post_c.user_points - post_a.user_points,
              str(user_b.id): post_a.user_points - post_b.user_points,
              str(user_c.id): post_b.user_points - post_c.user_points,
          },
      })

  loops.sort(key=lambda x: x["loop_score"], reverse=True)
  return loops[:limit]
