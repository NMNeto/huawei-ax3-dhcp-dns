# Huawei AX3 DHCP DNS Changer

Change the DNS servers that a **HUAWEI WiFi AX3** router hands out to devices on your local network through DHCP — even though the router's web interface does not show those fields.

- Tested on: **HUAWEI WiFi AX3 (WS7200-20)**, firmware **11.0.5.x**
- Works on the official firmware (no flashing, no firmware modification, no SSH, no exploits)
- Single-file Python 3 script with **no external dependencies**
- Interactive mode for beginners, command-line options for automation
- Automatic backup before changing anything, and read-back verification after saving

---

## Why this exists

The Huawei WiFi AX3 DHCP server supports custom DNS servers (via the `DNSServerone` and `DNSServertwo` fields of its `lan_server` API), but the web UI does not expose them. This tool talks to the same local web API that the browser control panel uses, logs in with the router's SCRAM authentication, and updates those two fields safely.

What it changes:

- **DHCP DNS servers** given to LAN clients (`DNSServerone` / `DNSServertwo`)

What it does **not** change:

- The router firmware
- The router's own WAN/Internet DNS (the "DNS estático" option on the Internet page)
- The DHCP pool, lease time, Wi-Fi settings, or anything else

---

## Requirements

1. A computer connected to the router's local network (Wi-Fi or Ethernet).
2. **Python 3** (3.6 or newer):
   - Linux/macOS: check with `python3 --version`
   - Windows: install from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"** during setup.
