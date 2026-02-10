import sys
import os
import shutil # <--- WICHTIG: Neu importieren für Datei-Operationen
import time
import bcrypt
import getpass
from config import Colors, USB_MOUNT_POINT, KEY_FILENAME
from core.persistence import PersistenceLayer
from core.security import SecurityManager

# SETUP
ADMIN_TOKEN_FILE = "admin.token"


def verify_god_access():
    """Prüft auf den Admin-Token auf dem USB Stick"""
    token_path = os.path.join(USB_MOUNT_POINT, ADMIN_TOKEN_FILE)
    if not os.path.exists(token_path):
        print(f"{Colors.FAIL}[ACCESS DENIED] Admin Token not found on Hardware Key.{Colors.ENDC}")
        sys.exit(1)
    return True


def hash_password(plain_password):
    """Erstellt einen sicheren Salted Hash"""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(plain_password.encode('utf-8'), salt)
    return hashed


def generate_kit(agent_id):
    """Erstellt ein Deployment-Paket für den Agenten."""
    deploy_dir = os.path.join("deploy", agent_id)

    # 1. Clean Start
    if os.path.exists(deploy_dir):
        shutil.rmtree(deploy_dir)
    os.makedirs(deploy_dir)

    print(f"{Colors.BLUE}[*] Assembling Field Kit for {agent_id}...{Colors.ENDC}")

    # 2. Source Code kopieren (Blacklist beachten!)
    # Wir kopieren nur das, was der Client braucht.
    files_to_copy = ["main.py", "config.py"]
    dirs_to_copy = ["core", "utils"]

    for f in files_to_copy:
        if os.path.exists(f):
            shutil.copy(f, deploy_dir)
            print(f"  -> Copied {f}")

    for d in dirs_to_copy:
        if os.path.exists(d):
            # ignore=shutil.ignore_patterns('__pycache__') verhindert Müll-Dateien
            shutil.copytree(d, os.path.join(deploy_dir, d), ignore=shutil.ignore_patterns('__pycache__'))
            print(f"  -> Copied module {d}")

    # 3. Datenbank kopieren (Damit der Login funktioniert)
    if os.path.exists("ghost_storage.db"):
        shutil.copy("ghost_storage.db", deploy_dir)
        print(f"  -> Cloned local database state")
    else:
        print(f"{Colors.WARNING}  [!] WARNING: No database found. Agent cannot login without init.{Colors.ENDC}")

    # 4. USB Key simulieren (Ordner für den Stick erstellen)
    usb_dir = os.path.join(deploy_dir, "USB_STICK_CONTENT")
    os.makedirs(usb_dir)

    # Key file suchen und kopieren
    source_key = os.path.join(USB_MOUNT_POINT, KEY_FILENAME)
    if os.path.exists(source_key):
        shutil.copy(source_key, usb_dir)
        print(f"  -> Provisioned Hardware Key to /USB_STICK_CONTENT")
    else:
        # Falls kein Key da ist (Simulation), erstellen wir einen dummy für den User
        with open(os.path.join(usb_dir, KEY_FILENAME), "w") as f:
            f.write("GENERATED_KEY_FOR_DEPLOYMENT_88221")
        print(f"  -> Generated NEW Hardware Key")

    # 5. Mission Briefing (Anleitung)
    with open(os.path.join(deploy_dir, "MISSION_BRIEFING.txt"), "w") as f:
        f.write(f"""
TOP SECRET // EYES ONLY
TARGET: {agent_id}

INSTRUCTIONS:
1. Copy the contents of 'USB_STICK_CONTENT' to a physical USB drive.
2. Ensure the USB drive is mounted/accessible.
3. Run 'python main.py {agent_id}' inside this folder.
4. Enter your credentials provided via secure channel.

WARNING:
This system is monitored. Unauthorized access triggers immediate wipe.
        """)
    print(f"  -> Created Mission Briefing")

    print(f"\n{Colors.GREEN}[SUCCESS] Deployment Package ready at: {deploy_dir}{Colors.ENDC}")


def main_menu():
    verify_god_access()

    sec = SecurityManager()
    db = PersistenceLayer(sec)

    while True:
        os.system('cls' if os.name == 'nt' else 'clear')
        print(f"{Colors.FAIL}{Colors.BOLD}")
        print("=== GHOST SHELL COMMAND CENTER (ADMIN) ===")
        print(f"{Colors.ENDC}")
        print("1. List Agents")
        print("2. Recruit Agent (Create User)")
        print("3. Terminate Agent (Delete User)")
        print("4. Generate Field Kit (Deploy)")  # <--- NEU
        print("5. Exit")

        choice = input("\nCommand > ")

        if choice == "1":
            users = db.list_users()
            print(f"\n{Colors.BLUE}REGISTERED AGENTS:{Colors.ENDC}")
            print(f"{'USERNAME':<20} {'LEVEL':<10} {'ACTIVE':<10} {'LAST LOGIN'}")
            print("-" * 60)
            for u in users:
                status = "YES" if u[2] == 1 else "NO"
                print(f"{u[0]:<20} {u[1]:<10} {status:<10} {u[3]}")
            input("\nPress ENTER to continue...")

        elif choice == "2":
            print(f"\n{Colors.GREEN}--- NEW AGENT RECRUITMENT ---{Colors.ENDC}")
            username = input("Codename: ").strip()
            if not username: continue

            pw1 = getpass.getpass("Password: ")
            pw2 = getpass.getpass("Confirm: ")

            if pw1 != pw2:
                print("Passwords do not match!")
                time.sleep(1)
                continue

            pw_hash = hash_password(pw1)
            try:
                level = int(input("Clearance Level (1-10): "))
            except:
                level = 1

            ok, msg = db.create_user(username, pw_hash, level)
            print(f"Result: {msg}")

            # Direkt fragen, ob Kit erstellt werden soll
            ask_deploy = input("Generate Field Kit now? (y/n): ")
            if ask_deploy.lower() == 'y':
                generate_kit(username)

            input("\nPress ENTER to continue...")

        elif choice == "3":
            username = input("Enter Codename to terminate: ")
            confirm = input(f"Are you sure you want to delete {username}? (y/n): ")
            if confirm.lower() == 'y':
                db.delete_user(username)
                print("Agent terminated.")
            input("Press ENTER...")

        elif choice == "4":  # <--- NEU
            username = input("Enter Agent Codename for deployment: ")
            # Check ob User existiert
            user = db.get_user(username)
            if user:
                generate_kit(username)
            else:
                print(f"{Colors.FAIL}User not found in database.{Colors.ENDC}")
            input("Press ENTER...")

        elif choice == "5":
            sys.exit()


if __name__ == "__main__":
    main_menu()