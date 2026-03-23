#!/usr/bin/env python3
import os
import pty
import select
import sys
import termios
import tty
import signal

def translate(line):
    return f"TRANSLATED({line.strip()})\r\n"

def main():
    master_fd, slave_fd = pty.openpty()

    pid = os.fork()
    if pid == 0:
        os.close(master_fd)
        os.setsid()
        import fcntl
        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        if slave_fd > 2:
            os.close(slave_fd)
        dummy = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_dummy.py")
        os.execv(sys.executable, [sys.executable, dummy])
        sys.exit(1)

    os.close(slave_fd)
    
    # put stdin in raw mode so we see each byte as typed
    old_tty = termios.tcgetattr(sys.stdin.fileno())
    try:
        tty.setraw(sys.stdin.fileno())
        _proxy_loop(master_fd, translate)
    finally:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_tty)

    os.waitpid(pid, 0)

def _proxy_loop(master_fd: int, translate_fn):
    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    line_buf = b""

    while True:
        try:
            rfds, _, _ = select.select([master_fd, stdin_fd], [], [], 0.05)
        except (select.error, ValueError):
            break

        # PTY output -> our stdout
        if master_fd in rfds:
            try:
                data = os.read(master_fd, 4096)
            except OSError:
                break
            if not data:
                break
            os.write(stdout_fd, data)

        # Our stdin -> PTY
        if stdin_fd in rfds:
            try:
                ch = os.read(stdin_fd, 1)
            except OSError:
                break
            if not ch:
                break

            if ch in (b"\r", b"\n"):
                if line_buf and translate_fn is not None:
                    # Echo newline locally
                    os.write(stdout_fd, b"\r\n")
                    text = line_buf.decode("utf-8", errors="replace")
                    
                    # DO NOT send original. Send translated string.
                    # We might need to handle multiline or something, but let's test this
                    translated = translate_fn(text)
                    to_send = translated.encode("utf-8")
                else:
                    to_send = line_buf + ch
                line_buf = b""
                os.write(master_fd, to_send)
            elif ch == b"\x7f" or ch == b"\x08":
                if line_buf:
                    # Echo backspace locally
                    os.write(stdout_fd, b"\x08 \x08")
                    line_buf = line_buf[:-1]
                # Do NOT send to PTY so it doesn't process half-words? Wait, if we don't send to PTY, it doesn't know we typed it.
            elif ch[0] < 0x20 or ch == b"\x1b":
                if line_buf:
                    os.write(master_fd, line_buf)
                    line_buf = b""
                os.write(master_fd, ch)
            else:
                line_buf += ch
                # Echo locally
                os.write(stdout_fd, ch)
                # DO NOT send to PTY if we are buffering for translation

if __name__ == "__main__":
    main()
