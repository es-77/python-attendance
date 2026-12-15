import os
from dotenv import load_dotenv

# Load environment variables from project root .env
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, '.env')
load_dotenv(dotenv_path=ENV_PATH, override=True)


def _parse_bool(val, default=False):
    if val is None:
        return default
    return str(val).strip().lower() in ('1', 'true', 'yes', 'on')


class ConfigError(Exception):
    """Raised when configuration is invalid or missing."""
    pass


class Config:
    DEVICE_NAME = os.getenv('DEVICE_NAME', 'K50-MAIN')
    DEVICE_IP = os.getenv('DEVICE_IP')
    DEVICE_PORT = os.getenv('DEVICE_PORT')
    DEVICE_TIMEOUT = os.getenv('DEVICE_TIMEOUT', '10')
    DEVICE_SERIAL = os.getenv('DEVICE_SERIAL', '')
    DEVICE_OMIT_PING = _parse_bool(os.getenv('DEVICE_OMIT_PING'), False)

    # Optional ZKTeco SenseFace 2A (or secondary machine) on LAN
    SENSEFACE_ENABLED = _parse_bool(os.getenv('SENSEFACE_ENABLED'), False)
    SENSEFACE_NAME = os.getenv('SENSEFACE_NAME', 'SenseFace 2A')
    SENSEFACE_IP = os.getenv('SENSEFACE_IP')
    SENSEFACE_PORT = os.getenv('SENSEFACE_PORT', '4370')
    SENSEFACE_TIMEOUT = os.getenv('SENSEFACE_TIMEOUT') or os.getenv('DEVICE_TIMEOUT', '10')
    SENSEFACE_SERIAL = os.getenv('SENSEFACE_SERIAL', '')
    SENSEFACE_API_TOKEN = os.getenv('SENSEFACE_API_TOKEN')
    SENSEFACE_OMIT_PING = _parse_bool(os.getenv('SENSEFACE_OMIT_PING'), True)

    ERP_API_URL = os.getenv('ERP_API_URL')
    ERP_API_TOKEN = os.getenv('ERP_API_TOKEN')

    SYNC_INTERVAL = os.getenv('SYNC_INTERVAL', '60')
    USER_SYNC_INTERVAL = os.getenv('USER_SYNC_INTERVAL', '120')
    LOCAL_DATABASE = os.getenv('LOCAL_DATABASE', 'biometric_agent.db')
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')

    @classmethod
    def validate(cls):
        """Validate all required configurations are present and valid."""
        errors = []

        if not cls.DEVICE_IP:
            errors.append("DEVICE_IP is required but not specified in .env.")

        if not cls.DEVICE_PORT:
            errors.append("DEVICE_PORT is required but not specified in .env.")
        else:
            try:
                port = int(cls.DEVICE_PORT)
                if not (0 < port <= 65535):
                    errors.append(f"DEVICE_PORT must be a valid port number (0-65535), got '{cls.DEVICE_PORT}'.")
            except ValueError:
                errors.append(f"DEVICE_PORT must be an integer, got '{cls.DEVICE_PORT}'.")

        if not cls.DEVICE_TIMEOUT:
            errors.append("DEVICE_TIMEOUT must be specified in .env.")
        else:
            try:
                int(cls.DEVICE_TIMEOUT)
            except ValueError:
                errors.append(f"DEVICE_TIMEOUT must be an integer, got '{cls.DEVICE_TIMEOUT}'.")

        if cls.SENSEFACE_ENABLED:
            if not cls.SENSEFACE_IP:
                errors.append("SENSEFACE_IP is required when SENSEFACE_ENABLED=true.")
            try:
                sf_port = int(cls.SENSEFACE_PORT)
                if not (0 < sf_port <= 65535):
                    errors.append(f"SENSEFACE_PORT must be a valid port number (0-65535), got '{cls.SENSEFACE_PORT}'.")
            except ValueError:
                errors.append(f"SENSEFACE_PORT must be an integer, got '{cls.SENSEFACE_PORT}'.")
            try:
                int(cls.SENSEFACE_TIMEOUT)
            except ValueError:
                errors.append(f"SENSEFACE_TIMEOUT must be an integer, got '{cls.SENSEFACE_TIMEOUT}'.")

        if not cls.ERP_API_URL:
            errors.append("ERP_API_URL is required but not specified in .env.")
        elif not cls.ERP_API_URL.startswith(('http://', 'https://')):
            errors.append("ERP_API_URL must start with http:// or https://")

        if not cls.ERP_API_TOKEN:
            errors.append("ERP_API_TOKEN is required but not specified in .env.")

        if not cls.SYNC_INTERVAL:
            errors.append("SYNC_INTERVAL is required but not specified in .env.")
        else:
            try:
                int(cls.SYNC_INTERVAL)
            except ValueError:
                errors.append(f"SYNC_INTERVAL must be an integer, got '{cls.SYNC_INTERVAL}'.")

        if errors:
            raise ConfigError("\n".join(errors))

        # Convert numeric settings
        cls.DEVICE_PORT = int(cls.DEVICE_PORT)
        cls.DEVICE_TIMEOUT = int(cls.DEVICE_TIMEOUT)
        cls.SENSEFACE_PORT = int(cls.SENSEFACE_PORT)
        cls.SENSEFACE_TIMEOUT = int(cls.SENSEFACE_TIMEOUT)
        cls.SYNC_INTERVAL = int(cls.SYNC_INTERVAL)
        try:
            cls.USER_SYNC_INTERVAL = int(cls.USER_SYNC_INTERVAL)
        except (ValueError, TypeError):
            cls.USER_SYNC_INTERVAL = 120

    @classmethod
    def get_devices(cls):
        """Return configured biometric devices (primary K50 + optional SenseFace 2A)."""
        devices = [
            {
                "key": "k50",
                "name": cls.DEVICE_NAME,
                "ip": cls.DEVICE_IP,
                "port": int(cls.DEVICE_PORT),
                "timeout": int(cls.DEVICE_TIMEOUT),
                "serial_number": (cls.DEVICE_SERIAL or "").strip().upper() or None,
                "api_token": cls.ERP_API_TOKEN,
                "omit_ping": bool(cls.DEVICE_OMIT_PING),
            }
        ]

        if cls.SENSEFACE_ENABLED and cls.SENSEFACE_IP:
            devices.append({
                "key": "senseface",
                "name": cls.SENSEFACE_NAME or "SenseFace 2A",
                "ip": cls.SENSEFACE_IP,
                "port": int(cls.SENSEFACE_PORT),
                "timeout": int(cls.SENSEFACE_TIMEOUT),
                "serial_number": (cls.SENSEFACE_SERIAL or "").strip().upper() or None,
                "api_token": cls.SENSEFACE_API_TOKEN or cls.ERP_API_TOKEN,
                "omit_ping": bool(cls.SENSEFACE_OMIT_PING),
            })

        return devices
