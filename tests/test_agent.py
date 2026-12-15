import os
import tempfile
import pytest
from datetime import datetime

from app.config import Config, ConfigError
from app.database.sqlite import SQLiteDB
from app.sync.queue import LocalQueue
from app.devices.base import BiometricDevice
from app.sync.collector import AttendanceCollector
from app.sync.users import synchronize_device_users

class MockBiometricDevice(BiometricDevice):
    """Mocks the biometric device for testing without physical hardware."""
    
    def __init__(self, name="MockK50"):
        self.name = name
        self._connected = False

    def connect(self) -> bool:
        self._connected = True
        return True

    def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def get_device_information(self):
        return {
            "name": "Mock K50",
            "serial_number": "MOCK12345678",
            "firmware_version": "V1.0.0",
            "platform": "MOCK_PLATFORM"
        }

    def get_attendance(self):
        return [
            {
                "device_id": self.name,
                "biometric_user_id": "1001",
                "punch_time": "2026-08-14T08:15:23",
                "status": 1,
                "punch_type": 0,
                "raw_data": "Mock raw data"
            },
            {
                "device_id": self.name,
                "biometric_user_id": "1002",
                "punch_time": "2026-08-14T08:16:45",
                "status": 1,
                "punch_type": 0,
                "raw_data": "Mock raw data 2"
            }
        ]

    def test_connection(self) -> bool:
        return True

    def get_users(self):
        return []

    def write_user(self, user_id: str, name: str, uid: int = None) -> bool:
        return True


class MockUserSyncDevice(MockBiometricDevice):
    """Mocks user read/write for SenseFace 2A & K50 registration tests."""

    def __init__(self, name="SenseFace 2A"):
        super().__init__(name=name)
        self.users = [
            {"uid": 1, "device_user_id": "101", "name": "Existing Teacher", "privilege": 0}
        ]
        self.written = []

    def get_users(self):
        return list(self.users)

    keeps_writes = True  # False = the machine accepts a write but does not store it

    def write_user(self, user_id: str, name: str, uid: int = None) -> bool:
        self.written.append({"uid": uid, "user_id": user_id, "name": name})
        if self.keeps_writes:
            self.users.append({"uid": uid, "device_user_id": user_id, "name": name, "privilege": 0})
        return True

    def read_capacity(self):
        return {"users": len(self.users), "users_cap": 3000}

    def delete_user(self, uid, user_id):
        self.users = [u for u in self.users if str(u["device_user_id"]) != str(user_id)]


class MockApiClient:
    def __init__(self, users):
        self._users = users

    def get_mapped_users(self):
        return self._users


def test_config_validation():
    """Test configuration validation rules."""
    # Temporarily modify configuration
    orig_ip = Config.DEVICE_IP
    
    Config.DEVICE_IP = None
    with pytest.raises(ConfigError):
        Config.validate()
        
    Config.DEVICE_IP = orig_ip


def test_record_hash_generation():
    """Test SHA-256 hash generation is deterministic and unique."""
    hash1 = SQLiteDB.calculate_hash("K50-MAIN", "1001", "2026-08-14T08:15:23", 1, 0)
    hash2 = SQLiteDB.calculate_hash("K50-MAIN", "1001", "2026-08-14T08:15:23", 1, 0)
    hash3 = SQLiteDB.calculate_hash("K50-MAIN", "1002", "2026-08-14T08:15:23", 1, 0)
    
    assert hash1 == hash2
    assert hash1 != hash3
    assert len(hash1) == 64


