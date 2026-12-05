# --- MODELE BAZY DANYCH ---


from datetime import datetime, timezone
from extensions import db
from sqlalchemy import Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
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