3. The **router administrator password** (the password used to log in to the router's web panel — not necessarily the Wi-Fi password).
4. The router IP address. **The script uses `192.168.3.1` as the default** (Huawei's usual factory default) and asks you to confirm it. If your router uses a different address, answer `n` and type the correct IP. You can also pass `--router <IP>` to skip the question or edit `DEFAULT_ROUTER` at the top of the script.

No internet connection is required — the script only talks to the router on your local network.

---

## Quick start (for beginners)

### 1. Save the script

Download `huawei_dhcp_dns.py` and put it in an easy-to-find folder, for example your Desktop.

### 2. Open a terminal in that folder

- **Linux:** open the file manager, go to the folder, right-click an empty area and choose **Open in Terminal**. Or open a terminal and run `cd ~/Desktop`.
- **macOS:** open **Terminal** (Applications → Utilities → Terminal) and run `cd ~/Desktop`.
- **Windows:** open the folder in File Explorer, click the address bar, type `cmd`, and press Enter.

### 3. Run the script

**Linux / macOS:**

```bash
python3 huawei_dhcp_dns.py
```

**Windows:**

```bat
py huawei_dhcp_dns.py
```

(If `py` is not recognized, try `python huawei_dhcp_dns.py`.)

### 4. Confirm the router IP address

The script asks:

```text
Is your router at the default IP 192.168.3.1? [Y/n]:
```

- Press **Enter** (or type `y`) if your router is at `192.168.3.1`.
- If your router uses another address, type `n`, press Enter, and then type the correct IP when asked (for example `172.16.10.1`).

If you prefer to skip this question, pass the router IP with `--router`:

```bash
python3 huawei_dhcp_dns.py --router 192.168.3.1
```

### 5. Enter the router admin password

```text
Router admin password (typing is hidden):
```

Nothing appears while you type — that is normal. Press Enter when done.

The script logs in and shows the current settings, for example:

```text
Current DHCP settings on the router:
  Primary DNS   (DNSServerone): 192.168.3.1
  Secondary DNS (DNSServertwo): 192.168.3.1
  DHCP pool: 192.168.3.2 - 192.168.3.254
  DHCP lease time: 86400 seconds
  DHCP server enabled: True
```

(Your addresses and values may be different.)

### 6. Answer the prompts

```text
Do you want to change these DNS servers? [y/N]: y
New primary DNS   (example 1.1.1.1): 1.1.1.1
New secondary DNS (example 1.0.0.1): 1.0.0.1
```

The script shows what will change:

```text
Requested change:
  Primary DNS:   192.168.3.1  ->  1.1.1.1
  Secondary DNS: 192.168.3.1  ->  1.0.0.1

Type YES to apply this change:
```

Type `YES` (uppercase) and press Enter.

### 7. Done

```text
Backup of the previous settings saved to: /path/to/huawei_lan_server_backup_20260101-120000.json
SUCCESS! The DHCP DNS servers were updated on the router.
```

The script reads the settings back from the router and prints them to confirm.

**Keep the backup file** — it contains the previous settings in case you want to undo the change.

---

## Make devices use the new DNS

Devices that are already connected keep their old DNS until they renew their DHCP lease. To apply immediately:

- **Phone / tablet / TV:** turn Wi-Fi off and on again.
- **Windows:** run Command Prompt as Administrator:
  ```bat
  ipconfig /release
  ipconfig /renew
  ```
- **Linux:** reconnect Wi-Fi or run `sudo nmcli connection down "<name>" && sudo nmcli connection up "<name>"`.
- **macOS:** turn Wi-Fi off and on again.
- **Wired device:** unplug and replug the network cable.

To check the DNS your computer received:

- **Windows:** `ipconfig /all` → look for **DNS Servers**
- **Linux:** `resolvectl status` or `cat /etc/resolv.conf`
- **macOS:** `ipconfig getpacket en0 | grep domain_name_server` (replace `en0` with your interface) or System Settings → Network → Details → DNS
- **Android / iOS:** Wi-Fi network details → DNS

---

## Undo the change

Run the script again and enter the previous DNS values (they are also in the backup file). No other setting was changed.

```bash
python3 huawei_dhcp_dns.py
```

Alternatively, use `--set` directly:

```bash
python3 huawei_dhcp_dns.py --set <OLD_PRIMARY> <OLD_SECONDARY>
```

---

## Command-line options

| Option | Description |
|---|---|
| `--show` | Show current DHCP DNS servers and exit |
| `--set PRIMARY SECONDARY` | Set new primary and secondary DNS (asks for confirmation) |
| `--yes`, `-y` | Skip the `Type YES` confirmation |
| `--dry-run` | Show what would change without saving anything |
| `--router IP` | Router IP address (default: `192.168.3.1`). If omitted, the script asks whether to use the default. |
| `--username USER` | Router admin username (default: `admin`) |
| `--https` | Use HTTPS instead of HTTP (accepts the router's self-signed certificate) |
| `--backup FILE` | Path/filename for the backup JSON |
| `--password PASSWORD` | Provide password on the command line (not recommended: visible in shell history). If omitted, you are prompted securely. Also supports the `HUAWEI_ROUTER_PASSWORD` environment variable. |
| `--debug` | Print HTTP debugging information |

Examples:

```bash
# Only show current DHCP DNS
python3 huawei_dhcp_dns.py --show

# Test what would happen, without changing anything
python3 huawei_dhcp_dns.py --set 1.1.1.1 1.0.0.1 --dry-run

# Apply Cloudflare DNS without the confirmation prompt
python3 huawei_dhcp_dns.py --set 1.1.1.1 1.0.0.1 --yes
```

### DNS server examples

- **Cloudflare:** `1.1.1.1` and `1.0.0.1`
- **Google:** `8.8.8.8` and `8.8.4.4`
- **Quad9:** `9.9.9.9` and `149.112.112.112`
- **Local Pi-hole / AdGuard Home / DNS server:** use the local IP of the machine running it (for example `192.168.1.10`)

> **Pi-hole users:** if you want Pi-hole to filter every device, do not give clients a public DNS as an alternative — some devices may use the secondary DNS and bypass Pi-hole. Use only the Pi-hole IP or a fallback that you control.

---

## Troubleshooting

**`Could not reach the router at http://192.168.3.1`**
- Make sure you are connected to the router's Wi-Fi or cable network.
- Check the router IP in a browser (`http://192.168.3.1`). If it is different, run the script again and type `n` when asked for the IP, then enter the correct address — or use `--router <IP>`.

**`wrong router admin password`**
- Use the router administrator password, not the Wi-Fi password (unless they are the same).
- The router limits failed login attempts. If this happens, wait a few minutes before retrying — do not keep trying repeatedly.

**`python3: command not found` / `'python3' is not recognized`**
- Install Python 3 (see Requirements). On Windows try `py huawei_dhcp_dns.py`.

**`The router already uses these DNS servers`**
- The requested values are already configured; nothing to do.

**`Router refused the change`**
- Check that both addresses are valid IPv4 addresses (for example `1.1.1.1`). IPv6 addresses are not supported here.
- The script prints the router's error; the old settings remain in use if the request fails.

**The router web UI still does not show the new DNS**
- Expected: the stock web interface does not render these fields. Use `--show` or check the DNS on a client device after renewing DHCP.

**Read-back values do not match**
- Run `--show` to check the current state, then run the script again with the old values from the backup file if needed.

---

## How it works (technical details)

The router exposes a local JSON API under `http://<router>/api/...`.

1. **Login:** the control panel uses a SCRAM-SHA256 challenge (`system/user_login_nonce` → `system/user_login_proof`). The script implements the same exchange in Python's standard library, including the router's particular HMAC argument order quirk, and keeps the session cookie and CSRF tokens updated.
2. **Read:** `GET /api/ntwk/lan_server` returns the DHCP configuration, including:
   - `DNSServerone` — primary DNS handed to clients
   - `DNSServertwo` — secondary DNS handed to clients
   - `dnsmode` — must remain `"false"` so custom DNS servers are used
3. **Write:** `POST /api/ntwk/lan_server` with the full object (only the two DNS fields changed) and the CSRF token:
   ```json
   {
     "data": {
       "MinIP": "192.168.3.2",
       "MaxIP": "192.168.3.254",
       "DHCPLeaseTime": 86400,
       "dnsmode": "false",
       "DNSServerone": "1.1.1.1",
       "DNSServertwo": "1.0.0.1",
       "...": "other fields unchanged"
     },
     "csrf": {
       "csrf_param": "...",
       "csrf_token": "..."
     }
   }
   ```
4. **Verify:** the script reads `/api/ntwk/lan_server` again and checks that the values stuck.

The web UI simply hides the DNS fields; the backend already supports them, so modifying the firmware is not necessary.

---

## Disclaimer

This is an unofficial tool, not affiliated with Huawei. It talks to an undocumented local API and was tested only on the HUAWEI WiFi AX3 (WS7200-20) with firmware 11.0.5.x. Firmware updates from Huawei may change or remove this API. Use at your own risk; keep the automatic backup file.
