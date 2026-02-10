import os
import sys

# System Konfiguration
APP_NAME = "GHOST SHELL"
VERSION = "3.1.0 [CLASSIFIED]"

# Pfad Simulation für den USB Stick
# In Production: "/media/usb" oder Laufwerksbuchstabe
USB_MOUNT_POINT = "usb_drive"
KEY_FILENAME = "ghost_auth.key"

# Speicherort für die Datenbank
DATA_STORE = "ghost_storage.db"

# Speicherplatz pro User in Bytes
# 100 MB = 100 * 1024 * 1024
DEFAULT_QUOTA = 100 * 1024 * 1024

# Erlaubte Endungen für Text-Erstellung (touch/edit)
ALLOWED_TEXT_EXTENSIONS = [
    '.txt', '.md', '.log', '.json', '.xml', '.yaml', '.csv', '.conf', '.ini', # Data/Config
    '.py', '.js', '.html', '.css', '.c', '.cpp', '.h', '.java', '.go', '.rs', '.php', '.sh', '.rb', '.sql' # Code
]

# Farben für das Terminal
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    WHITE = '\033[97m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'