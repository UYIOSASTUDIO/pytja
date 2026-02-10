import sys
import os
import time
import readline
import bcrypt
import pwinput
from datetime import datetime
from config import Colors, APP_NAME
from core.security import SecurityManager
from core.vfs import VirtualFileSystem
from core.terminal import Terminal
from core.persistence import PersistenceLayer


def main():
    # 1. Argument Check
    if len(sys.argv) < 2:
        print(f"{Colors.FAIL}Usage: python main.py <AGENT_ID>{Colors.ENDC}")
        sys.exit(1)

    agent_id = sys.argv[1]

    # 2. Hardware Security Check
    print(f"{Colors.BLUE}[*] Initializing {APP_NAME} Secure Environment...{Colors.ENDC}")
    sec = SecurityManager()

    status, msg = sec.verify_usb_token()
    if not status:
        print(f"{Colors.FAIL}[!] FATAL ERROR: {msg}{Colors.ENDC}")
        print("Please insert secure hardware key.")
        sys.exit(1)

    print(f"{Colors.GREEN}[+] Hardware Key Verified.{Colors.ENDC}")

    # 3. Secure User Authentication
    # Verbindung zur DB herstellen (nur zum Lesen der User Tabelle)
    db = PersistenceLayer(sec)

    # User aus DB holen
    user_data = db.get_user(agent_id)

    if not user_data:
        print(f"{Colors.FAIL}[!] UNKNOWN IDENTITY. ACCESS DENIED.{Colors.ENDC}")
        # Fake delay um Brute Force zu verlangsamen
        time.sleep(2)
        sys.exit(1)

    # user_data = (username, password_hash, role_level, is_active)
    stored_hash = user_data[1]
    is_active = user_data[3]

    if not is_active:
        print(f"{Colors.FAIL}[!] ACCOUNT SUSPENDED.{Colors.ENDC}")
        sys.exit(1)

    # Passwort abfragen
    password_input = pwinput.pwinput(prompt=f"Identify {agent_id}: ", mask="*")

    # Hash Vergleich (Bcrypt magic)
    if bcrypt.checkpw(password_input.encode('utf-8'), stored_hash):
        print(f"{Colors.GREEN}[+] Identity Verified.{Colors.ENDC}")
        # Hier nutzen wir das Passwort AUCH für die Verschlüsselung (wie bisher)
        # Das bedeutet: User Passwort = Key für die AES Verschlüsselung.
        if not sec.initialize_cipher(password_input):
            print("Encryption Init Failed.")
            sys.exit(1)
    else:
        print(f"{Colors.FAIL}[!] INVALID CREDENTIALS.{Colors.ENDC}")
        time.sleep(2)
        sys.exit(1)

    # 4. Start Virtual System
    vfs = VirtualFileSystem(agent_id, sec)

    term = Terminal(vfs, agent_id)
    term.start()


if __name__ == "__main__":
    main()