from config import Config
from elasticsearch import Elasticsearch
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
  pass


db = SQLAlchemy(model_class=Base)

es = (
    Elasticsearch(
        Config.ELASTICSEARCH_URL,
        basic_auth=(Config.ELASTIC_USER, Config.ELASTIC_PASSWORD),
    )
    if Config.ELASTIC_PASSWORD
    else Elasticsearch(Config.ELASTICSEARCH_URL)
)
