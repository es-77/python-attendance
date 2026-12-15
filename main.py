import sys
import argparse
import time
import socket
import logging

from app.config import Config, ConfigError
from app.logger import setup_logger
from app.devices.zkteco import ZKTecoK50Device
from app.database.sqlite import SQLiteDB
from app.sync.queue import LocalQueue
from app.sync.collector import AttendanceCollector
from app.sync.synchronizer import AttendanceSynchronizer
from app.sync.users import synchronize_device_users
from app.diagnose import run_diagnose, print_report
from app.api.client import APIClient


def _filter_devices(target: str = "all"):
    devices = Config.get_devices()
    if not target or target == "all":
        return devices
    selected = [d for d in devices if d["key"] == target or d["name"].lower() == target.lower()]
    if not selected:
        raise ConfigError(f"Requested device '{target}' is not enabled or configured in .env.")
    return selected


def _build_pipeline(device_cfg: dict, queue: LocalQueue):
    device = ZKTecoK50Device(
        name=device_cfg["name"],
        ip=device_cfg["ip"],
        port=device_cfg["port"],
        timeout=device_cfg["timeout"],
        omit_ping=device_cfg.get("omit_ping", False),
    )
    collector = AttendanceCollector(device, queue)
    api_client = APIClient(
        api_url=Config.ERP_API_URL,
        token=device_cfg["api_token"],
        device_name=device_cfg["name"],
        timeout=device_cfg["timeout"],
        serial_number=device_cfg.get("serial_number"),
    )
    synchronizer = AttendanceSynchronizer(api_client, queue, device_id=device_cfg["name"])
    return device, collector, api_client, synchronizer


def run_test(target_device: str = "all"):
    """Runs system diagnostics checks for all configured devices."""
    print("=" * 60)
    print("BIOMETRIC SYNC AGENT DIAGNOSTICS")
    print("=" * 60)

    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
        print("[OK] Configuration loaded and validated successfully.")
    except ConfigError as e:
        print(f"[FAIL] Configuration error:\n{str(e)}")
        sys.exit(1)

    try:
        db = SQLiteDB(Config.LOCAL_DATABASE)
        db.initialize()
        LocalQueue(db)
        print(f"[OK] Local SQLite database verified at {Config.LOCAL_DATABASE}")
    except Exception as e:
        print(f"[FAIL] Database initialization failed: {str(e)}")
        sys.exit(1)

    for cfg in devices_cfg:
        print("-" * 60)
        print(f"Checking device: {cfg['name']} ({cfg['ip']}:{cfg['port']})")
        try:
            with socket.create_connection((cfg['ip'], cfg['port']), timeout=5):
                print(f"[OK] Network reachable: Port {cfg['port']} is open on {cfg['ip']}")
        except Exception as e:
            print(f"[FAIL] Network check to {cfg['name']} failed: {str(e)}")
            sys.exit(1)

        device = ZKTecoK50Device(
            name=cfg['name'],
            ip=cfg['ip'],
            port=cfg['port'],
            timeout=cfg['timeout'],
            omit_ping=cfg.get('omit_ping', False),
        )
        try:
            device.connect()
            print(f"[OK] {cfg['name']} connection established successfully.")
            info = device.get_device_information()
            print("[OK] Device information retrieved successfully:")
            print(f"  - Serial Number: {info['serial_number']}")
            print(f"  - Model/Name: {info['name']}")
            print(f"  - Firmware: {info['firmware_version']}")
            print(f"  - Platform: {info['platform']}")
            records = device.get_attendance()
            print(f"[OK] Attendance records read: {len(records)} records retrieved.")
        except Exception as e:
            print(f"[FAIL] Diagnostics failed for {cfg['name']}: {str(e)}")
            sys.exit(1)
        finally:
            device.disconnect()

        api_client = APIClient(
            api_url=Config.ERP_API_URL,
            token=cfg['api_token'],
            device_name=cfg['name'],
            timeout=10,
            serial_number=cfg.get('serial_number'),
        )
        try:
            reachable = api_client.test_api_connection()
            if reachable:
                print(f"[OK] Laravel ERP API connection and Bearer Token validated for {cfg['name']}.")
            else:
                print(f"[FAIL] Laravel ERP API heartbeat test returned failure status for {cfg['name']}.")
                sys.exit(1)
        except Exception as e:
            print(f"[FAIL] Laravel ERP API authentication failed for {cfg['name']}: {str(e)}")
            sys.exit(1)

    print("-" * 60)
    print("DIAGNOSTICS PASSED: Biometric Sync Agent is production-ready!")
    print("=" * 60)


