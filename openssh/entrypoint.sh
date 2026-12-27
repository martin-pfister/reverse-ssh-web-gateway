#!/bin/sh

# Create new ssh host key if it does not yet exist:
KEY_PATH="/etc/ssh/ssh_keys/ssh_host_key"
if [ ! -f "$KEY_PATH" ]; then
  ssh-keygen -t ed25519 -f "$KEY_PATH" -N ""
fi

# Make sure that user logged in via ssh can write to "/t":
chmod 777 /t

# Rename user with UID 1000 according to environment variable:
usermod -l $CLOUDSERVER_SSH_USERNAME $(getent passwd 1000 | cut -d: -f1)

# Configure sshd to only allow user specified in environment variable:
echo "AllowUsers $CLOUDSERVER_SSH_USERNAME">/etc/ssh/sshd_config.d/allowed_user.conf

# Start monitoring filesystem for new tunnels/sockets:
/usr/local/bin/monitor_tunnels.py &

# Start sshd:
exec /usr/sbin/sshd -D -e
