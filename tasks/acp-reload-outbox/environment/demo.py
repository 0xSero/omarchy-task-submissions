from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "agent state.db"
    db = sqlite3.connect(path)
    db.executescript(Path(__file__).with_name("schema.sql").read_text())
    db.execute("INSERT INTO agents VALUES ('desk','a','hermes',0,'/home/demo/Two Words')")
    db.execute("INSERT INTO events VALUES ('desk','a',7,180,'error','ACP agent disconnected')")
    db.execute("INSERT INTO events VALUES ('desk','a',8,160,'ready','Reconnected')")
    db.commit()
    db.close()
    subprocess.run([sys.executable, "recover.py", str(path), "desk", "200", "4"], check=True)