def show_device_info(target_device: str = "all"):
    """Reads device information and prints it."""
    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    for cfg in devices_cfg:
        device = ZKTecoK50Device(
            cfg['name'], cfg['ip'], cfg['port'], cfg['timeout'],
            omit_ping=cfg.get('omit_ping', False),
        )
        try:
            device.connect()
            info = device.get_device_information()
            print("=" * 40)
            print(f"ZKTeco Hardware Information ({cfg['name']})")
            print("=" * 40)
            print(f"Device Name: {info['name']}")
            print(f"Serial Number: {info['serial_number']}")
            print(f"Firmware: {info['firmware_version']}")
            print(f"Platform: {info['platform']}")
            print("=" * 40)
        except Exception as e:
            print(f"Error ({cfg['name']}): {str(e)}")
        finally:
            device.disconnect()


def show_status():
    """Prints local database status statistics."""
    try:
        Config.validate()
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    db = SQLiteDB(Config.LOCAL_DATABASE)
    db.initialize()
    stats = db.get_stats()

    print("=" * 40)
    print("Local Database Sync Queue Status")
    print("=" * 40)
    print(f"Pending Sync: {stats['pending']}")
    print(f"Synced:       {stats['synced']}")
    print(f"Failed:       {stats['failed']}")
    print(f"Last Sync:    {stats['last_sync'] or 'Never'}")
    print("=" * 40)


def run_sync_once(dry_run=False, target_device: str = "all"):
    """Executes exactly one sync cycle across configured devices."""
    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    setup_logger(Config.LOG_LEVEL)
    logging.info("Starting one-time synchronization cycle...")

    db = SQLiteDB(Config.LOCAL_DATABASE)
    db.initialize()
    queue = LocalQueue(db)

    results = []
    for cfg in devices_cfg:
        device, collector, _, synchronizer = _build_pipeline(cfg, queue)
        collect_stats = collector.collect()
        if not dry_run:
            sync_stats = synchronizer.synchronize()
            synchronizer.heartbeat(status="online")
            results.append((cfg['name'], collect_stats, sync_stats))
        else:
            results.append((cfg['name'], collect_stats, None))

    logging.info("One-time synchronization finished.")
    return results


def run_sync_users(target_device: str = "all"):
    """Pulls mapped users (employees + students) from ERP and registers them onto configured devices."""
    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    setup_logger(Config.LOG_LEVEL)
    db = SQLiteDB(Config.LOCAL_DATABASE)
    db.initialize()
    queue = LocalQueue(db)

    for cfg in devices_cfg:
        device, _, api_client, _ = _build_pipeline(cfg, queue)
        synchronize_device_users(api_client, device)


def run_diagnose_cli(target_device: str = "all", write_test: bool = False):
    """Checks each device step by step and prints the likely fix for every failure."""
    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    setup_logger(Config.LOG_LEVEL)
    db = SQLiteDB(Config.LOCAL_DATABASE)
    db.initialize()
    queue = LocalQueue(db)

    passed = True
    for cfg in devices_cfg:
        print("=" * 60)
        print(f"{cfg['name']}  ({cfg['ip']}:{cfg['port']})")
        print("=" * 60)
        device, _, api_client, _ = _build_pipeline(cfg, queue)
        passed = print_report(run_diagnose(cfg, device, api_client, write_test=write_test)) and passed
        print()
    sys.exit(0 if passed else 1)


