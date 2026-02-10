import time
import os
import io
import zipfile
import contextlib
from config import DEFAULT_QUOTA
from core.persistence import PersistenceLayer


class FileNode:
    # NEU: lock_pass Parameter im init
    def __init__(self, name, owner, is_folder=False, content="", lock_pass=None, created_at=None):
        self.name = name
        self.owner = owner
        self.is_folder = is_folder
        self.content = content
        self.lock_pass = lock_pass # Speichert das Passwort (None = kein Schutz)
        self.created_at = created_at if created_at else time.time()
        self.children = {}
        self.parent = None


class VirtualFileSystem:
    def __init__(self, user_id, security_manager):
        self.user_id = user_id
        # Wir verbinden die Datenbank
        self.db = PersistenceLayer(security_manager)

        self.root = FileNode("/", "SYSTEM", is_folder=True)
        self.current_node = self.root
        self.path_stack = ["/"]

        self.reload_tree()

    def get_cwd(self):
        # Gibt den aktuellen Pfad als String zurück (z.B. /secret/plans)
        path = "/" + "/".join(self.path_stack[1:])
        if path.endswith("/") and len(path) > 1:
            return path[:-1]
        return path

    def get_abs_path(self, node_name):
        """Hilfsfunktion: Baut den absoluten Pfad für die DB"""
        cwd = self.get_cwd()
        if cwd == "/":
            return "/" + node_name
        return cwd + "/" + node_name

    def reload_tree(self):
        """Baut den Baum aus der Datenbank neu auf"""
        data = self.db.load_all()

        # Reset Root Children
        self.root.children = {}

        # Wir müssen die Pfade sortieren, damit Ordner vor Dateien angelegt werden
        # Ein einfacher Weg ist, sie nach Pfadlänge zu sortieren
        data.sort(key=lambda x: len(x['path'].split('/')))

        for item in data:
            if item['path'] == "/": continue  # Root überspringen

            # Pfad zerlegen um Parent zu finden
            parts = item['path'].strip("/").split("/")
            node_name = parts[-1]

            # Wir simulieren das Navigieren zum Parent
            parent_node = self.root
            # Wenn es tiefer verschachtelt ist (z.B. /a/b/c)
            for part in parts[:-1]:
                if part in parent_node.children:
                    parent_node = parent_node.children[part]

            # Node erstellen
            new_node = FileNode(item['name'], item['owner'], item['is_folder'], item['content'], item['lock_pass'], item['created_at'])
            new_node.parent = parent_node
            parent_node.children[node_name] = new_node

    # --- OPERATIONEN ---

        # Neuer Parameter: system_override
    def create(self, name, is_folder=False, content="", lock_pass=None, system_override=False):
        from config import ALLOWED_TEXT_EXTENSIONS

        if not is_folder and not system_override:  # Nur prüfen wenn User tippt
            if "." not in name:
                name += ".txt"

            _, ext = os.path.splitext(name)
            if ext.lower() not in ALLOWED_TEXT_EXTENSIONS:
                return False, f"SECURITY ALERT: Extension '{ext}' gesperrt für manuelle Erstellung."

            # 4. Inhalt muss bei Text-Files auch Text sein (String)
            if isinstance(content, bytes):
                # Wenn Bytes kommen (durch Upload), ist der Check oben egal,
                # da create() auch von upload() genutzt wird.
                # Wir müssen unterscheiden, wer create aufruft.
                pass
                # -------------------------------------------

        if name in self.current_node.children:
            return False, "Existiert bereits."

        node = FileNode(name, self.user_id, is_folder, content, lock_pass=lock_pass)
        node.parent = self.current_node
        self.current_node.children[name] = node

        abs_path = self.get_abs_path(name)
        self.db.save_node(node, abs_path)

        msg = f"Erstellt: {name}"
        if lock_pass: msg += " [LOCKED]"
        return True, msg

    def delete(self, name):
        if name not in self.current_node.children:
            return False, "Datei nicht gefunden."

        target = self.current_node.children[name]

        if target.owner != self.user_id and target.owner != "SYSTEM":
            return False, "ACCESS DENIED: Nur der Ersteller kann dies löschen."

        # Aus RAM löschen
        del self.current_node.children[name]

        # Aus DB löschen
        abs_path = self.get_abs_path(name)
        self.db.delete_node(abs_path)

        return True, "Gelöscht."

    def change_dir(self, path):
        if path == "..":
            if self.current_node.parent:
                self.current_node = self.current_node.parent
                self.path_stack.pop()
            return True, ""

        if path in self.current_node.children:
            target = self.current_node.children[path]
            if target.is_folder:
                self.current_node = target
                self.path_stack.append(path)
                return True, ""
            else:
                return False, "Ist kein Verzeichnis."
        return False, "Verzeichnis nicht gefunden."

    def update_file_content(self, name, new_content):
        if name in self.current_node.children:
            node = self.current_node.children[name]
            node.content = new_content

            # Update in DB
            abs_path = self.get_abs_path(name)
            self.db.save_node(node, abs_path)
            return True
        return False

    def list_items(self, show_hidden=False):
        all_items = list(self.current_node.children.values())

        filtered_items = []
        for item in all_items:
            # Logik: Wenn Name mit '.' beginnt UND show_hidden False ist -> überspringen
            if item.name.startswith(".") and not show_hidden:
                continue
            filtered_items.append(item)

        filtered_items.sort(key=lambda x: x.created_at)
        return filtered_items

    # NEU: Helper um Node zu holen (für Passwort Check im Terminal)
    def get_node(self, name):
        if name in self.current_node.children:
            return self.current_node.children[name]
        return None

    # --- NAVIGATION (NEU) ---

    def resolve_path(self, path_str):
        """
        Nimmt einen Pfad-String (absolut oder relativ) und gibt den Ziel-Node zurück.
        Gibt None zurück, wenn der Pfad ungültig ist.
        """
        if not path_str: return None
        if path_str == "/": return self.root

        # 1. Startpunkt bestimmen
        if path_str.startswith("/"):
            # Absoluter Pfad: Start bei Root
            current = self.root
            # Split und leere Strings entfernen (bei // oder startendem /)
            parts = [p for p in path_str.split("/") if p]
        else:
            # Relativer Pfad: Start hier
            current = self.current_node
            parts = [p for p in path_str.split("/") if p]

        # 2. Durchlaufen
        for part in parts:
            if part == ".":
                continue  # Bleibt hier
            elif part == "..":
                if current.parent:
                    current = current.parent
            else:
                # Suche Kind-Element
                if part in current.children:
                    current = current.children[part]
                else:
                    return None  # Pfad unterbrochen

        return current

    def set_dir(self, node):
        """
        Setzt das Arbeitsverzeichnis auf den übergebenen Node
        und rekonstruiert den Pfad-Stack für die Anzeige.
        """
        if not node.is_folder:
            return False, "Ist kein Verzeichnis."

        self.current_node = node

        # 3. Stack neu aufbauen (Backtracking bis Root)
        # Wir klettern von unten nach oben, um den Pfad zu bauen
        new_stack = []
        temp = node
        while temp.parent:  # Solange wir nicht bei Root sind
            new_stack.insert(0, temp.name)
            temp = temp.parent

        new_stack.insert(0, "/")  # Root ist immer Basis
        self.path_stack = new_stack

        return True, "OK"

    # --- UPLOAD LOGIC ---

    def import_from_host(self, host_path):
        """Hauptmethode für Upload (Datei oder Ordner)"""
        if not os.path.exists(host_path):
            return False, "Host-Pfad nicht gefunden."

        # Check Quota vor Start (Grobe Schätzung)
        used = self.db.get_used_space(self.user_id)
        if used >= DEFAULT_QUOTA:
            return False, "Speicherplatz voll!"

        if os.path.isdir(host_path):
            return self._upload_folder_recursive(host_path)
        else:
            return self._upload_file(host_path)

    def _upload_file(self, host_file_path):
        try:
            filename = os.path.basename(host_file_path)
            # Binary Read Mode ('rb') ist essenziell für Bilder/PDFs
            with open(host_file_path, "rb") as f:
                content_bytes = f.read()

            # Quota Check (Exakt)
            current_usage = self.db.get_used_space(self.user_id)
            if current_usage + len(content_bytes) > DEFAULT_QUOTA:
                return False, f"Quota Exceeded. Datei {filename} zu groß."

            # Erstellen im VFS (nutzt existierende create logik, aber mit bytes)
            # Wir speichern Bytes direkt im content
            self.create(filename, is_folder=False, content=content_bytes, system_override=True)
            return True, f"Uploaded: {filename}"
        except Exception as e:
            return False, str(e)

    def _upload_folder_recursive(self, host_dir_path):
        """Lädt Ordner rekursiv hoch"""
        folder_name = os.path.basename(os.path.normpath(host_dir_path))

        # 1. Den Ordner im VFS erstellen
        self.create(folder_name, is_folder=True)

        # 2. In den neuen VFS Ordner wechseln (virtuell)
        original_node = self.current_node
        self.change_dir(folder_name)

        count = 0
        # 3. Host Ordner durchlaufen
        for item in os.listdir(host_dir_path):
            full_path = os.path.join(host_dir_path, item)

            if os.path.isdir(full_path):
                # Rekursion!
                self._upload_folder_recursive(full_path)
            else:
                self._upload_file(full_path)
                count += 1

        # 4. Zurück zum Ursprung
        self.current_node = original_node
        self.path_stack.pop()  # Stack korrigieren

        return True, f"Uploaded Folder '{folder_name}' with contents."

    # --- DOWNLOAD LOGIC ---

    def export_to_host(self, vfs_name, host_dest_path):
        """Hauptmethode für Download"""
        if vfs_name not in self.current_node.children:
            return False, "Datei/Ordner im VFS nicht gefunden."

        node = self.current_node.children[vfs_name]

        # Sicherheit: Lock Check
        if hasattr(node, 'lock_pass') and node.lock_pass:
            return False, "Geschützt! Entsperre es zuerst (feature not implemented yet for download)."

        if node.is_folder:
            return self._download_folder_recursive(node, host_dest_path)
        else:
            return self._download_file(node, host_dest_path)

    def _download_file(self, node, host_dest_path):
        try:
            # Wenn Ziel ein Ordner ist, Dateinamen anhängen
            if os.path.isdir(host_dest_path):
                final_path = os.path.join(host_dest_path, node.name)
            else:
                final_path = host_dest_path

            # Inhalt ist decrypted bytes (dank Security Update)
            # Wenn Inhalt ein String war (alte Textnachrichten), müssen wir encoden
            data_to_write = node.content
            if isinstance(data_to_write, str):
                data_to_write = data_to_write.encode('utf-8')

            with open(final_path, "wb") as f:
                f.write(data_to_write)

            return True, f"Downloaded to {final_path}"
        except Exception as e:
            return False, str(e)

    def _download_folder_recursive(self, node, host_base_path):
        # 1. Ordner auf Host erstellen
        new_host_dir = os.path.join(host_base_path, node.name)
        os.makedirs(new_host_dir, exist_ok=True)

        # 2. Kinder durchlaufen
        # Wir müssen die Kinder aus der DB laden, falls sie nicht im RAM sind?
        # In unserer Architektur sind sie im RAM durch 'reload_tree'.

        for child_name, child_node in node.children.items():
            if child_node.is_folder:
                self._download_folder_recursive(child_node, new_host_dir)
            else:
                self._download_file(child_node, new_host_dir)

        return True, f"Exported folder {node.name}"

    # --- FILE OPERATIONS (CP / MV) ---

    def get_size(self, node):
        """Berechnet die Größe rekursiv."""
        if not node.is_folder:
            return len(node.content)

        # Wenn Ordner: Summe aller Kinder
        total = 0
        for child in node.children.values():
            total += self.get_size(child)
        return total

    def copy_node(self, source_name, dest_path_str):
        """Kopiert Datei oder Ordner (rekursiv)."""
        # 1. Quelle finden
        if source_name not in self.current_node.children:
            return False, "Quelle nicht gefunden."
        source_node = self.current_node.children[source_name]

        # 2. Ziel bestimmen
        # Ist das Ziel ein Ordner? (z.B. cp file.txt /backup/)
        target_dir = self.resolve_path(dest_path_str)
        new_name = source_name

        if target_dir and target_dir.is_folder:
            # Fall A: Kopiere IN einen existierenden Ordner
            parent_node = target_dir
        else:
            # Fall B: Kopiere und benenne um (z.B. cp file.txt file_copy.txt)
            # Hier ist dest_path_str der neue Name im aktuellen Ordner
            parent_node = self.current_node
            new_name = dest_path_str

        # Check ob Ziel schon existiert
        if new_name in parent_node.children:
            return False, f"Ziel '{new_name}' existiert bereits."

        # 3. Rekursive Kopier-Logik starten
        self._recursive_copy(source_node, parent_node, new_name)

        return True, f"Kopiert nach {new_name}"

    def _recursive_copy(self, node, parent_node, new_name):
        """Hilfsmethode für Deep Copy"""
        # Neue Node erstellen (Content kopieren!)
        # Wichtig: Wir übergeben system_override=True an create,
        # damit Extensions wie .exe mitkopiert werden können.

        # Temporär parent wechseln für create
        original_current = self.current_node
        self.current_node = parent_node

        # Erstellen (speichert auch in DB)
        self.create(new_name, is_folder=node.is_folder, content=node.content, lock_pass=node.lock_pass,
                    system_override=True)

        new_node = parent_node.children[new_name]

        # Wenn Ordner, dann Kinder kopieren
        if node.is_folder:
            for child in node.children.values():
                self._recursive_copy(child, new_node, child.name)

        # Reset parent
        self.current_node = original_current

    def move_node(self, source_name, dest_path_str):
        """Verschiebt oder benennt um."""
        if source_name not in self.current_node.children:
            return False, "Quelle nicht gefunden."

        source_node = self.current_node.children[source_name]

        # Ziel Logik (wie bei Copy)
        target_dir = self.resolve_path(dest_path_str)
        new_name = source_name
        new_parent = self.current_node

        if target_dir and target_dir.is_folder:
            # Move into folder
            new_parent = target_dir
        else:
            # Rename (im selben Ordner oder neuer Name)
            # Wir unterstützen aktuell einfaches Rename im selben Ordner
            # oder komplexe Pfade, wenn Ziel nicht existiert
            if "/" in dest_path_str:
                # Komplexer Pfad (noch nicht implementiert für simplen Move)
                return False, "Bitte erst cd zum Zielordner machen oder absoluten Pfad nutzen."
            new_name = dest_path_str

        if new_name in new_parent.children:
            return False, "Ziel existiert bereits."

        # DB UPDATE LOGIK:
        # Move ist in SQL komplex (wegen Primary Key Path).
        # Einfachste sichere Methode: Copy Node -> Delete Old Node

        # 1. Kopieren
        self._recursive_copy(source_node, new_parent, new_name)

        # 2. Altes Löschen (Delete Logic aus VFS nutzen)
        self.delete(source_name)

        return True, f"Moved/Renamed to {new_name}"

    # --- INTELLIGENCE (SEARCH) ---

    def find_items(self, query, start_node=None):
        """Sucht rekursiv nach Dateinamen, die 'query' enthalten."""
        results = []
        node = start_node if start_node else self.current_node

        # Check current level
        for child in node.children.values():
            # Case-insensitive search
            if query.lower() in child.name.lower():
                # Wir speichern den Pfad und den Node
                path = self._get_node_path(child)
                results.append((path, child))

            # Rekursion
            if child.is_folder:
                results.extend(self.find_items(query, child))

        return results

    def grep_content(self, query, start_node=None):
        """Durchsucht den INHALT von Textdateien."""
        results = []
        node = start_node if start_node else self.current_node

        for child in node.children.values():
            if child.is_folder:
                results.extend(self.grep_content(query, child))
            else:
                # Nur Text durchsuchen, keine Binaries
                if isinstance(child.content, str):
                    if query.lower() in child.content.lower():
                        path = self._get_node_path(child)
                        results.append((path, child))

        return results

    def _get_node_path(self, node):
        """Hilfsfunktion: Rekonstruiert den vollen Pfad eines Nodes."""
        path = []
        curr = node
        while curr.parent:
            path.insert(0, curr.name)
            curr = curr.parent
        return "/" + "/".join(path)

    # --- UTILITIES (ZIP / EXEC) ---

    def zip_folder(self, folder_name, output_filename=None):
        """Komprimiert einen VFS-Ordner in eine ZIP-Datei (im Speicher)."""
        if folder_name not in self.current_node.children:
            return False, "Ordner nicht gefunden."

        node = self.current_node.children[folder_name]
        if not node.is_folder:
            return False, "Quelle ist kein Ordner."

        if not output_filename:
            output_filename = folder_name + ".zip"

        # Wir erstellen das Zip im RAM (BytesIO)
        mem_zip = io.BytesIO()

        try:
            with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                # Rekursiv durchlaufen
                self._add_to_zip(zf, node, "")

            # Das fertige Zip als Datei im VFS speichern
            zip_bytes = mem_zip.getvalue()

            # System Override nutzen, da .zip evtl. nicht in Whitelist ist
            self.create(output_filename, is_folder=False, content=zip_bytes, system_override=True)
            return True, f"Created archive: {output_filename} ({len(zip_bytes)} bytes)"

        except Exception as e:
            return False, str(e)

    def _add_to_zip(self, zf, node, path_prefix):
        """Rekursiver Helfer für Zip."""
        # Pfad im Zip aufbauen
        current_path = os.path.join(path_prefix, node.name)

        if node.is_folder:
            for child in node.children.values():
                self._add_to_zip(zf, child, current_path)
        else:
            # Dateiinhalt schreiben
            # Zip erwartet Bytes oder String.
            data = node.content
            if isinstance(data, str):
                data = data.encode('utf-8')

            # Schreiben: (filename_inside_zip, data)
            zf.writestr(current_path, data)

    def unzip_file(self, filename):
        if filename not in self.current_node.children: return False, "Datei fehlt."
        node = self.current_node.children[filename]
        if not isinstance(node.content, bytes): return False, "Kein Binary."

        try:
            mem_zip = io.BytesIO(node.content)
            with zipfile.ZipFile(mem_zip, 'r') as zf:
                for file_info in zf.infolist():
                    if file_info.filename.endswith('/'): continue  # Ordner-Eintrag ignorieren

                    path_parts = file_info.filename.split('/')
                    fname = path_parts[-1]
                    dirs = path_parts[:-1]

                    # Ziel-Ordner finden/erstellen
                    target_node = self.current_node
                    for d in dirs:
                        if not d: continue
                        if d not in target_node.children:
                            # Manueller Create ohne DB Save (Performance) oder mit?
                            # Mit DB Save ist sicherer.
                            new_dir = FileNode(d, self.user_id, is_folder=True)
                            new_dir.parent = target_node
                            target_node.children[d] = new_dir
                            # Save in DB
                            abs_p = self.get_abs_path(d)  # Das ist hier tricky, da wir Pfad bauen müssen
                            # Vereinfachung: Wir nutzen self.create() und wechseln hin und her
                            # Das ist sicherer.
                        target_node = target_node.children[d]

                    # Inhalt lesen
                    content = zf.read(file_info.filename)
                    # Text-Decode Versuch
                    try:
                        content.decode('utf-8')  # Nur Test
                        from config import ALLOWED_TEXT_EXTENSIONS
                        _, ext = os.path.splitext(fname)
                        if ext in ALLOWED_TEXT_EXTENSIONS:
                            content = content.decode('utf-8')
                    except:
                        pass

                    # Datei im Ziel-Node erstellen
                    # Da create() immer auf self.current_node arbeitet, müssen wir kurz tricksen
                    # oder create() anpassen. Tricksen:
                    temp_curs = self.current_node
                    self.current_node = target_node
                    self.create(fname, is_folder=False, content=content, system_override=True)
                    self.current_node = temp_curs

            return True, "Extracted."
        except Exception as e:
            return False, str(e)

    # Korrigierte Logik für Unzip Traversierung (ersetze den Loop oben damit):
    def _safe_unzip_create(self, zf):
        pass  # (Logik wird direkt in unzip_file integriert, siehe unten)

    def chmod(self, name, lock_pass=None):
        """Ändert den Passwort-Schutz einer Datei."""
        if name not in self.current_node.children: return False, "Datei fehlt."
        node = self.current_node.children[name]

        # Nur Owner oder Admin darf ändern
        if node.owner != self.user_id: return False, "Permission Denied."

        node.lock_pass = lock_pass  # None = entsperren
        abs_path = self.get_abs_path(name)
        self.db.save_node(node, abs_path)
        return True, "Permissions updated."

    def chown(self, name, new_owner):
        """Übergibt den Besitz einer Datei an einen anderen Agenten."""
        if name not in self.current_node.children: return False, "Datei fehlt."
        node = self.current_node.children[name]

        if node.owner != self.user_id: return False, "Permission Denied."

        node.owner = new_owner
        abs_path = self.get_abs_path(name)
        self.db.save_node(node, abs_path)
        return True, f"Ownership transferred to {new_owner}."