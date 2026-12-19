#!/bin/bash
# The UART build of the WCN6855 patch (qca/wcnhpbtfw21.tlv, 2.1.0-00660) stalls ACL traffic
# on 3 Mbps EDR links: the first A2DP media packet never completes and the link dies.
# linux-firmware-atheros also carries 2.1.0-00680 for the same silicon and ROM 0x0201
# (qca/hpbtfw21.tlv, the QCA2066 build). Load it in place of the UART build through the
# firmware loader's updates directory, which is searched first and owned by no package.
# Nothing else needs to change.
set -eu
install -Dm644 /usr/lib/firmware/qca/hpbtfw21.tlv /usr/lib/firmware/updates/qca/wcnhpbtfw21.tlv
