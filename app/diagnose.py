"""Step-by-step check of one device, with the most likely fix for each failure."""
import socket
from typing import Callable, Dict, List, Tuple

from app.devices.base import BiometricDeviceException

Step = Tuple[str, bool, str, str]  # title, ok, what we saw, what to do

TEST_USER_ID = "999998"
TEST_NAME = "ZZ TEST"


def _first_free_uid(users: List[dict]) -> int:
    taken = {int(u["uid"]) for u in users if str(u.get("uid", "")).isdigit()}
    uid = 60000
    while uid in taken:
        uid += 1
    return uid


def run_diagnose(cfg: Dict, device, api_client, write_test: bool = False,
                 tcp_check: Callable = None) -> List[Step]:
    """Run every check even after a failure that does not block the next one."""
    steps: List[Step] = []

    def add(title, ok, seen, todo=""):
        steps.append((title, bool(ok), str(seen), todo))
        return ok

    ip, port = cfg["ip"], cfg["port"]

    # 1. network
    try:
        (tcp_check or (lambda a, p: socket.create_connection((a, p), timeout=5).close()))(ip, port)
        reached = add(f"Machine answers on {ip}:{port}", True, "port open")
    except OSError as e:
        reached = add(
            f"Machine answers on {ip}:{port}", False, e,
            "This computer cannot reach the machine. Check: same Wi-Fi/network as the machine; the IP on the machine "
            "(COMM. > Wi-Fi Settings or Ethernet) matches SENSEFACE_IP; System > Security Settings > Standalone "
            "Communication is ON; PC Connection port is 4370."
        )

    # 2. device protocol
    connected = False
    if reached:
        try:
            device.connect()
            connected = add("Agent can talk to the machine (port 4370 protocol)", True, "connected")
        except Exception as e:
            add("Agent can talk to the machine (port 4370 protocol)", False, e,
                "The port is open but the machine refuses the agent. On the machine: System > Security Settings > "
                "Standalone Communication ON; COMM. > PC Connection > HTTPS OFF (the machine restarts); Comm Key must be 0/empty.")

    users: List[dict] = []
    if connected:
        try:
            try:
                info = device.get_device_information()
                add("Machine identifies itself", True,
                    f"{info.get('name')} | serial {info.get('serial_number')} | firmware {info.get('firmware_version')} | {info.get('platform')}")
                configured = (cfg.get("serial_number") or "").upper()
                if configured and configured != str(info.get("serial_number", "")).upper():
                    add("Serial number in .env matches the machine", False,
                        f".env {configured} / machine {info.get('serial_number')}", "Fix SENSEFACE_SERIAL in .env.")
            except Exception as e:
                add("Machine identifies itself", False, e, "Reconnect and try again; restart the machine if it keeps failing.")

            try:
                users = device.get_users()
                cap = device.read_capacity() if hasattr(device, "read_capacity") else {}
                add("Users on the machine can be read", True,
                    f"{len(users)} users" + (f" (capacity {cap['users_cap']})" if cap.get("users_cap") else ""))
            except Exception as e:
                add("Users on the machine can be read", False, e,
                    "The machine connects but will not list users. Standalone Communication may be OFF, or the machine is busy.")

            try:
                records = device.get_attendance()
                add("Punch records can be read", True, f"{len(records)} records")
            except Exception as e:
                add("Punch records can be read", False, e, "Same as above.")

            if write_test:
                uid = _first_free_uid(users)
                try:
                    device.write_user(user_id=TEST_USER_ID, name=TEST_NAME, uid=uid)
                    found = [u for u in device.get_users() if str(u["device_user_id"]) == TEST_USER_ID]
                    add("A test user can be written and read back", bool(found),
                        "found on the machine" if found else "write accepted, but the user is NOT on the machine",
                        "" if found else "Set System > Device Type Settings > Device Type to T&A PUSH (attendance), "
                        "then try again. The machine must not be full.")
                except Exception as e:
                    add("A test user can be written and read back", False, e,
                        "Writing is refused. Check the machine is in T&A (attendance) mode and Standalone Communication is ON.")
                finally:
                    try:
                        device.delete_user(uid=uid, user_id=TEST_USER_ID)
                        add("Test user removed again", True, "clean")
                    except Exception as e:
                        add("Test user removed again", False, e, f"Delete user {TEST_USER_ID} on the machine: User Mgt. > All Users.")
        finally:
            device.disconnect()

    # 3. school server
    try:
        mapped = api_client.get_mapped_users(raise_errors=True)
        add("School portal accepts the token and lists users for this machine", True, f"{len(mapped)} users to copy",
            "" if mapped else "Zero users: link students to this machine's IDs first (Raw Biometric Punch Logs > Users Without Biometric ID).")
    except Exception as e:
        add("School portal accepts the token and lists users for this machine", False, e,
            "401/403: SENSEFACE_API_TOKEN is wrong, or the machine's record in the portal has no token. "
            "404: check ERP_API_URL (…/api/v1/<school>).")

    return steps


def print_report(steps: List[Step]) -> bool:
    ok_all = True
    for title, ok, seen, todo in steps:
        print(f"{'PASS' if ok else 'FAIL'}  {title}")
        if seen:
            print(f"      saw: {seen}")
        if not ok:
            ok_all = False
            print(f"      do:  {todo}")
    print("\n" + ("Everything passed." if ok_all else "Fix the first FAIL above, then run this again."))
    return ok_all