def run_agent_loop(target_device: str = "all"):
    """Runs the background agent loop continuously across all enabled devices."""
    try:
        Config.validate()
        devices_cfg = _filter_devices(target_device)
    except ConfigError as e:
        print(f"Configuration error: {str(e)}")
        sys.exit(1)

    setup_logger(Config.LOG_LEVEL)
    logging.info(f"Starting Biometric Sync Agent loop for {len(devices_cfg)} device(s)...")

    db = SQLiteDB(Config.LOCAL_DATABASE)
    db.initialize()
    queue = LocalQueue(db)

    pipelines = [_build_pipeline(cfg, queue) for cfg in devices_cfg]

    # Send initial heartbeat and user registration sync
    for device, _, api_client, synchronizer in pipelines:
        try:
            synchronizer.heartbeat(status="online")
            synchronize_device_users(api_client, device)
        except Exception as init_err:
            logging.error(f"[{device.name}] Initial sync error: {str(init_err)}")

    last_user_sync = time.time()
    user_sync_interval = getattr(Config, 'USER_SYNC_INTERVAL', 120)

    try:
        while True:
            logging.info("Starting sync cycle...")
            for device, collector, api_client, synchronizer in pipelines:
                try:
                    collector.collect()
                    synchronizer.synchronize()
                    synchronizer.heartbeat(status="online")
                except Exception as loop_err:
                    logging.error(f"[{device.name}] Sync cycle error: {str(loop_err)}")

            current_time = time.time()
            if current_time - last_user_sync >= user_sync_interval:
                for device, _, api_client, _ in pipelines:
                    try:
                        synchronize_device_users(api_client, device)
                    except Exception as user_err:
                        logging.error(f"[{device.name}] Periodic user sync error: {str(user_err)}")
                last_user_sync = current_time

            logging.info(f"Sync cycle finished. Sleeping for {Config.SYNC_INTERVAL} seconds.")
            time.sleep(Config.SYNC_INTERVAL)

    except KeyboardInterrupt:
        logging.info("Agent stopped manually by user (KeyboardInterrupt). Sending offline heartbeat...")
        for _, _, _, synchronizer in pipelines:
            try:
                synchronizer.heartbeat(status="offline")
            except Exception:
                pass
    except Exception as e:
        logging.critical(f"Unhandled critical crash inside agent loop: {str(e)}")
        sys.exit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="ZKTeco K50 & SenseFace 2A Biometric Sync Agent")
    parser.add_argument('--test', action='store_true', help="Run configuration and connection diagnostic checks")
    parser.add_argument('--device-info', action='store_true', help="Read and print ZKTeco device hardware metadata")
    parser.add_argument('--sync-once', action='store_true', help="Run exactly one read and synchronize cycle, then exit")
    parser.add_argument('--status', action='store_true', help="Show SQLite database sync queue status counts")
    parser.add_argument('--dry-run', action='store_true', help="With --sync-once, read records but do not upload to ERP")
    parser.add_argument('--sync-users', action='store_true', help="Fetch mapped ERP users (employees & students) and write them to ZKTeco device memory")
    parser.add_argument('--diagnose', action='store_true', help="Check a device step by step and show how to fix what fails")
    parser.add_argument('--write-test', action='store_true', help="With --diagnose, also write and remove one test user on the machine")
    parser.add_argument('--device', default='all', help="Target device key/name: 'all', 'k50', or 'senseface'")

    args = parser.parse_args()

    if args.test:
        run_test(args.device)
    elif args.device_info:
        show_device_info(args.device)
    elif args.status:
        show_status()
    elif args.sync_once:
        run_sync_once(args.dry_run, args.device)
    elif args.diagnose:
        run_diagnose_cli(args.device, args.write_test)
    elif args.sync_users:
        run_sync_users(args.device)
    else:
        run_agent_loop(args.device)
