#!/usr/bin/python3 -u
# argument "-u": force the stdout and stderr streams to be unbuffered

import time
import os
from datetime import datetime

def log(message):
	print(datetime.now().strftime('%Y-%m-%d %H:%M:%S'), message)

def get_tunnels():
    # Get unix sockets from /proc/net/unix.
    # Example content:
    # Num       RefCount Protocol Flags    Type St Inode Path
    # 0000000000000000: 00000002 00000000 00010000 0001 01 1066190 /t/trainee01.sock
    # 0000000000000000: 00000003 00000000 00000000 0001 03 1066177
    tunnels = set()
    try:
        with open('/proc/net/unix', 'r') as f:
            for line in f:
                if '/t/' in line:
                    path = line.split()[-1]
                    tunnels.add(path)
    except FileNotFoundError:
        pass
    return tunnels

def main():
    # Initialize previous output
    prev_tunnels = set()

    while True:
        # Get current output
        current_tunnels = get_tunnels()

        # Compare current output with previous output and print new lines
        new_tunnels = current_tunnels - prev_tunnels
        for tunnel in new_tunnels:
            log(f"New tunnel: {tunnel}")

        # Compare previous output with current output and print closed tunnels
        closed_tunnels = prev_tunnels - current_tunnels
        for tunnel in closed_tunnels:
            log(f"Closed tunnel: {tunnel}")
            try:
                os.remove(tunnel)
            except FileNotFoundError:
                pass

        # Update previous output
        prev_tunnels = current_tunnels

        # Wait for 1 second
        time.sleep(1)

if __name__ == "__main__":
    main()
