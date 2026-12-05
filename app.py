import os
import sys

# Dodanie folderu backend do ścieżki importów Pythona
sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
)

from config import Config
from extensions import db
from flask import Flask
from routes import main_bp
from search import reindex_all_from_db, setup_elasticsearch_indices

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
app.register_blueprint(main_bp)

with app.app_context():
  db.create_all()
  try:
    setup_elasticsearch_indices()
    reindex_all_from_db()
  except Exception as e:
    print(f"[UWAGA] Nie udało się połączyć z Elasticsearch przy starcie: {e}")

if __name__ == "__main__":
  app.run(host="0.0.0.0", port=5001, debug=True)
