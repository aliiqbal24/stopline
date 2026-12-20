FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    cups-daemon cups-client python3-cups python3-reportlab \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -o lp -g lp -m 0750 /srv/printed \
 && mkdir -p /usr/share/cups/banners
COPY stopline /usr/lib/cups/backend/stopline
RUN chmod 0755 /usr/lib/cups/backend/stopline
COPY *.py *.ttf /opt/
CMD ["/usr/sbin/cupsd", "-f"]