def test_sqlite_queue_and_duplicates():
    """Test SQLite database operations and duplicate detection."""
    # Use temporary file for sqlite database
    fd, temp_db_path = tempfile.mkstemp()
    os.close(fd)
    
    try:
        db = SQLiteDB(temp_db_path)
        db.initialize()
        queue = LocalQueue(db)
        
        record = {
            "device_id": "K50-MAIN",
            "biometric_user_id": "1001",
            "punch_time": "2026-08-14T08:15:23",
            "status": 1,
            "punch_type": 0,
            "raw_data": "UID: 1, User: 1001"
        }
        
        # Test inserting record
        inserted = queue.enqueue_record(record)
        assert inserted is True
        
        # Test inserting duplicate record (should be ignored and return False)
        duplicate_inserted = queue.enqueue_record(record)
        assert duplicate_inserted is False
        
        # Test status counts
        stats = queue.get_stats()
        assert stats['pending'] == 1
        assert stats['synced'] == 0
        
        # Test get pending
        pending = queue.get_pending()
        assert len(pending) == 1
        assert pending[0]['biometric_user_id'] == '1001'
        
        # Test marking synced
        record_hash = db.calculate_hash(
            record['device_id'], 
            record['biometric_user_id'], 
            record['punch_time'], 
            record['status'], 
            record['punch_type']
        )
        queue.mark_synced(record_hash, server_id="42")
        
        # Verify updated counts
        stats = queue.get_stats()
        assert stats['pending'] == 0
        assert stats['synced'] == 1
        
    finally:
        # Delete temp file
        if os.path.exists(temp_db_path):
            os.remove(temp_db_path)


def test_collector_cycle():
    """Test collector fetches records from device and adds to queue."""
    fd, temp_db_path = tempfile.mkstemp()
    os.close(fd)
    
    try:
        db = SQLiteDB(temp_db_path)
        db.initialize()
        queue = LocalQueue(db)
        
        device = MockBiometricDevice(name="MockK50")
        collector = AttendanceCollector(device, queue)
        
        # Collect logs
        stats = collector.collect()
        
        assert stats['success'] is True
        assert stats['total_read'] == 2
        assert stats['new_inserted'] == 2
        assert stats['duplicates_skipped'] == 0
        
        # Check SQLite contains records
        db_stats = queue.get_stats()
        assert db_stats['pending'] == 2
        
    finally:
        if os.path.exists(temp_db_path):
            os.remove(temp_db_path)


def test_multi_device_config_includes_senseface():
    """Test Config.get_devices returns K50 and optional SenseFace 2A when enabled."""
    orig_enabled = Config.SENSEFACE_ENABLED
    orig_ip = Config.SENSEFACE_IP
    orig_serial = Config.SENSEFACE_SERIAL
    orig_port = Config.DEVICE_PORT
    orig_timeout = Config.DEVICE_TIMEOUT
    try:
        Config.DEVICE_PORT = 4370
        Config.DEVICE_TIMEOUT = 10
        Config.SENSEFACE_ENABLED = True
        Config.SENSEFACE_IP = "192.168.18.202"
        Config.SENSEFACE_PORT = 4370
        Config.SENSEFACE_TIMEOUT = 10
        Config.SENSEFACE_SERIAL = "RAG8263700770"

        devices = Config.get_devices()
        assert len(devices) == 2
        assert devices[1]["key"] == "senseface"
        assert devices[1]["ip"] == "192.168.18.202"
        assert devices[1]["serial_number"] == "RAG8263700770"
        assert devices[1]["omit_ping"] is True
    finally:
        Config.SENSEFACE_ENABLED = orig_enabled
        Config.SENSEFACE_IP = orig_ip
        Config.SENSEFACE_SERIAL = orig_serial
        Config.DEVICE_PORT = orig_port
        Config.DEVICE_TIMEOUT = orig_timeout


def test_synchronize_device_users_registers_missing_students():
    """Test pulling mapped students/employees and registering missing users on SenseFace 2A."""
    device = MockUserSyncDevice(name="SenseFace 2A")
    api_client = MockApiClient([
        {"device_user_id": "101", "name": "Existing Teacher"},
        {"device_user_id": "205", "name": "Aisha Khan Student"},
        {"device_user_id": "70001", "name": "Large ID Student"},
    ])

    stats = synchronize_device_users(api_client, device)
    assert stats["fetched"] == 3
    assert stats["written"] == 2
    assert stats["skipped"] == 1
    assert device.written[0] == {"uid": 205, "user_id": "205", "name": "Aisha Khan Student"}
    assert device.written[1] == {"uid": 2, "user_id": "70001", "name": "Large ID Student"}


