FROM docker.io/library/alpine:latest

RUN apk add --no-cache openssh shadow python3
# Add ssh login user and set empty password:
RUN adduser -h /home/user -s /bin/sh -D user && passwd -d user

COPY openssh/sshd_config /etc/ssh/sshd_config

COPY \
    openssh/entrypoint.sh \
    openssh/list_tunnels \
    openssh/monitor_tunnels.py \
    /usr/local/bin/
RUN chmod +x \
    /usr/local/bin/entrypoint.sh \
    /usr/local/bin/list_tunnels \
    /usr/local/bin/monitor_tunnels.py

EXPOSE 22

CMD ["/usr/local/bin/entrypoint.sh"]
