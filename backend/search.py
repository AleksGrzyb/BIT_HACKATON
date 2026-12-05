# --- LOGIKA TAGÓW I ELASTICSEARCH ---

from collections import Counter

from config import Config
from extensions import es
from models import User

INDEX_NAME = Config.ES_INDEX_NAME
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
