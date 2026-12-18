/* Stand-in for Cisco Secure Client's vpnagentd / vpnui. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "xml.h"

#define PROFILE "/opt/cisco/secureclient/vpn/profile/uni.xml"

int main(int argc, char **argv) {
    const char *self = strrchr(argv[0], '/') ? strrchr(argv[0], '/') + 1 : argv[0];
    xmlInitParser();
    xmlDoc *doc = xmlReadFile(PROFILE, NULL, 0);
    if (!doc) {
        fprintf(stderr, "%s: cannot read VPN profile %s\n", self, PROFILE);
        return 2;
    }
    char *host = xmlGetTagContent(doc, "HostAddress");
    if (!host) {
        fprintf(stderr, "%s: no HostAddress in %s\n", self, PROFILE);
        return 2;
    }
    if (argc > 1 && strcmp(argv[1], "--check") == 0)
        printf("%s 5.1.8.105: profile ok, server %s (libxml2 %s)\n", self, host, xmlParserVersion);
    else
        printf("%s 5.1.8.105: ready to connect to %s\n", self, host);
    free(host);
    xmlFreeDoc(doc);
    return 0;
}
