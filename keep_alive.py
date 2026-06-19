import os
import logging
import threading
from flask import Flask

logger = logging.getLogger(__name__)

app = Flask(__name__)

# Silence Flask's default access logs — bot.py already has its own logging config
log = logging.getLogger("werkzeug")
log.setLevel(logging.ERROR)


@app.route("/")
def home():
    return "Bot del Palacio — online ✅", 200


@app.route("/health")
def health():
    return "OK", 200


def _free_port(preferred: int) -> int:
    """Return `preferred` if it's free, otherwise bind to OS-assigned port."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", preferred))
        s.close()
        return preferred
    except OSError:
        s.bind(("0.0.0.0", 0))
        port = s.getsockname()[1]
        s.close()
        return port


def run_server() -> None:
    preferred = int(os.environ.get("KEEP_ALIVE_PORT", 5000))
    port = _free_port(preferred)
    logger.info(f"Keep-alive server escuchando en el puerto {port}")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def keep_alive() -> None:
    """Lanza el servidor Flask en un hilo daemon para mantener Replit despierto."""
    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    logger.info("Keep-alive iniciado en hilo de fondo.")