def test_queue_filters_pending_by_device_id():
    """Test multi-device SQLite queue filters pending records per device_id."""
    fd, temp_db_path = tempfile.mkstemp()
    os.close(fd)
    try:
        db = SQLiteDB(temp_db_path)
        db.initialize()
        queue = LocalQueue(db)
        queue.enqueue_record({
            "device_id": "Main K50",
            "biometric_user_id": "101",
            "punch_time": "2026-12-15T08:00:00",
            "status": 1,
            "punch_type": 0,
        })
        queue.enqueue_record({
            "device_id": "SenseFace 2A",
            "biometric_user_id": "205",
            "punch_time": "2026-12-15T08:05:00",
            "status": 15,
            "punch_type": 0,
        })

        k50_pending = queue.get_pending(device_id="Main K50")
        sf_pending = queue.get_pending(device_id="SenseFace 2A")
        assert len(k50_pending) == 1
        assert k50_pending[0]["biometric_user_id"] == "101"
        assert len(sf_pending) == 1
        assert sf_pending[0]["biometric_user_id"] == "205"
    finally:
        if os.path.exists(temp_db_path):
            os.remove(temp_db_path)


def test_user_sync_reports_users_the_machine_did_not_keep():
    """A machine that accepts writes but stores nothing must not be reported as success."""
    device = MockUserSyncDevice(name="SenseFace 2A")
    device.keeps_writes = False
    api_client = MockApiClient([{"device_user_id": "205", "name": "Aisha Khan Student"}])

    stats = synchronize_device_users(api_client, device)

    assert stats["written"] == 0
    assert stats["failed"] == 1


class MockDiagnoseApi:
    def __init__(self, users=None, error=None):
        self._users, self._error = users or [], error

    def get_mapped_users(self, **_):
        if self._error:
            raise self._error
        return self._users


CFG = {"name": "SenseFace 2A", "ip": "192.168.1.202", "port": 4370, "serial_number": None}


def _tcp_ok(ip, port):
    return None


def _tcp_closed(ip, port):
    raise OSError("timed out")


def test_diagnose_all_good_writes_and_removes_test_user():
    from app.diagnose import run_diagnose, TEST_USER_ID

    device = MockUserSyncDevice(name="SenseFace 2A")
    steps = run_diagnose(CFG, device, MockDiagnoseApi([{"device_user_id": "205", "name": "A"}]), write_test=True, tcp_check=_tcp_ok)

    assert all(ok for _, ok, _, _ in steps), steps
    assert not any(u["device_user_id"] == TEST_USER_ID for u in device.users)
    assert any(title == "Test user removed again" for title, *_ in steps)


def test_diagnose_unreachable_machine_points_to_network_and_standalone_setting():
    from app.diagnose import run_diagnose

    device = MockUserSyncDevice(name="SenseFace 2A")
    steps = run_diagnose(CFG, device, MockDiagnoseApi(), tcp_check=_tcp_closed)

    first = steps[0]
    assert first[1] is False
    assert "Standalone" in first[3]
    assert not any("talk to the machine" in title for title, *_ in steps)  # later machine steps are skipped


def test_diagnose_detects_machine_that_drops_writes():
    from app.diagnose import run_diagnose

    device = MockUserSyncDevice(name="SenseFace 2A")
    device.keeps_writes = False
    steps = run_diagnose(CFG, device, MockDiagnoseApi(), write_test=True, tcp_check=_tcp_ok)

    failed = [s for s in steps if not s[1]]
    assert any("written and read back" in title for title, *_ in failed)
    assert "T&A" in failed[0][3]


def test_diagnose_wrong_token_is_reported():
    from app.diagnose import run_diagnose

    device = MockUserSyncDevice(name="SenseFace 2A")
    steps = run_diagnose(CFG, device, MockDiagnoseApi(error=RuntimeError("401")), tcp_check=_tcp_ok)

    last = steps[-1]
    assert last[1] is False
    assert "SENSEFACE_API_TOKEN" in last[3]

