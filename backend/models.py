from datetime import datetime, timezone
from extensions import db
from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship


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
  offer_type: Mapped[str] = mapped_column(
      String(20), default="produkt", index=True
  )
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


class BarterLoop(db.Model):
  __tablename__ = "barter_loops"

  id: Mapped[int] = mapped_column(primary_key=True)
  user_a_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
  user_b_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
  user_c_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)

  post_a_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))
  post_b_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))
  post_c_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))

  accepted_a: Mapped[bool] = mapped_column(Boolean, default=True)
  accepted_b: Mapped[bool] = mapped_column(Boolean, default=False)
  accepted_c: Mapped[bool] = mapped_column(Boolean, default=False)

  # "pending" -> "connected" (gdy 3/3 zaakceptują) -> "completed" | "cancelled"
  status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
  created_at: Mapped[datetime] = mapped_column(
      default=lambda: datetime.now(timezone.utc)
  )

  def is_participant(self, user_id: int) -> bool:
    return user_id in {self.user_a_id, self.user_b_id, self.user_c_id}


class LoopMessage(db.Model):
  __tablename__ = "loop_messages"

  id: Mapped[int] = mapped_column(primary_key=True)
  loop_id: Mapped[int] = mapped_column(
      ForeignKey("barter_loops.id"), index=True
  )
  sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
  body: Mapped[str] = mapped_column(Text)
  created_at: Mapped[datetime] = mapped_column(
      default=lambda: datetime.now(timezone.utc)
  )
