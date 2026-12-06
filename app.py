import os
import sys

# Dodanie folderu backend do ścieżki importów Pythona
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(BASE_DIR, "backend")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

if BACKEND_DIR not in sys.path:
  sys.path.insert(0, BACKEND_DIR)

from config import Config
from extensions import db
from flask import Flask, render_template
from routes import main_bp
from search import reindex_all_from_db, setup_elasticsearch_indices

app = Flask(__name__, template_folder=TEMPLATES_DIR)
app.config.from_object(Config)

db.init_app(app)
app.register_blueprint(main_bp)

# Widoki frontendowe z master (rejestrowane tylko gdy dany szablon istnieje)
FRONTEND_ROUTES = {
    "/listing": ("view_listing", "listing.html"),
    "/create": ("view_create", "create.html"),
    "/edit": ("view_edit", "edit.html"),
    "/login": ("view_login", "login.html"),
    "/register": ("view_register", "register.html"),
    "/user": ("view_user", "user.html"),
    "/barterit": ("view_barterit", "barterit.html"),
}

for route_path, (endpoint_name, template_name) in FRONTEND_ROUTES.items():
  if os.path.exists(os.path.join(TEMPLATES_DIR, template_name)):

    def _make_view(tpl: str):
      def _view():
        return render_template(tpl)

      return _view

    app.add_url_rule(
        route_path,
        endpoint=endpoint_name,
        view_func=_make_view(template_name),
    )

with app.app_context():
  db.create_all()
  try:
    setup_elasticsearch_indices()
    reindex_all_from_db()
  except Exception as e:
    print(f"[UWAGA] Nie udało się połączyć z Elasticsearch przy starcie: {e}")

if __name__ == "__main__":
  app.run(host="0.0.0.0", port=5001, debug=True)
