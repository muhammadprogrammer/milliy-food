import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

try:
    import importlib.util
    app_path = os.path.join(ROOT, "app.py")
    spec = importlib.util.spec_from_file_location("app_main", app_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    app = mod.app
except Exception:
    # Fallback: show debug info
    from flask import Flask, jsonify
    app = Flask(__name__)
    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def debug(path):
        return jsonify({
            "error": "import_failed",
            "root": ROOT,
            "cwd": os.getcwd(),
            "root_list": os.listdir(ROOT)[:50],
            "api_list": os.listdir(os.path.dirname(__file__)),
            "app_py_exists": os.path.exists(os.path.join(ROOT, "app.py")),
            "trace": traceback.format_exc(),
        }), 500
