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
ERP_API_URL=https://next-gen-service.com/api/v1/<school>
```

Then run, in this order:

```
diagnose_senseface.bat        step-by-step check; adds and removes one test user (ID 999998)
sync_senseface_users.bat      copies the names
```

`diagnose` says what to change for the first thing that fails. After a sync, the agent re-reads the machine and reports
any user that was sent but is not there, instead of printing success.

Names are copied as plain English letters (the machine's limit is 24 characters); other characters are dropped.
