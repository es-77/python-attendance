# SenseFace 2A: copy student names onto the machine

The agent reads punches from the machine and can also write the names of linked students and staff onto it
(`sync_senseface_users.bat`), the same way it does for the K50. Faces are still registered on the machine itself.

## 1. On the machine (press M/OK for the menu)

| Menu | Setting |
|---|---|
| System > Device Type Settings | Device Type **T&A PUSH** (not A&C PUSH), Protocol **PUSH Protocol**. Changing it erases the machine. |
| System > Security Settings | **Standalone Communication ON** |
| COMM. > PC Connection | Port **4370**. If the agent cannot connect, switch **HTTPS OFF** (the machine restarts). |
| COMM. > Wi-Fi Settings or Ethernet | Same network as the school computer. Note the IP. |
| COMM. > Cloud Server Settings | For attendance by internet: Enable Domain Name ON, address and port from the portal's Face Device Setup tab. |

## 2. In the portal

Biometric Devices: add the machine, then press the **key** button on its row to create an agent token. Copy it (shown once).
Link each student to an ID: Raw Biometric Punch Logs > Users Without Biometric ID, choosing this machine.
Only IDs linked on **this machine** are copied to it.

## 3. On the school computer

In `.env`:

```
SENSEFACE_ENABLED=true
SENSEFACE_IP=<IP shown on the machine>
SENSEFACE_PORT=4370
SENSEFACE_API_TOKEN=<token from the portal>
ERP_API_URL=https://admin.firstdo.online/api/v1/<school>
```

Then run, in this order:

```
diagnose_senseface.bat        step-by-step check; adds and removes one test user (ID 999998)
sync_senseface_users.bat      copies the names
```

`diagnose` says what to change for the first thing that fails. After a sync, the agent re-reads the machine and reports
any user that was sent but is not there, instead of printing success.

Names are copied as plain English letters (the machine's limit is 24 characters); other characters are dropped.

## 4. Run it on the Windows school computer (PowerShell)

These steps use **PowerShell**. Right-click Start > Terminal / Windows PowerShell. Replace the folder
(`C:\laragon\www\school\python`), the IP addresses, the school name and the tokens with yours.
Do not share a token with anyone.

### 4.1 One-time install

1. Install **Python 3.10, 3.11 or 3.12** from python.org (tick "Add python.exe to PATH"). Python 3.13 does not work
   with the pinned `pywin32==306`.
2. Open PowerShell and run:

```powershell
cd C:\laragon\www\school\python
python --version
python -m pip install -r requirements.txt
```

3. Create your settings file if you do not have one, and open it:

```powershell
if (-not (Test-Path .env)) { copy .env.example .env }
notepad .env
```

### 4.2 Fill in `.env`

Minimum for the SenseFace 2A (keep the other lines as they are):

```
ERP_API_URL=https://admin.firstdo.online/api/v1/<school>
SENSEFACE_ENABLED=true
SENSEFACE_IP=<IP shown on the machine>
SENSEFACE_PORT=4370
SENSEFACE_API_TOKEN=<token from the portal's key button>
```

- `<school>` is the school name in its address, for example `st-francis-girls`.
- For the K50 machine, set `DEVICE_IP`, `DEVICE_PORT=4370` and `ERP_API_TOKEN=<its token>`.
- Use `SENSEFACE_ENABLED=false` if only the K50 is used.
- Save the file (Ctrl+S) and close Notepad.

### 4.3 Check the network (before the agent)

```powershell
ping <machine IP>
Test-NetConnection <machine IP> -Port 4370
curl.exe -s https://admin.firstdo.online/api/health
```

- `Test-NetConnection` must show `TcpTestSucceeded : True`. If not, see "If it fails" below.
- The last command must print `{"status":"healthy", ...}`. If not, this computer cannot reach the server.

### 4.4 Check the agent, step by step

```powershell
python main.py --diagnose --device senseface
```

Each line shows OK or FAIL with what to change. When everything is OK, run it once more with the safe write test
(it adds and removes one test user, ID 999998, on the machine):

```powershell
python main.py --diagnose --device senseface --write-test
```

### 4.5 Copy the names onto the machine

Before this, in the portal: add the machine under Biometric Devices, then give every student and staff member an ID on
**this machine** (Raw Biometric Punch Logs > Users Without Biometric ID). Only IDs linked on this machine are copied.

```powershell
python main.py --sync-users --device senseface
```

It reads the machine again afterwards and reports any user that did not arrive. Faces and fingerprints are then
registered on the machine itself.

### 4.6 Send attendance to the server

```powershell
python main.py --status                        # how many punches are waiting
python main.py --sync-once --dry-run           # read the machine, upload nothing
python main.py --sync-once                     # read and upload once
python main.py --device-info --device senseface   # model and serial of the machine
```

To run it continuously in the window (stop with Ctrl+C):

```powershell
python main.py --device senseface
```

### 4.7 Run it all the time as a Windows service

Open PowerShell **as Administrator** (right-click, Run as administrator):

```powershell
cd C:\laragon\www\school\python
python install_service.py
net start BiometricSyncAgent
sc.exe query BiometricSyncAgent
```

`sc.exe query` should show `RUNNING`. After you change `.env`, restart it:

```powershell
net stop BiometricSyncAgent
net start BiometricSyncAgent
```

To remove the service: `net stop BiometricSyncAgent` then `python uninstall_service.py`.
Logs are in the `logs` folder.

### 4.8 Double-click versions (PowerShell needs `.\`)

```powershell
.\diagnose_senseface.bat
.\sync_senseface_users.bat
.\sync_once.bat
```

In Command Prompt (`cmd`) you can type the name without `.\`.

### 4.9 Update to the newest version

```powershell
cd C:\laragon\www\school\python
git pull
python -m pip install -r requirements.txt
```

`.env` is not changed by `git pull`.

### If it fails

| What you see | What to do |
|---|---|
| `... is not recognized` for a `.bat` file | Type `.\` before it, as in 4.8 |
| `python` is not recognized | Reinstall Python and tick "Add python.exe to PATH", then open a new PowerShell |
| `TcpTestSucceeded : False` | Same network as the machine? IP right? On the machine: System > Security Settings > Standalone Communication ON, PC Connection port 4370 |
| Port open but the agent cannot connect | On the machine: COMM. > PC Connection > HTTPS OFF (it restarts); Comm Key empty |
| Health check does not print `healthy` | Check the internet connection and `ERP_API_URL` |
| Server says 401 / unauthorized | The token is wrong or was replaced. Press the key button on the device row in the portal and put the new token in `.env` |
| Server says 404 | The school name in `ERP_API_URL` is wrong |
| `--sync-users` sends 0 users | No students or staff are linked to an ID on this machine yet (see 4.5) |
| Names look different on the machine | The machine keeps plain English letters only, up to 24 characters |

Send the text that `--diagnose` prints when asking for help. Never send the token.
