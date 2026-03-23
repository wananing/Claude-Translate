import sys
import time

while True:
    sys.stdout.write("Prompt> ")
    sys.stdout.flush()
    line = sys.stdin.readline()
    if not line:
        break
    sys.stdout.write(f"Received: {line}")
    sys.stdout.flush()
