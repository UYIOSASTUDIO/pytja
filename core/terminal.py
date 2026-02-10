import sys
import os
import io
import time
import bcrypt
import getpass
import tempfile
import contextlib
from config import Colors, APP_NAME
from utils.helpers import format_file_date, format_size

def secure_delete(path):
    """Überschreibt die Datei mehrfach mit Müll, bevor sie gelöscht wird."""
    if os.path.exists(path):
        length = os.path.getsize(path)
        with open(path, "wb") as f:
            # 1. Mit Nullen überschreiben
            f.write(b'\x00' * length)
            f.flush()
            os.fsync(f.fileno())  # Erzwingt Schreiben auf Disk

            # 2. Mit Random Bytes überschreiben
            f.seek(0)
            f.write(os.urandom(length))
            f.flush()
            os.fsync(f.fileno())

        # 3. Datei löschen
        os.remove(path)

class Terminal:
    def __init__(self, vfs, user_id):
        self.vfs = vfs
        self.user_id = user_id
        self.running = True

    def clear_screen(self):
        os.system('cls' if os.name == 'nt' else 'clear')

    def print_banner(self):
        self.clear_screen()
        print(f"{Colors.WHITE}{Colors.BOLD}")

        print(r"""
                         __                    
                        /\ \__   __            
          _____   __  __\ \ ,_\ /\_\     __     
         /\ '__`\/\ \/\ \\ \ \/ \/\ \  /'__`\   
         \ \ \L\ \ \ \_\ \\ \ \_ \ \ \/\ \L\.\_ 
          \ \ ,__/\/`____ \\ \__\_\ \ \ \__/.\_\
           \ \ \/  `/___/> \\/__/\ \_\ \/__/\/_/
            \ \_\     /\___/    \ \____/        
             \/_/     \/__/      \/___/         
        """)

        print(f"        SECURE LINK V2.0 // USER: {self.user_id}")
        print(f"{Colors.ENDC}")

    def start(self):
        self.print_banner()
        while self.running:
            try:
                cwd = self.vfs.get_cwd()
                # Prompt anzeigen
                print(
                    f"{Colors.BLUE}┌──({Colors.FAIL}{self.user_id}㉿ghost{Colors.BLUE})-[{Colors.ENDC}{cwd}{Colors.BLUE}]")
                cmd_input = input(f"└─${Colors.ENDC} ").strip()

                if not cmd_input: continue

                # --- COMMAND CHAINING LOGIC (&&) ---
                # Wir splitten den Input am '&&' Operator
                chained_commands = cmd_input.split("&&")

                for raw_cmd in chained_commands:
                    # --- REDIRECTION LOGIC (>) ---
                    output_file = None
                    append_mode = False

                    if ">>" in raw_cmd:
                        parts = raw_cmd.split(">>")
                        raw_cmd = parts[0]
                        output_file = parts[1].strip()
                        append_mode = True
                    elif ">" in raw_cmd:
                        parts = raw_cmd.split(">")
                        raw_cmd = parts[0]
                        output_file = parts[1].strip()
                        append_mode = False
                    # -----------------------------

                    parts = raw_cmd.strip().split()
                    if not parts: continue

                    cmd = parts[0].lower()
                    args = parts[1:]

                    if output_file:
                        f = io.StringIO()
                        with contextlib.redirect_stdout(f):
                            success = self.execute(cmd, args)

                        output_content = f.getvalue()

                        # Jetzt schreiben wir den Output in die Datei (im VFS!)
                        # Wir nutzen system_override, damit wir Text einfach schreiben können

                        # Problem: Wenn append_mode, müssen wir erst lesen
                        final_content = output_content
                        if append_mode:
                            if output_file in self.vfs.current_node.children:
                                old_node = self.vfs.current_node.children[output_file]
                                if isinstance(old_node.content, str):
                                    final_content = old_node.content + output_content

                        # Speichern
                        self.vfs.create(output_file, is_folder=False, content=final_content, system_override=True)

                        # Bei Fehler trotzdem Output zeigen (optional)
                        if not success:
                            print(f"{Colors.FAIL}Command failed, but output saved.{Colors.ENDC}")

                    else:
                        # Normaler Modus (Ausgabe auf Screen)
                        success = self.execute(cmd, args)

                    if not success:
                        break
                # -----------------------------------

            except KeyboardInterrupt:
                print(f"\n{Colors.WARNING}Use 'exit' to logout.{Colors.ENDC}")

    def _print_tree(self, node, prefix=""):
        """Rekursive Funktion zum Zeichnen des Baums."""
        # Kinder sortieren (Ordner zuerst, dann Dateien)
        children = list(node.children.values())
        children.sort(key=lambda x: (not x.is_folder, x.name))

        count = len(children)
        for i, child in enumerate(children):
            is_last = (i == count - 1)

            # Zeichnen
            connector = "└── " if is_last else "├── "

            # Icon/Farbe
            if child.is_folder:
                icon = f"{Colors.BLUE}{child.name}/{Colors.ENDC}"
            else:
                lock = "🔒" if getattr(child, 'lock_pass', None) else ""
                icon = f"{Colors.GREEN}{child.name}{lock}{Colors.ENDC}"

            print(f"{prefix}{connector}{icon}")

            # Rekursion für Ordner
            if child.is_folder:
                extension = "    " if is_last else "│   "
                self._print_tree(child, prefix + extension)

    def execute(self, cmd, args):
        """
        Führt einen Befehl aus.
        Return: True wenn erfolgreich, False bei Fehler.
        """
        if cmd == "exit":
            self.running = False
            print("Verschlüssele Daten...")
            time.sleep(0.5)
            print("Verbindung getrennt.")
            return True  # Technisch erfolgreich, auch wenn es beendet

        elif cmd == "help":
            # Definition der Hilfe-Datenbank
            help_data = {
                "FILE OPERATIONS": {
                    "ls": ("List files", "ls [-a|-sh]"),
                    "cd": ("Change directory", "cd <path>"),
                    "mkdir": ("Create directory", "mkdir <name> [-lock <pass>]"),
                    "touch": ("Create file", "touch <name> [\"content\"] [-lock <pass>]"),
                    "cp": ("Copy file/folder", "cp <src> <dest>"),
                    "mv": ("Move/Rename", "mv <src> <dest>"),
                    "rm": ("Remove file/folder", "rm <name>"),
                    "nano": ("Edit file (System Editor)", "nano <name>"),
                    "cat": ("Print file content", "cat <name>")
                },
                "INTELLIGENCE & SEARCH": {
                    "tree": ("Show directory structure", "tree [path]"),
                    "find": ("Search file by name", "find <pattern>"),
                    "grep": ("Search content inside files", "grep <string>"),
                    "du": ("Show disk usage", "du")
                },
                "SECURITY & USER": {
                    "whoami": ("Show current user info", "whoami"),
                    "passwd": ("Change your password", "passwd"),
                    "chmod": ("Change lock status", "chmod [+lock|-lock] <file> [pass]"),
                    "chown": ("Transfer ownership", "chown <new_owner> <file>"),
                    "quota": ("Show storage usage", "quota")
                },
                "NETWORK & EXFILTRATION": {
                    "upload": ("Import from host PC", "upload <host_path>"),
                    "download": ("Export to host PC", "download <file> <host_dest>"),
                    "ping": ("Check host connectivity", "ping <host>")
                },
                "UTILITIES & WEAPONIZATION": {
                    "zip": ("Compress folder", "zip <folder> [out.zip]"),
                    "unzip": ("Extract archive", "unzip <file.zip>"),
                    "exec": ("Run Python script in memory", "exec <script.py>"),
                    "clear": ("Clear screen", "clear"),
                    "echo": ("Print text", "echo \"text\""),
                    "exit": ("Close session", "exit")
                }
            }

            print(f"\n{Colors.BOLD}{Colors.WHITE}GHOST SHELL MANUAL V2.0{Colors.ENDC}")
            print("=" * 80)

            for category, commands in help_data.items():
                print(f"\n{Colors.HEADER}[ {category} ]{Colors.ENDC}")
                for name, (desc, usage) in commands.items():
                    # Formatierung: Name (Cyan) - Beschreibung (Weiss) - Usage (Dunkel/Grau wenn möglich)
                    print(f"  {Colors.CYAN}{name:<10}{Colors.ENDC} : {desc:<30} {Colors.WARNING}→ {usage}{Colors.ENDC}")

            print("-" * 80)
            print(f"{Colors.HEADER}[ SHELL FEATURES ]{Colors.ENDC}")
            print(f"  {Colors.CYAN}Chaining{Colors.ENDC}   : cmd1 && cmd2          (Run cmd2 only if cmd1 succeeds)")
            print(f"  {Colors.CYAN}Redirect{Colors.ENDC}   : cmd > file.txt        (Save output to file)")
            print(f"  {Colors.CYAN}Append{Colors.ENDC}     : cmd >> file.txt       (Append output to file)")
            print(f"  {Colors.CYAN}History{Colors.ENDC}    : UP / DOWN Arrow Keys  (Navigate previous commands)")
            print("=" * 80 + "\n")
            return True

        elif cmd == "clear":
            self.print_banner()
            return True

        elif cmd == "ls":
            show_hidden = False
            if "-a" in args or "-sh" in args:
                show_hidden = True
            items = self.vfs.list_items(show_hidden)
            # Layout Setup (Breiter für Size)
            w_type, w_size, w_auth, w_date = 6, 10, 15, 18
            header = f"{Colors.BOLD}{'TYPE':<{w_type}} {'SIZE':<{w_size}} {'AUTHOR':<{w_auth}} {'DATE':<{w_date}} {'NAME'}{Colors.ENDC}"
            print(header)
            print("-" * 80)
            for item in items:
                type_str = "DIR" if item.is_folder else "FILE"
                if hasattr(item, 'lock_pass') and item.lock_pass: type_str += "🔒"
                date_str = format_file_date(item.created_at)
                color = Colors.BLUE if item.is_folder else Colors.GREEN
                # Größe berechnen
                raw_size = self.vfs.get_size(item)
                size_str = format_size(raw_size)
                row = f"{type_str:<{w_type}} {size_str:<{w_size}} {item.owner:<{w_auth}} {date_str:<{w_date}} {color}{item.name}{Colors.ENDC}"
                print(row)
            print(f"\n[TOTAL: {len(items)}]")
            return True

        elif cmd == "mkdir":
            if not args: print("Usage: mkdir <name> [-lock <pass>]"); return False
            name = args[0]
            lock_pass = None
            # Check for -lock flag
            if "-lock" in args:
                try:
                    idx = args.index("-lock")
                    lock_pass = args[idx + 1]
                except IndexError:
                    print("Error: Password missing after -lock");
                    return False
            ok, msg = self.vfs.create(name, is_folder=True, lock_pass=lock_pass)
            if not ok:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}")
                return False
            return True

        elif cmd == "touch":
            if not args: print("Usage: touch <name> [\"msg\"] [-lock <pass>]"); return False
            name = args[0]
            content = ""  # Standardwert leerer String
            lock_pass = None
            # 1. Check Lock Flag
            if "-lock" in args:
                try:
                    l_idx = args.index("-lock")
                    if l_idx + 1 < len(args):
                        lock_pass = args[l_idx + 1]
                        # Wir entfernen die Lock-Argumente aus der Liste,
                        # damit sie nicht als Datei-Inhalt interpretiert werden.
                        args.pop(l_idx)  # entfernt "-lock"
                        args.pop(l_idx)  # entfernt das Passwort
                    else:
                        print("Error: Password missing after -lock");
                        return False
                except ValueError:
                    pass
            # 2. Check Content (Nur wenn nach dem Bereinigen noch Args übrig sind)
            # args[0] ist der Dateiname. Alles ab args[1] ist Inhalt.
            if len(args) > 1:
                raw_content = " ".join(args[1:])
                # Anführungszeichen prüfen
                is_quoted = (raw_content.startswith('"') and raw_content.endswith('"')) or \
                            (raw_content.startswith("'") and raw_content.endswith("'"))
                if is_quoted:
                    content = raw_content[1:-1]
                else:
                    content = raw_content
            # 3. Create (system_override=False, da User-Eingabe -> Whitelist greift)
            ok, msg = self.vfs.create(name, is_folder=False, content=content, lock_pass=lock_pass)

            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}"); return False

        elif cmd == "cd":
            if not args: return False  # Nichts tun bei leerem cd
            path_input = args[0]
            # 1. Wohin will der User? Node suchen.
            target_node = self.vfs.resolve_path(path_input)
            if not target_node:
                print(f"{Colors.FAIL}Verzeichnis nicht gefunden.{Colors.ENDC}")
                return False
            if not target_node.is_folder:
                print(f"{Colors.FAIL}Das ist kein Ordner.{Colors.ENDC}")
                return False
            # 2. SECURITY CHECK (Passwort)
            # Wir prüfen nur den Zielordner auf ein Passwort.
            if not self._check_lock(target_node):
                return False
            # 3. Wechsel vollziehen
            self.vfs.set_dir(target_node)
            return True

        elif cmd == "rm":
            if not args: print("Usage: rm <name>"); return False
            ok, msg = self.vfs.delete(args[0])
            if not ok:
                print(f"{Colors.FAIL}{msg}{Colors.ENDC}")
                return False
            return True

        elif cmd == "nano":
            if not args: print("Usage: nano <filename>"); return False
            filename = args[0]

            # 1. Node suchen oder erstellen (falls noch nicht da)
            if filename not in self.vfs.current_node.children:
                # Versuchen, leere Datei zu erstellen (Prüft Extension Whitelist!)
                ok, msg = self.vfs.create(filename, is_folder=False, content="")
                if not ok:
                    print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}")
                    return False

            node = self.vfs.current_node.children[filename]

            # 2. Security Checks
            if node.is_folder:
                print(f"{Colors.FAIL}Cannot edit a directory.{Colors.ENDC}")
                return False
            if node.owner != self.user_id:
                print(f"{Colors.FAIL}Permission Denied.{Colors.ENDC}")
                return False
            if not self._check_lock(node):  # Passwort Check
                return False

            # 3. System Bridge starten
            try:
                # Inhalt holen (muss String sein für Editor)
                content = node.content
                if isinstance(content, bytes):
                    try:
                        content = content.decode('utf-8')
                    except:
                        print(f"{Colors.FAIL}Error: Cannot edit binary files with nano.{Colors.ENDC}")
                        return False

                # Temporäre Datei erstellen
                # Wir nutzen 'w+' mode für Text
                with tempfile.NamedTemporaryFile(mode='w+', delete=False, suffix=".tmp") as tmp:
                    tmp.write(content)
                    tmp_path = tmp.name

                # Den echten NANO aufrufen (Mac/Linux)
                # os.system pausiert unser Script und gibt Kontrolle an Nano
                os.system(f"nano {tmp_path}")

                # Nach dem Schließen: Inhalt wieder einlesen
                with open(tmp_path, 'r') as tmp:
                    new_content = tmp.read()

                # Temporäre Datei löschen (Aufräumen)
                secure_delete(tmp_path)

                # Änderungen speichern (VFS + DB)
                if new_content != content:
                    self.vfs.update_file_content(filename, new_content)
                    print(f"{Colors.GREEN}File updated and temp trace wiped.{Colors.ENDC}")
                else:
                    print("No changes made.")

                return True

            except Exception as e:
                print(f"{Colors.FAIL}Editor Error: {e}{Colors.ENDC}")
                return False

        elif cmd == "cat":
            if not args: print("Usage: cat <filename>"); return False
            name = args[0]
            node = self.vfs.get_node(name)
            if not node: print("Datei nicht gefunden."); return False
            if not self._check_lock(node): return False
            if node.is_folder: print("Ist ein Ordner."); return False
            print(f"\n{Colors.CYAN}--- BEGIN MESSAGE ---{Colors.ENDC}")
            content = node.content
            # CASE 1: Echte Binärdaten (Bytes)
            if isinstance(content, bytes):
                try:
                    # Versuch, es als Text zu lesen
                    decoded = content.decode('utf-8')
                    # Check auf RTF Header
                    if decoded.strip().startswith("{\\rtf"):
                        print(f"{Colors.WARNING}[WARNUNG] Dies ist eine RTF-formatierte Datei (kein Plain Text).")
                        print(f"Der Inhalt könnte unleserlich sein.{Colors.ENDC}\n")
                        print(decoded)  # Trotzdem anzeigen
                    else:
                        print(decoded)
                except UnicodeDecodeError:
                    print(f"{Colors.FAIL}[BINARY DATA PROTECTED]{Colors.ENDC}")
                    print("Diese Datei enthält Maschinencode oder ein Bild.")
                    print("Nutzen Sie 'download', um sie zu betrachten.")

            # CASE 2: String Daten (Normaler Text)
            else:
                if content.strip().startswith("{\\rtf"):
                    print(f"{Colors.WARNING}[WARNUNG] RTF-Formatierung erkannt.{Colors.ENDC}")
                print(content)
            print(f"{Colors.CYAN}--- END MESSAGE ---{Colors.ENDC}\n")
            return True

        elif cmd == "upload":
            if not args:
                print("Usage: upload <path_on_your_computer>")
                return False

            host_path = " ".join(args)  # Erlaubt Leerzeichen im Pfad
            # Entferne Anführungszeichen falls User welche nutzt
            host_path = host_path.strip('"').strip("'")

            print(f"{Colors.BLUE}Initiating secure upload...{Colors.ENDC}")
            ok, msg = self.vfs.import_from_host(host_path)

            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Upload Failed: {msg}{Colors.ENDC}"); return False

        elif cmd == "download":
            if len(args) < 2:
                print("Usage: download <filename_in_ghost> <destination_path_on_pc>")
                return False

            vfs_name = args[0]
            host_dest = " ".join(args[1:])  # Rest ist Zielpfad
            host_dest = host_dest.strip('"').strip("'")

            print(f"{Colors.BLUE}Decrypting and exporting...{Colors.ENDC}")
            ok, msg = self.vfs.export_to_host(vfs_name, host_dest)

            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Download Failed: {msg}{Colors.ENDC}"); return False

        elif cmd == "quota":
            # Extra Feature: Anzeigen wie viel Platz man noch hat
            used = self.vfs.db.get_used_space(self.user_id)
            from config import DEFAULT_QUOTA

            used_mb = used / (1024 * 1024)
            total_mb = DEFAULT_QUOTA / (1024 * 1024)
            percent = (used / DEFAULT_QUOTA) * 100

            color = Colors.GREEN if percent < 80 else Colors.FAIL
            print(f"Storage Usage: {color}{used_mb:.2f} MB / {total_mb:.2f} MB ({percent:.1f}%){Colors.ENDC}")
            return True

        elif cmd == "cp":
            if len(args) < 2:
                print("Usage: cp <source> <destination>");
                return False

            source = args[0]
            dest = args[1]

            ok, msg = self.vfs.copy_node(source, dest)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}"); return False

        elif cmd == "mv":
            if len(args) < 2:
                print("Usage: mv <source> <destination>");
                return False

            source = args[0]
            dest = args[1]

            # Move ist destruktiv, daher Passwort Check der Quelle
            if source in self.vfs.current_node.children:
                node = self.vfs.current_node.children[source]
                if not self._check_lock(node): return False

            ok, msg = self.vfs.move_node(source, dest)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}"); return False

        elif cmd == "tree":
            # Startpunkt: Aktueller Ordner oder Root (wenn "tree /" getippt wurde)
            start_node = self.vfs.current_node
            path_display = "."

            if args:
                target = self.vfs.resolve_path(args[0])
                if target and target.is_folder:
                    start_node = target
                    path_display = args[0]
                else:
                    print(f"{Colors.FAIL}Pfad ungültig oder kein Ordner.{Colors.ENDC}")
                    return False

            print(f"{Colors.BLUE}{path_display}{Colors.ENDC}")
            self._print_tree(start_node)
            return True

        elif cmd == "find":
            if not args: print("Usage: find <filename_pattern>"); return False
            query = args[0]

            print(f"Searching for '{query}'...")
            results = self.vfs.find_items(query, start_node=self.vfs.root)

            if not results:
                print("No matches found.")
            else:
                for path, node in results:
                    color = Colors.BLUE if node.is_folder else Colors.GREEN
                    print(f"{color}{path}{Colors.ENDC}")
            return True

        elif cmd == "grep":
            if not args: print("Usage: grep <content_string>"); return False
            query = " ".join(args).strip('"').strip("'")

            print(f"Deep search for content '{query}'...")
            # Wir suchen immer ab Root, um ALLES zu finden
            results = self.vfs.grep_content(query, start_node=self.vfs.root)

            if not results:
                print("No matches found in text files.")
            else:
                for path, node in results:
                    print(f"{Colors.GREEN}MATCH: {path}{Colors.ENDC}")
                    # Optional: Zeige einen Ausschnitt (Snippet)
                    lines = node.content.split('\n')
                    for i, line in enumerate(lines):
                        if query.lower() in line.lower():
                            # Zeige Zeilennummer und getrimmten Inhalt
                            print(f"  Line {i + 1}: {line.strip()[:60]}...")
            return True

        elif cmd == "du":
            # Disk Usage des aktuellen Ordners
            raw_size = self.vfs.get_size(self.vfs.current_node)
            print(f"Directory size: {Colors.BOLD}{format_size(raw_size)}{Colors.ENDC}")
            return True

        elif cmd == "zip":
            if not args: print("Usage: zip <folder_name> [output.zip]"); return False
            folder = args[0]
            out = args[1] if len(args) > 1 else None

            print(f"Compressing '{folder}'...")
            ok, msg = self.vfs.zip_folder(folder, out)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}"); return False

        elif cmd == "unzip":
            if not args: print("Usage: unzip <file.zip>"); return False
            name = args[0]
            print(f"Extracting '{name}'...")
            ok, msg = self.vfs.unzip_file(name)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}Error: {msg}{Colors.ENDC}"); return False

        elif cmd == "exec":
            # EXTREME VORSICHT: Führt Code aus!
            if not args: print("Usage: exec <script.py>"); return False
            script_name = args[0]

            node = self.vfs.get_node(script_name)
            if not node: print("Script not found."); return False
            if node.is_folder: print("Cannot execute directory."); return False

            # Code muss String sein
            code = node.content
            if isinstance(code, bytes):
                try:
                    code = code.decode('utf-8')
                except:
                    print(f"{Colors.FAIL}Binary execution not supported via exec. (Use OS loader){Colors.ENDC}")
                    return False

            print(f"{Colors.WARNING}[!] EXECUTING IN-MEMORY PYTHON KERNEL...{Colors.ENDC}")
            print("-" * 40)

            # Wir fangen den Output ab (STDOUT)
            f = io.StringIO()
            try:
                with contextlib.redirect_stdout(f):
                    # Wir geben dem Script Zugriff auf 'vfs' und 'print',
                    # damit es mit dem Ghost System interagieren kann!
                    exec_globals = {
                        "vfs": self.vfs,
                        "print": print,
                        "os": os,
                        "sys": sys
                    }
                    exec(code, exec_globals)

                output = f.getvalue()
                print(output)
                print("-" * 40)
                print(f"{Colors.GREEN}[+] Execution finished.{Colors.ENDC}")
                return True

            except Exception as e:
                print(f"{Colors.FAIL}Runtime Error: {e}{Colors.ENDC}")
                return False

        elif cmd == "whoami":
            # Zeigt User und Rechte an
            print(f"User: {Colors.BOLD}{self.user_id}{Colors.ENDC}")
            print(f"Role: Agent")  # Könnte man aus DB holen
            print(f"Session: Secure TTY")
            return True

        elif cmd == "passwd":
            # Passwort ändern
            print(f"Changing password for {self.user_id}.")
            pw1 = getpass.getpass("New Password: ")
            pw2 = getpass.getpass("Retype New Password: ")

            if pw1 != pw2:
                print(f"{Colors.FAIL}Passwords do not match.{Colors.ENDC}")
                return False

            # Hash erstellen (Code dupliziert aus Admin Tool, besser in utils auslagern)
            salt = bcrypt.gensalt()
            hashed = bcrypt.hashpw(pw1.encode('utf-8'), salt)

            self.vfs.db.update_user_password(self.user_id, hashed)
            print(f"{Colors.GREEN}Password updated successfully.{Colors.ENDC}")
            return True

        elif cmd == "chmod":
            # Usage: chmod +lock <pass> <file>  ODER chmod -lock <file>
            if len(args) < 2: print("Usage: chmod [+lock|-lock] <filename> [pass]"); return False
            mode = args[0]
            filename = args[1]

            new_pass = None
            if mode == "+lock":
                if len(args) < 3: print("Password required for lock."); return False
                new_pass = args[2]
            elif mode == "-lock":
                new_pass = None
            else:
                print("Unknown mode. Use +lock or -lock.")
                return False

            ok, msg = self.vfs.chmod(filename, new_pass)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}{msg}{Colors.ENDC}"); return False

        elif cmd == "chown":
            if len(args) < 2: print("Usage: chown <new_owner> <filename>"); return False
            new_owner = args[0]
            filename = args[1]

            ok, msg = self.vfs.chown(filename, new_owner)
            if ok:
                print(f"{Colors.GREEN}{msg}{Colors.ENDC}"); return True
            else:
                print(f"{Colors.FAIL}{msg}{Colors.ENDC}"); return False

        elif cmd == "echo":
            # Gibt Text aus (perfekt in Kombination mit >)
            msg = " ".join(args).strip('"').strip("'")
            print(msg)
            return True

        elif cmd == "ping":
            # Prüft Verbindung (Simuliert oder echt)
            if not args: print("Usage: ping <host>"); return False
            host = args[0]

            # Echter System-Ping (routed über dein VPN/Tor wenn am Mac konfiguriert)
            response = os.system(f"ping -c 3 {host}")

            if response == 0:
                return True
            else:
                print(f"{Colors.FAIL}Host unreachable.{Colors.ENDC}")
                return False

        else:
            print(f"Befehl nicht gefunden: {cmd}")
            return False

    def _check_lock(self, node):
        """Prüft, ob ein Node gesperrt ist und fragt Passwort ab."""
        if node.lock_pass:
            # Node ist gesperrt
            print(f"{Colors.WARNING}🔒 This item is password protected.{Colors.ENDC}")
            pw = input("Enter Password: ")
            if pw != node.lock_pass:
                print(f"{Colors.FAIL}Access Denied.{Colors.ENDC}")
                return False
        return True