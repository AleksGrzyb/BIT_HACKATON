from backend.config import Config
from backend.extensions import db
from flask import Flask
from backend.routes import bp
from backend.search import setup_elasticsearch_index


def create_app() -> Flask:
  app = Flask(__name__, template_folder="../templates")
  app.config.from_object(Config)

  db.init_app(app)
  app.register_blueprint(bp)

  with app.app_context():
    db.create_all()
    setup_elasticsearch_index()

  return app


app = create_app()

if __name__ == "__main__":
  app.run(host="0.0.0.0", port=5000, debug=True)