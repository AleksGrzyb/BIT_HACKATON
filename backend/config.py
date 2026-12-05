import os


class Config:
  SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///vinted_mvp.db")
  ELASTICSEARCH_URL = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
  ES_INDEX_NAME = "users_search"