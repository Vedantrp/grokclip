import json
import shutil
from pathlib import Path

q_file = Path("approved_queue.json")
b_file = Path("approved_queue_old_backup.json")
if q_file.exists():
    shutil.copy(q_file, b_file)
    q_file.write_text("[]\n", encoding="utf-8")
    print("Backed up old queue and reset approved_queue.json to []")
