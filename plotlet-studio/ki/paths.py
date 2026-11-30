from pathlib import Path

KI_DIR = Path(__file__).resolve().parent
APP_DIR = KI_DIR.parent                 # plotlet-studio (wird als Web-App ausgeliefert)
MODELS_DIR = KI_DIR / "models"          # Cache für heruntergeladene Modelle
MODELS_DIR.mkdir(exist_ok=True)
