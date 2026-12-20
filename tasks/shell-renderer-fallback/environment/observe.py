import subprocess
import sys

shell = subprocess.Popen(sys.argv[1:], stdout=3, stderr=subprocess.PIPE)
for line in shell.stderr:
    sys.stderr.buffer.write(line)
    sys.stderr.buffer.flush()
print(shell.wait())
