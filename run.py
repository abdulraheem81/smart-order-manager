"""Development / local entry point:  python run.py"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("SOM_HOST", "127.0.0.1")
    port = int(os.environ.get("SOM_PORT", "5000"))
    print(f"Smart Order Manager running on http://{host}:{port}")
    app.run(host=host, port=port, debug=os.environ.get("SOM_DEBUG") == "1")
