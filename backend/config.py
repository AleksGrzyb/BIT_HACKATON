import os


class Config:
  SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///barter_mvp.db")
  ELASTICSEARCH_URL = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
  ELASTIC_USER = os.getenv("ELASTIC_USER", "elastic")
  ELASTIC_PASSWORD = os.getenv("ELASTIC_PASSWORD", "3StJweU5")
  GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

  POSTS_INDEX = "posts_search"
  USERS_INDEX = "users_search"
