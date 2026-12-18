/* Stand-in for xmllint / xsltproc: prints the root text of an XML file. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "xml.h"

int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "--version") == 0) {
        printf("%s: using libxml %s\n", argv[0], xmlParserVersion);
        return 0;
    }
    if (argc < 3) {
        fprintf(stderr, "usage: %s --version | --tag TAG FILE\n", argv[0]);
        return 1;
    }
    xmlDoc *doc = xmlReadFile(argv[argc - 1], NULL, 0);
    char *v = doc ? xmlGetTagContent(doc, argv[2]) : NULL;
    if (!v) return 1;
    puts(v);
    free(v);
    xmlFreeDoc(doc);
    return 0;
}
