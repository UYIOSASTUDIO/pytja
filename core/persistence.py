import sqlite3
import os
from config import DATA_STORE
from utils.helpers import get_timestamp


class PersistenceLayer:
    def __init__(self, security_manager):
        self.sec = security_manager
        # Wir nutzen eine SQL-Datei statt JSON
        self.db_path = "ghost_storage.db"
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        # NEU: Spalte lock_pass hinzugefügt
        cursor.execute('''
                       CREATE TABLE IF NOT EXISTS file_system
                       (
                           path
                           TEXT
                           PRIMARY
                           KEY,
                           name
                           TEXT,
                           owner
                           TEXT,
                           is_folder
                           INTEGER,
                           content
                           BLOB,
                           lock_pass
                           TEXT,
                           created_at
                           REAL
                       )
                       ''')

        # Tabelle für Benutzerkonten
        cursor.execute('''
                       CREATE TABLE IF NOT EXISTS users
                       (
                           username
                           TEXT
                           PRIMARY
                           KEY,
                           password_hash
                           BLOB,
                           role_level
                           INTEGER,
                           is_active
                           INTEGER,
                           last_login
                           TEXT,
                           created_at
                           TEXT
                       )
                       ''')
        conn.commit()
        conn.close()

    def save_node(self, node, path):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        encrypted_content = b""
        if not node.is_folder:
            encrypted_content = self.sec.encrypt_data(node.content)

        # NEU: node.lock_pass wird mitgespeichert
        cursor.execute('''
            INSERT OR REPLACE INTO file_system (path, name, owner, is_folder, content, lock_pass, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (path, node.name, node.owner, 1 if node.is_folder else 0, encrypted_content, node.lock_pass,
              node.created_at))

        conn.commit()
        conn.close()

    def load_all(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # NEU: lock_pass wird mitgeladen
        cursor.execute("SELECT path, name, owner, is_folder, content, lock_pass, created_at FROM file_system")
        rows = cursor.fetchall()
        conn.close()

        restored_data = []
        for row in rows:
            path, name, owner, is_folder_int, enc_content, lock_pass, created_at = row

            decrypted_content = ""
            if not is_folder_int and enc_content:
                try:
                    decrypted_content = self.sec.decrypt_data(enc_content)
                except:
                    decrypted_content = "[DECRYPTION ERROR]"

            restored_data.append({
                "path": path,
                "name": name,
                "owner": owner,
                "is_folder": bool(is_folder_int),
                "content": decrypted_content,
                "lock_pass": lock_pass,  # NEU
                "created_at": created_at
            })

        return restored_data

    def delete_node(self, path):
        """Löscht einen Node aus der DB"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        # Löscht den Node UND alle Unterordner (SQL LIKE Query)
        cursor.execute("DELETE FROM file_system WHERE path = ? OR path LIKE ?", (path, path + "/%"))
        conn.commit()
        conn.close()

# --- USER MANAGEMENT ---

    def create_user(self, username, password_hash, role_level=1):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO users (username, password_hash, role_level, is_active, created_at)
                VALUES (?, ?, ?, 1, ?)
            ''', (username, password_hash, role_level, get_timestamp()))
            conn.commit()
            return True, "User created."
        except sqlite3.IntegrityError:
            return False, "Username already exists."
        finally:
            conn.close()

    def get_user(self, username):
        """Holt User-Daten (inklusive Hash) für den Login"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT username, password_hash, role_level, is_active FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        conn.close()
        return row

    def list_users(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT username, role_level, is_active, last_login FROM users")
        rows = cursor.fetchall()
        conn.close()
        return rows

    def delete_user(self, username):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE username = ?", (username,))
        conn.commit()
        conn.close()
        return True

    def get_used_space(self, user_id):
        """Berechnet den belegten Speicherplatz (Summe der Blobs)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        # Wir summieren die Länge der verschlüsselten BLOBs
        cursor.execute("SELECT SUM(LENGTH(content)) FROM file_system WHERE owner = ?", (user_id,))
        result = cursor.fetchone()[0]
        conn.close()
        return result if result else 0

    def update_user_password(self, username, new_hash):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password_hash = ? WHERE username = ?", (new_hash, username))
        conn.commit()
        conn.close()
        return True