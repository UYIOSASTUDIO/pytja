from datetime import datetime

def get_timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def format_file_date(ts):
    # Formatänderung auf: Tag/Monat/Jahr(kurz) Stunde:Minute
    # Beispiel: 08/02/26 23:34
    return datetime.fromtimestamp(ts).strftime('%d/%m/%y %H:%M')


def format_size(size_bytes):
    """Wandelt Bytes in lesbare Strings um (B, KB, MB, GB)."""
    if size_bytes == 0:
        return "0 B"

    size_name = ("B", "KB", "MB", "GB", "TB")
    i = 0
    p = size_bytes

    # Solange größer als 1024, teile durch 1024 und erhöhe Einheit
    while p >= 1024 and i < len(size_name) - 1:
        p /= 1024.0
        i += 1

    return f"{p:.1f} {size_name[i]}"