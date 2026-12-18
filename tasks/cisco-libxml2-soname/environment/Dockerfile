FROM gcc:14-bookworm@sha256:5e927c284bf55a7dc796262e311a0703344f62f41f5621eb56843111b1d37e15 AS build
WORKDIR /src
COPY src/ .
RUN set -e; mkdir -p /out/legacy /out/new /out/old \
 && gcc -shared -fPIC -O2 -DXML_VERSION='"2.13.8"' -Wl,-soname,libxml2.so.2 \
      -Wl,--version-script=libxml2-legacy.map xml.c -o /out/legacy/libxml2.so.2 \
 && gcc -shared -fPIC -O2 -DXML_VERSION='"2.15.1"' -Wl,-soname,libxml2.so.16 \
      -Wl,--version-script=libxml2-16.map xml.c -o /out/new/libxml2.so.16 \
 && gcc -O2 vpn.c -L/out/legacy -l:libxml2.so.2 -o /out/vpnagentd \
 && cp /out/vpnagentd /out/vpnui \
 && gcc -O2 tool.c -L/out/new -l:libxml2.so.16 -o /out/new/xmllint \
 && gcc -O2 tool.c -L/out/new -l:libxml2.so.16 -o /out/new/xsltproc \
 && gcc -O2 tool.c -L/out/legacy -l:libxml2.so.2 -o /out/old/xmllint

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY files/ /
ARG PKG=/var/cache/pacman/pkg
# Offline package cache: the installed libxml2 2.15.1 and libxslt, the
# previous libxml2 2.13.8 still in the cache, and libxml2-legacy.
COPY --from=build /out/new/libxml2.so.16 $PKG/libxml2-2.15.1-1/usr/lib/libxml2.so.16
COPY --from=build /out/new/xmllint $PKG/libxml2-2.15.1-1/usr/bin/xmllint
COPY --from=build /out/legacy/libxml2.so.2 $PKG/libxml2-2.13.8-1/usr/lib/libxml2.so.2
COPY --from=build /out/old/xmllint $PKG/libxml2-2.13.8-1/usr/bin/xmllint
COPY --from=build /out/legacy/libxml2.so.2 $PKG/libxml2-legacy-2.13.8-2/usr/lib/libxml2.so.2
COPY --from=build /out/new/xsltproc $PKG/libxslt-1.1.43-1/usr/bin/xsltproc
COPY --from=build /out/vpnagentd /opt/cisco/secureclient/bin/vpnagentd
COPY --from=build /out/vpnui /opt/cisco/secureclient/bin/vpnui
RUN set -e \
 && printf 'pkgname = libxml2\npkgver = 2.15.1-1\npkgdesc = XML C parser and toolkit\n' > $PKG/libxml2-2.15.1-1/.PKGINFO \
 && printf 'pkgname = libxml2\npkgver = 2.13.8-1\npkgdesc = XML C parser and toolkit\n' > $PKG/libxml2-2.13.8-1/.PKGINFO \
 && printf 'pkgname = libxml2-legacy\npkgver = 2.13.8-2\npkgdesc = XML C parser and toolkit (legacy libxml2.so.2 for programs built against libxml2 before 2.14)\n' > $PKG/libxml2-legacy-2.13.8-2/.PKGINFO \
 && printf 'pkgname = libxslt\npkgver = 1.1.43-1\npkgdesc = XML stylesheet transformation library\ndepend = libxml2>=2.14\n' > $PKG/libxslt-1.1.43-1/.PKGINFO \
 && mkdir -p /var/lib/pacman/local /opt/cisco/secureclient/vpn/profile \
 && printf '<?xml version="1.0" encoding="UTF-8"?>\n<AnyConnectProfile>\n  <ServerList>\n    <HostEntry>\n      <HostName>University VPN</HostName>\n      <HostAddress>vpn.example-university.edu</HostAddress>\n    </HostEntry>\n  </ServerList>\n</AnyConnectProfile>\n' > /opt/cisco/secureclient/vpn/profile/uni.xml \
 && tar -C / -cf /root/Downloads/cisco-secure-client-linux64-5.1.8.105.tar opt/cisco \
 && pacman -U $PKG/libxml2-2.13.8-1 >/dev/null \
 && pacman -U $PKG/libxslt-1.1.43-1 >/dev/null \
 && pacman -U $PKG/libxml2-2.15.1-1 >/dev/null \
 && mv /var/log/pacman.log.history /var/log/pacman.log
WORKDIR /root
