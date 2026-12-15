import logging
import time
from typing import Dict, Any

logger = logging.getLogger('user_sync')


def synchronize_device_users(api_client, device) -> Dict[str, int]:
    """
    Pull mapped users (employees + students) from the ERP backend and register
    missing or renamed profiles on the physical biometric device (K50 or SenseFace 2A).
    """
    stats = {"fetched": 0, "written": 0, "skipped": 0, "failed": 0}
    logger.info(f"[{device.name}] Starting device users synchronization...")

    try:
        erp_users = api_client.get_mapped_users()
        if not erp_users:
            logger.info(f"[{device.name}] No mapped users returned from ERP.")
            return stats

        stats["fetched"] = len(erp_users)
        logger.info(f"[{device.name}] Retrieved {len(erp_users)} mapped users from ERP.")

        device.connect()
        try:
            device_users = device.get_users()
            device_users_map = {str(u["device_user_id"]): u for u in device_users}
            next_uid = max((int(u["uid"]) for u in device_users if str(u.get("uid", "")).isdigit()), default=0) + 1

            expected = {}  # device_user_id -> name we wrote, checked again below

            for erp_user in erp_users:
                u_id = str(erp_user["device_user_id"]).strip()
                if not u_id.isdigit():
                    logger.warning(f"[{device.name}] Skipping non-numeric device_user_id: {u_id}")
                    stats["skipped"] += 1
                    continue

                erp_name = device._sanitize_name(erp_user.get("name") or "User") if hasattr(device, "_sanitize_name") else (erp_user.get("name") or "User")[:24]
                existing = device_users_map.get(u_id)

                if not existing or existing.get("name") != erp_name:
                    if existing:
                        target_uid = existing["uid"]
                    elif 1 <= int(u_id) <= 65535 and not any(int(u.get("uid", 0)) == int(u_id) for u in device_users):
                        target_uid = int(u_id)
                    else:
                        target_uid = next_uid
                        next_uid += 1

                    logger.info(f"[{device.name}] Writing user: UID={target_uid}, ID={u_id}, Name='{erp_name}'")
                    try:
                        device.write_user(user_id=u_id, name=erp_name, uid=target_uid)
                        expected[u_id] = erp_name
                        stats["written"] += 1
                        time.sleep(0.3)
                    except Exception as write_err:
                        logger.error(f"[{device.name}] Failed writing user ID={u_id}: {write_err}")
                        stats["failed"] += 1
                else:
                    stats["skipped"] += 1

            if expected:
                # a device can accept a write and still not keep it (wrong mode, standalone access off, full memory)
                on_device = {str(u["device_user_id"]) for u in device.get_users()}
                missing = sorted(set(expected) - on_device)
                if missing:
                    stats["written"] -= len(missing)
                    stats["failed"] += len(missing)
                    logger.error(
                        f"[{device.name}] {len(missing)} user(s) were sent but are NOT on the device: {', '.join(missing[:10])}"
                        f"{' ...' if len(missing) > 10 else ''}. Run: python main.py --diagnose --device senseface --write-test"
                    )

            logger.info(
                f"[{device.name}] User sync complete. Written/Updated: {stats['written']}, "
                f"Up-to-date/Skipped: {stats['skipped']}, Failed: {stats['failed']}"
            )
        finally:
            device.disconnect()
    except Exception as e:
        logger.error(f"[{device.name}] Device users sync failed: {str(e)}")
        stats["failed"] += 1

    return stats
