import sys
import os
import logging
import time

try:
    import win32serviceutil
    import win32service
    import win32event
    import servicemanager
except ImportError:
    win32serviceutil = None
    win32service = None

if win32serviceutil:
    class BiometricSyncService(win32serviceutil.ServiceFramework):
        """Windows Service wrapper for ZKTeco Biometric Sync Agent (K50 + SenseFace 2A)."""

        _svc_name_ = "BiometricSyncAgent"
        _svc_display_name_ = "ZKTeco Biometric Sync Agent"
        _svc_description_ = "Background service to sync ZKTeco K50 & SenseFace 2A attendance logs and mapped users with School ERP"

        def __init__(self, args):
            win32serviceutil.ServiceFramework.__init__(self, args)
            self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
            self.running = True

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self.hWaitStop)
            self.running = False

        def SvcDoRun(self):
            import traceback
            from datetime import datetime

            service_dir = os.path.dirname(os.path.abspath(__file__))
            os.chdir(service_dir)

            if service_dir not in sys.path:
                sys.path.append(service_dir)

            log_dir = os.path.join(service_dir, "logs")
            os.makedirs(log_dir, exist_ok=True)
            startup_log_path = os.path.join(log_dir, "service_startup.log")

            with open(startup_log_path, "a") as f:
                f.write(f"\n[{datetime.now().isoformat()}] Service initialization sequence started.\n")
                f.write(f"sys.path: {sys.path}\n")

            try:
                from app.config import Config
                from app.logger import setup_logger
                from app.database.sqlite import SQLiteDB
                from app.sync.queue import LocalQueue
                from app.devices.zkteco import ZKTecoK50Device
                from app.sync.collector import AttendanceCollector
                from app.api.client import APIClient
                from app.sync.synchronizer import AttendanceSynchronizer
                from app.sync.users import synchronize_device_users

                try:
                    Config.validate()
                except Exception as config_err:
                    with open(startup_log_path, "a") as f:
                        f.write(f"Config Validation Failed: {str(config_err)}\n")
                    if servicemanager:
                        servicemanager.LogErrorMsg(f"Config Validation Failed: {str(config_err)}")
                    return

                setup_logger(Config.LOG_LEVEL)
                logging.info("Biometric Sync Windows Service starting...")
                with open(startup_log_path, "a") as f:
                    f.write("Service core components loaded. Handover to loop.\n")

                db = SQLiteDB(Config.LOCAL_DATABASE)
                db.initialize()
                queue = LocalQueue(db)

                pipelines = []
                for cfg in Config.get_devices():
                    device = ZKTecoK50Device(
                        cfg['name'],
                        cfg['ip'],
                        cfg['port'],
                        cfg['timeout'],
                        omit_ping=cfg.get('omit_ping', False),
                    )
                    collector = AttendanceCollector(device, queue)
                    api_client = APIClient(
                        Config.ERP_API_URL,
                        cfg['api_token'],
                        cfg['name'],
                        cfg['timeout'],
                        serial_number=cfg.get('serial_number'),
                    )
                    synchronizer = AttendanceSynchronizer(api_client, queue, device_id=cfg['name'])
                    pipelines.append((device, collector, api_client, synchronizer))

                # Initial heartbeat and user registration sync
                for device, _, api_client, synchronizer in pipelines:
                    try:
                        synchronizer.heartbeat(status="online")
                        synchronize_device_users(api_client, device)
                    except Exception as user_err:
                        logging.error(f"[{device.name}] Initial device users sync error: {str(user_err)}")

                last_user_sync = time.time()
                user_sync_interval = getattr(Config, 'USER_SYNC_INTERVAL', 120)

                while self.running:
                    for device, collector, _, synchronizer in pipelines:
                        try:
                            collector.collect()
                            synchronizer.synchronize()
                            synchronizer.heartbeat(status="online")
                        except Exception as e:
                            logging.error(f"[{device.name}] Error in background sync cycle: {str(e)}")

                    current_time = time.time()
                    if current_time - last_user_sync >= user_sync_interval:
                        for device, _, api_client, _ in pipelines:
                            try:
                                synchronize_device_users(api_client, device)
                            except Exception as user_err:
                                logging.error(f"[{device.name}] Periodic device users sync error: {str(user_err)}")
                        last_user_sync = current_time

                    timeout_ms = int(Config.SYNC_INTERVAL) * 1000
                    rc = win32event.WaitForSingleObject(self.hWaitStop, timeout_ms)
                    if rc == win32event.WAIT_OBJECT_0:
                        break

                logging.info("Biometric Sync Windows Service stopped.")
                for _, _, _, synchronizer in pipelines:
                    try:
                        synchronizer.heartbeat(status="offline")
                    except Exception:
                        pass
            except Exception as e:
                error_trace = traceback.format_exc()
                with open(startup_log_path, "a") as f:
                    f.write(f"CRITICAL startup crash: {str(e)}\n{error_trace}\n")
                if servicemanager:
                    servicemanager.LogErrorMsg(f"CRITICAL startup crash: {str(e)}\n{error_trace}")
else:
    class BiometricSyncService:
        pass
